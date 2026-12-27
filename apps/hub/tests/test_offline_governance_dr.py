"""FR-10/FR-11: Long-offline device rule sync, stale reminders, and DR anti-resurrection."""

import asyncio
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from cloud_memory_hub.backup_restore import restore_backup
from cloud_memory_hub.backup_store import create_backup
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.offline_governance import TABLE
from cloud_memory_hub.read_cache import ReadCache
from cloud_memory_hub.transport import RemoteConnection, send_pending
from httpx import ASGITransport
from test_governance_execution import EXECUTE, PREVIEW, produce
from test_original_archive import config_for
from test_output_lineage import fixture
from test_remote_read import grant_reads
from test_transport import live_hub

live_hub = live_hub


def _write_private_credentials(config):
    for name, value in (
        ("admin-token", config.admin_token.encode("ascii") + b"\n"),
        ("encryption-key", config.encryption_key + b"\n"),
    ):
        credential_path = config.config_dir / name
        credential_path.write_bytes(value)
        credential_path.chmod(0o600)


def test_read_cache_flags_stale_sync_only_after_threshold(tmp_path, monkeypatch):
    instance_id, device_id, ledger = str(uuid4()), str(uuid4()), str(uuid4())
    cache = ReadCache(tmp_path / "read-cache.sqlite3", instance_id=instance_id, device_id=device_id)
    now = time.time()
    monkeypatch.setattr("cloud_memory_hub.read_cache.time.time", lambda: now)

    attempt = cache.begin()
    attempt.observe(
        {
            "device": {
                "revision": 1,
                "grants": [{"scope_id": "global", "permissions": ["history:read"]}],
            },
            "read_cache": {"ledger_id": ledger, "scopes": {"global": [1, "a" * 64]}},
        }
    )
    attempt.put("global", "history-list", {}, {"items": ["ok"]})

    # Fresh read keeps legacy shape without stale warning flags.
    fresh = cache.get("global", "history-list", {})
    assert fresh["items"] == ["ok"]
    assert "governance_sync_stale" not in fresh
    assert cache.sync_status()["stale"] is False

    # After 8 days offline, cache hit carries governance_sync_stale reminder.
    monkeypatch.setattr("cloud_memory_hub.read_cache.time.time", lambda: now + 8 * 86400)
    stale = cache.get("global", "history-list", {})
    assert stale["items"] == ["ok"]
    assert stale["governance_sync_stale"] is True
    assert stale["last_governance_sync_at"].endswith("+00:00")
    assert cache.sync_status()["stale"] is True


def test_offline_device_status_dr_reset_and_reconnect_ack(tmp_path, monkeypatch):
    config = config_for(tmp_path)
    backup_root = tmp_path / "backups"

    async def prepare_two_devices():
        async with fixture(config) as (app, web):
            jobs, _, _, headers_a, event_a, dev_a = await produce(app, web, config, monkeypatch)
            admin = {"Authorization": "Bearer " + config.admin_token}
            await grant_reads(
                web,
                admin,
                event_a,
                permissions=("events:write", "memory:read", "history:read"),
                revision=3,
            )
            # Create second device B authorized on the same project.
            created_b = await web.post(
                "/hub/v1/devices", headers=admin, json={"display_name": "Offline Mac B"}
            )
            assert created_b.status_code == 201
            dev_b_id = created_b.json()["device"]["device_id"]
            cred_b = created_b.json()["credential"]
            headers_b = {"Authorization": "Bearer " + cred_b}
            granted_b = await web.put(
                f"/hub/v1/devices/{dev_b_id}/grants",
                headers=admin,
                json={
                    "expected_revision": 1,
                    "grants": [
                        {
                            "scope_id": event_a["scope_id"],
                            "permissions": ["events:write", "history:read", "memory:read"],
                        }
                    ],
                },
            )
            assert granted_b.status_code == 200
            # B checks in once and warms read cache watermark.
            session_b = await web.get(
                "/hub/v1/session",
                headers={**headers_b, "X-CMH-Read-Cache": "1"},
            )
            assert session_b.status_code == 200
            body_b = session_b.json()
            ack_b = await web.post(
                "/hub/v1/device/governance-ack",
                headers=headers_b,
                json={
                    "revision": body_b["device"]["revision"],
                    "ledger_id": body_b["read_cache"]["ledger_id"],
                    "scopes": body_b["read_cache"]["scopes"],
                },
            )
            assert ack_b.status_code == 200, ack_b.text
            return admin, headers_a, headers_b, event_a, jobs, dev_b_id

    admin, headers_a, headers_b, event_a, jobs, dev_b_id = asyncio.run(prepare_two_devices())

    # Pre-governance cold three-volume backup.
    _write_private_credentials(config)
    cold = create_backup(config, backup_root, revision="pre-forget-purge")
    cold_path = backup_root / cold["backup_id"]

    # Backdate device B's last_seen/last_sync to 10 days ago and execute a purge on device A.
    async def run_governance_and_check():
        async with fixture(config) as (app, web):
            old_ts = (datetime.now(UTC) - timedelta(days=10)).isoformat()
            with sqlite3.connect(config.config_dir / "remote-access.sqlite3") as db:
                db.execute(
                    f"UPDATE {TABLE} SET last_seen_at=?, last_sync_at=? WHERE device_id=?",
                    (old_ts, old_ts, dev_b_id),
                )
            record = "cmhe:" + jobs[2]
            preview = await web.post(
                PREVIEW,
                headers=admin,
                json={"scope_id": event_a["scope_id"], "action": "purge", "record_ids": [record]},
            )
            assert preview.status_code == 200
            done = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": event_a["scope_id"],
                    "action": "purge",
                    "record_ids": [record],
                    "expected_view": preview.json()["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert done.status_code == 200, done.text

            report = await web.get("/hub/v1/governance/offline-devices?stale_days=7", headers=admin)
            assert report.status_code == 200, report.text
            data = report.json()
            assert data["high_risk_devices"] >= 1
            b_entry = next(item for item in data["devices"] if item["device_id"] == dev_b_id)
            assert b_entry["status"] == "long_offline_rules_pending"
            assert b_entry["recommended_action"] == "revoke_or_reconnect"
            assert b_entry["offline_days"] >= 9
            assert any(
                s["scope_id"] == event_a["scope_id"] and s["lag_operations"] >= 1
                for s in b_entry["pending_governance_scopes"]
            )

    asyncio.run(run_governance_and_check())

    # Restore old cold backup -> sync tracking table must reset so devices re-ack rules.
    restore_backup(config, cold_path, backup_root)
    from chromadb.api.client import SharedSystemClient

    SharedSystemClient.clear_system_cache()

    async def verify_reset_and_reconnect():
        async with fixture(config) as (app, web):
            app.core.state.cmh_governance.require_writes_ready()
            after_restore = await web.get(
                "/hub/v1/governance/offline-devices?stale_days=7", headers=admin
            )
            assert after_restore.status_code == 200
            b_after = next(
                item for item in after_restore.json()["devices"] if item["device_id"] == dev_b_id
            )
            assert b_after["last_sync_at"] is None
            assert b_after["status"] in {"rules_pending", "long_offline_rules_pending"}

            # Reconnect B and ack current watermark -> status becomes up_to_date.
            session_b = await web.get(
                "/hub/v1/session",
                headers={**headers_b, "X-CMH-Read-Cache": "1"},
            )
            assert session_b.status_code == 200
            body_b = session_b.json()
            ack_b = await web.post(
                "/hub/v1/device/governance-ack",
                headers=headers_b,
                json={
                    "revision": body_b["device"]["revision"],
                    "ledger_id": body_b["read_cache"]["ledger_id"],
                    "scopes": body_b["read_cache"]["scopes"],
                },
            )
            assert ack_b.status_code == 200

            final = await web.get("/hub/v1/governance/offline-devices?stale_days=7", headers=admin)
            assert final.status_code == 200
            b_final = next(
                item for item in final.json()["devices"] if item["device_id"] == dev_b_id
            )
            assert b_final["status"] == "up_to_date"
            assert b_final["pending_governance_scopes"] == []

            # Verify purged record stays 404 after restore + replay.
            hist = await web.post(
                "/hub/v1/history/get",
                headers=headers_b,
                json={"scope_id": event_a["scope_id"], "record_id": "cmhe:" + jobs[2]},
            )
            assert hist.status_code == 404

    asyncio.run(verify_reset_and_reconnect())


def test_long_offline_client_send_pending_invalidates_cache_rejects_suppressed_and_auto_acks(
    tmp_path, monkeypatch
):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            jobs, _, _, _, event_a, _ = await produce(app, web, config, monkeypatch)
            admin = {"Authorization": "Bearer " + config.admin_token}
            scope = event_a["scope_id"]
            instance_id = event_a["instance_id"]

            created_b = await web.post(
                "/hub/v1/devices", headers=admin, json={"display_name": "Reconnect Client B"}
            )
            assert created_b.status_code == 201, created_b.text
            dev_b_id = created_b.json()["device"]["device_id"]
            cred_b = created_b.json()["credential"]
            headers_b = {"Authorization": "Bearer " + cred_b}
            granted_b = await web.put(
                f"/hub/v1/devices/{dev_b_id}/grants",
                headers=admin,
                json={
                    "expected_revision": 1,
                    "grants": [
                        {
                            "scope_id": scope,
                            "permissions": ["events:write", "history:read", "memory:read"],
                        }
                    ],
                },
            )
            assert granted_b.status_code == 200, granted_b.text

            source_reply = await web.post(
                "/hub/v1/sources",
                headers=admin,
                json={
                    "display_name": "Offline Source B",
                    "adapter_id": "claude-code",
                    "device_id": dev_b_id,
                    "scope_id": scope,
                },
            )
            assert source_reply.status_code == 201, source_reply.text
            source_b = source_reply.json()["source_id"]

            suppressed_content = {
                "messages": [{"role": "user", "text": "Suppressed offline marker 8877665544"}]
            }
            seed_ev = {
                "instance_id": instance_id,
                "device_id": dev_b_id,
                "source_id": source_b,
                "scope_id": scope,
                "event_id": str(uuid4()),
                "conversation_id": str(uuid4()),
                "record_id": str(uuid4()),
                "revision": 1,
                "kind": "conversation_turn",
                "content": suppressed_content,
            }
            accepted_seed = await web.post("/hub/v1/events", headers=headers_b, json=seed_ev)
            assert accepted_seed.status_code == 202, accepted_seed.text
            seed_receipt = accepted_seed.json()["receipt_id"]

            client_dir = tmp_path / "client-b"
            client_dir.mkdir(mode=0o700)
            outbox_b = LocalOutbox.initialize(
                client_dir / "outbox.sqlite3",
                instance_id=instance_id,
                device_id=dev_b_id,
            )
            cache_b = ReadCache(
                client_dir / "read-cache.sqlite3",
                instance_id=instance_id,
                device_id=dev_b_id,
            )

            # Warm ReadCache before governance advances.
            session_b = await web.get(
                "/hub/v1/session", headers={**headers_b, "X-CMH-Read-Cache": "1"}
            )
            assert session_b.status_code == 200
            assert "governance_ack" in session_b.json()["features"]
            attempt = cache_b.begin()
            attempt.observe(session_b.json())
            attempt.put(scope, "history-list", {}, {"items": ["stale-item"]})
            assert cache_b.get(scope, "history-list", {})["items"] == ["stale-item"]

            # Purge seed_receipt and backdate B's seen/sync timestamps to 10 days ago.
            target = "cmhe:" + seed_receipt
            preview = await web.post(
                PREVIEW,
                headers=admin,
                json={"scope_id": scope, "action": "purge", "record_ids": [target]},
            )
            assert preview.status_code == 200, preview.text
            done = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": scope,
                    "action": "purge",
                    "record_ids": [target],
                    "expected_view": preview.json()["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert done.status_code == 200, done.text

            old_ts = (datetime.now(UTC) - timedelta(days=10)).isoformat()
            with sqlite3.connect(config.config_dir / "remote-access.sqlite3") as db:
                db.execute(
                    f"UPDATE {TABLE} SET last_seen_at=?, last_sync_at=? WHERE device_id=?",
                    (old_ts, old_ts, dev_b_id),
                )

            before_report = await web.get(
                "/hub/v1/governance/offline-devices?stale_days=7", headers=admin
            )
            assert before_report.status_code == 200
            b_before = next(
                item for item in before_report.json()["devices"] if item["device_id"] == dev_b_id
            )
            assert b_before["status"] == "long_offline_rules_pending"

            # Enqueue one suppressed re-import event and one fresh legitimate event.
            suppressed_ev = {
                **seed_ev,
                "event_id": str(uuid4()),
                "conversation_id": str(uuid4()),
                "record_id": str(uuid4()),
            }
            fresh_ev = {
                **seed_ev,
                "event_id": str(uuid4()),
                "conversation_id": str(uuid4()),
                "record_id": str(uuid4()),
                "content": {
                    "messages": [{"role": "user", "text": "Fresh valid event after reconnect"}]
                },
            }
            outbox_b.enqueue(suppressed_ev)
            outbox_b.enqueue(fresh_ev)

            conn_b = RemoteConnection(
                origin=config.public_origin,
                instance_id=instance_id,
                device_id=dev_b_id,
                credential=cred_b,
            )
            sent = await send_pending(conn_b, outbox_b, transport=ASGITransport(app))
            assert sent == 1
            assert outbox_b.status()["queued"] == 0

            # Stale cached read must be invalidated on reconnect.
            assert cache_b.get(scope, "history-list", {}) is None

            # Suppressed event is permanently rejected; fresh event is accepted.
            replay_result = outbox_b.enqueue(suppressed_ev)
            assert replay_result["status"] == "rejected"
            assert replay_result["error"] == "governance_content_suppressed"
            assert replay_result["retryable"] is False
            with sqlite3.connect(outbox_b.path) as db:
                fresh_row = db.execute(
                    "SELECT status, receipt_id FROM events WHERE event_id=?",
                    (fresh_ev["event_id"],),
                ).fetchone()
            assert fresh_row is not None
            assert fresh_row[0] == "accepted" and fresh_row[1] is not None

            # Automatic governance-ack brings device B back to up_to_date.
            after_report = await web.get(
                "/hub/v1/governance/offline-devices?stale_days=7", headers=admin
            )
            assert after_report.status_code == 200
            b_after = next(
                item for item in after_report.json()["devices"] if item["device_id"] == dev_b_id
            )
            assert b_after["status"] == "up_to_date"
            assert b_after["pending_governance_scopes"] == []

    asyncio.run(scenario())
