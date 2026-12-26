"""FR-07/10/11/15: end-to-end attachment lifecycle across Claude Code and T3 Code."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import socket
import sqlite3
from uuid import uuid4

from cloud_memory_hub import backup_restore, backup_store
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.source_capture import (
    SourceConfiguration,
    collect_source,
    initialize_capture,
)
from cloud_memory_hub.transport import RemoteConnection, send_pending
from httpx import ASGITransport
from hy_memory.agent.mem_agent import AgentResult, MemAgent
from one_memory.api import _sdk_library_bridge
from one_memory.hy_memory_bridge import _joined_thread
from one_memory.memory_server.durable_queue import COMPLETED
from test_governance_execution import EXECUTE, PREVIEW, preview, read, scan
from test_media_text import _base_pdf
from test_original_archive import config_for
from test_output_lineage import accepted, fixture
from test_remote_ingest import provision
from test_remote_read import grant_reads
from test_sdk_reconcile import sdk_request
from test_source_capture import append, native
from test_t3_source import _add_message, _add_project, _add_thread, _setup


def _synthetic_cn_id() -> str:
    base17 = "11010519491231002"
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    check = "10X98765432"[sum(int(d) * w for d, w in zip(base17, weights, strict=True)) % 11]
    return base17 + check


def _synthetic_secret() -> str:
    return "ghp_" + "SyntheticToken" + "0123456789abcdef"


def _synthetic_pw() -> str:
    return "SynthPass" + "987654"


def _create_source(web, admin, device_id, scope_id, adapter_id, name):
    async def run():
        reply = await web.post(
            "/hub/v1/sources",
            headers=admin,
            json={
                "display_name": name,
                "adapter_id": adapter_id,
                "device_id": device_id,
                "scope_id": scope_id,
            },
        )
        assert reply.status_code == 201, reply.text
        return reply.json()["source_id"]

    return run()


def _reopen_outbox(outbox: LocalOutbox) -> LocalOutbox:
    return LocalOutbox(
        outbox.path,
        instance_id=outbox.instance_id,
        device_id=outbox.device_id,
    )


def _clear_capture_cursors(outbox: LocalOutbox) -> None:
    with sqlite3.connect(outbox.path) as db:
        db.execute("DELETE FROM capture_cursors")


async def _forget_records(web, admin, scope, record_ids):
    view = await preview(web, admin, scope, record_ids)
    result = await web.post(
        EXECUTE,
        headers=admin,
        json={
            "scope_id": scope,
            "action": "forget",
            "record_ids": record_ids,
            "expected_view": view["view_digest"],
            "operation_id": str(uuid4()),
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["state"] == "completed"


async def _purge_records(web, admin, scope, record_ids):
    view_reply = await web.post(
        PREVIEW,
        headers=admin,
        json={"scope_id": scope, "action": "purge", "record_ids": record_ids, "limit": 50},
    )
    assert view_reply.status_code == 200, view_reply.text
    result = await web.post(
        EXECUTE,
        headers=admin,
        json={
            "scope_id": scope,
            "action": "purge",
            "record_ids": record_ids,
            "expected_view": view_reply.json()["view_digest"],
            "operation_id": str(uuid4()),
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["state"] == "completed"


async def _process_queued_jobs(app, monkeypatch, markers):
    queue = app.core.state.memory_write_queue
    sdk = await _sdk_library_bridge(app.core)._get_client()
    produced = []

    async def fake_agent(self, **kwargs):
        blob = str(kwargs)
        if markers["pdf_marker"] in blob:
            summary = f"Attachment PDF fact: {markers['pdf_marker']}"
        elif markers["md_marker"] in blob:
            summary = f"Attachment MD fact: {markers['md_marker']}"
        else:
            summary = "Control unrelated conversation fact."
        return AgentResult(success=True, extracted_info={"memory": [{"content": summary}]})

    monkeypatch.setattr(MemAgent, "process_add", fake_agent)
    monkeypatch.setattr("hy_memory.pipelines.writer._RECONCILE_ENABLED", False)

    with sqlite3.connect(app.config.data_dir / "one-memory.sqlite3") as db:
        rows = db.execute("SELECT job_id FROM memory_write_jobs ORDER BY created_at").fetchall()
    for (job_id,) in rows:
        frozen = queue.payload_for(job_id)
        if frozen is None:
            continue
        request = sdk_request(frozen)
        result = await _joined_thread(
            sdk.add,
            [turn.model_dump() for turn in request.turns],
            user_id=request.user_id,
            agent_id=request.agent_id,
            session_id=request.session_id,
            source=request.source_id,
            request_id=request.request_id,
            scene="chat",
        )
        assert result["success"] and len(result["memory_ids"]) == 1
        await app.core.state.cmh_lineage.observe(job_id, frozen)
        queue.settle(job_id, state=COMPLETED)
        produced.append((job_id, result["memory_id"]))
    return produced


def test_attachment_full_lifecycle_forget_purge_replay_and_backup_restore(tmp_path, monkeypatch):
    def no_network(*_args, **_kwargs):
        raise AssertionError("external_network_not_allowed")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    config = config_for(tmp_path / "hub")
    for name, value in (
        ("admin-token", config.admin_token.encode("ascii") + b"\n"),
        ("encryption-key", config.encryption_key + b"\n"),
    ):
        credential_path = config.config_dir / name
        credential_path.write_bytes(value)
        credential_path.chmod(0o600)
    backup_root = tmp_path / "backups"

    secret_val = _synthetic_secret()
    pw_val = _synthetic_pw()
    email_val = "alice.memo@example.org"
    phone_val = "13800138000"
    cn_id_val = _synthetic_cn_id()
    pdf_marker = "QuartzHorizonSpecRelease"
    md_marker = "CedarRiverDesignNotesV4"
    control_marker = "ControlProjectKeptIntact"

    pdf_raw = _base_pdf(f"{pdf_marker} {email_val} {phone_val}")
    pdf_b64 = base64.b64encode(pdf_raw).decode("ascii")
    md_text = f"# Architecture\n{md_marker}\n密码是：{pw_val}\n证件：{cn_id_val}\n"
    md_raw = md_text.encode("utf-8")
    pdf_sha16 = hashlib.sha256(pdf_raw).hexdigest()[:16]
    md_sha16 = hashlib.sha256(md_raw).hexdigest()[:16]

    markers = {"pdf_marker": pdf_marker, "md_marker": md_marker}
    state = {}

    async def phase_ingest_and_verify_read():
        async with fixture(config) as (app, web):
            admin, headers, token, base_event = await provision(web, config)
            scope = base_event["scope_id"]
            device_id = base_event["device_id"]
            await grant_reads(
                web,
                admin,
                base_event,
                permissions=("events:write", "memory:read", "history:read"),
            )
            claude_source = await _create_source(
                web, admin, device_id, scope, "claude-code", "Claude Attachment Source"
            )
            t3_source = await _create_source(
                web, admin, device_id, scope, "t3-code", "T3 Attachment Source"
            )
            replay_source = await _create_source(
                web, admin, device_id, scope, "claude-code", "New Replay Source"
            )
            _, other_headers, _, other_event = await provision(web, config)
            other_event["content"] = {"messages": [{"role": "user", "text": control_marker}]}
            await accepted(web, other_headers, other_event)
            await grant_reads(web, admin, other_event)

            # 1. Claude Code PDF attachment (base64 document block)
            claude_dir = tmp_path / "claude-src"
            claude_dir.mkdir(mode=0o700)
            claude_ws = tmp_path / "claude-ws"
            claude_ws.mkdir(mode=0o700)
            claude_outbox = LocalOutbox.initialize(
                tmp_path / "claude-state" / "outbox.sqlite3",
                instance_id=base_event["instance_id"],
                device_id=device_id,
            )
            claude_cfg = SourceConfiguration(
                adapter_id="claude-code",
                source_id=claude_source,
                scope_id=scope,
                source_root=str(claude_dir),
                workspace=str(claude_ws),
                media_text_extraction=True,
            )
            pdf_doc = {
                "type": "document",
                "name": "spec.pdf",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": pdf_b64,
                },
            }
            claude_jsonl = claude_dir / "session.jsonl"
            append(
                claude_jsonl,
                native(
                    claude_cfg,
                    [
                        {"type": "text", "text": f"Review PDF token={secret_val}"},
                        pdf_doc,
                    ],
                ),
            )
            initialize_capture(claude_outbox, claude_cfg)
            res_claude = await collect_source(claude_outbox, claude_cfg)
            assert res_claude["queued"] == 1
            raw_outbox_bytes = claude_outbox.path.read_bytes()
            assert pdf_b64.encode() not in raw_outbox_bytes
            assert b"%PDF-1.4" not in raw_outbox_bytes
            for leaked in (secret_val, email_val, phone_val):
                assert leaked.encode() not in raw_outbox_bytes
            claude_payload = json.loads(claude_outbox.pending()[0].payload)
            claude_text = claude_payload["content"]["messages"][0]["text"]
            assert (
                f"[附件 spec.pdf | application/pdf | 1 页 | {len(pdf_raw)} bytes"
                f" | sha256:{pdf_sha16}" in claude_text
            )
            assert pdf_marker in claude_text
            assert "<redacted-pii:email>" in claude_text
            assert "<redacted-pii:phone>" in claude_text

            # 2. T3 Code Markdown attachment (local attachments/ file)
            (tmp_path / "t3-src").mkdir(mode=0o700)
            t3_outbox, t3_cfg_base, t3_root, _, con = _setup(tmp_path / "t3-src", wal=True)
            t3_outbox = LocalOutbox.initialize(
                tmp_path / "t3-state" / "outbox.sqlite3",
                instance_id=base_event["instance_id"],
                device_id=device_id,
            )
            att_dir = t3_root / "attachments"
            att_dir.mkdir(mode=0o700)
            md_path = att_dir / "design-notes.md"
            md_path.write_bytes(md_raw)
            md_before = md_path.read_bytes()
            try:
                _add_project(con, "proj", t3_cfg_base.workspace)
                _add_thread(con, "thr-md", "proj")
                _add_message(
                    con,
                    "msg-md",
                    "thr-md",
                    text="See attached markdown.",
                    attachments=[
                        {
                            "id": "design-notes",
                            "name": "design-notes.md",
                            "mimeType": "text/markdown",
                        }
                    ],
                )
                con.commit()
            finally:
                con.close()
            t3_cfg = t3_cfg_base.model_copy(
                update={
                    "source_id": t3_source,
                    "scope_id": scope,
                    "media_text_extraction": True,
                }
            )
            initialize_capture(t3_outbox, t3_cfg)
            res_t3 = await collect_source(t3_outbox, t3_cfg)
            assert res_t3["queued"] == 1
            t3_bytes = t3_outbox.path.read_bytes()
            for leaked in (pw_val, cn_id_val):
                assert leaked.encode() not in t3_bytes
            t3_payload = json.loads(t3_outbox.pending()[0].payload)
            t3_text = t3_payload["content"]["messages"][0]["text"]
            assert f"sha256:{md_sha16}" in t3_text
            assert md_marker in t3_text
            assert "<redacted-pii:id-card>" in t3_text

            # Deliver both outboxes over real ASGI Hub transport
            conn = RemoteConnection(
                origin=config.public_origin,
                instance_id=base_event["instance_id"],
                device_id=device_id,
                credential=token,
            )
            transport = ASGITransport(app)
            assert await send_pending(conn, claude_outbox, transport=transport) == 1
            assert await send_pending(conn, t3_outbox, transport=transport) == 1

            # Distill memories deterministically and register lineage
            await _process_queued_jobs(app, monkeypatch, markers)

            # Map receipts by marker
            with app.core.state.cmh_ingest._database() as db:
                rows = db.execute(
                    "SELECT receipt_id, source_id, payload_json FROM cmh_event_receipts "
                    "WHERE scope_id=?",
                    (scope,),
                ).fetchall()
            receipts = {}
            for receipt_id, src_id, payload_json in rows:
                if src_id == claude_source:
                    receipts["pdf"] = "cmhe:" + receipt_id
                elif src_id == t3_source:
                    receipts["md"] = "cmhe:" + receipt_id
                assert pdf_b64 not in payload_json
                for leaked in (secret_val, pw_val, email_val, phone_val, cn_id_val):
                    assert leaked not in payload_json
            assert set(receipts) == {"pdf", "md"}

            # 3. Search & provenance verification
            mem_pdf = await web.post(
                "/hub/v1/memories/search",
                headers=headers,
                json={"scope_id": scope, "query": pdf_marker, "limit": 10},
            )
            assert mem_pdf.status_code == 200, mem_pdf.text
            items = mem_pdf.json()["items"]
            assert any(pdf_marker in item["content"] for item in items)
            pdf_item = next(item for item in items if pdf_marker in item["content"])
            assert receipts["pdf"] in pdf_item["source_raw_ids"]

            hist_search = await web.post(
                "/hub/v1/history/search",
                headers=headers,
                json={"scope_id": scope, "query": md_marker, "limit": 10},
            )
            assert hist_search.status_code == 200, hist_search.text
            assert any(item["record_id"] == receipts["md"] for item in hist_search.json()["items"])

            hist_get = await read(web, headers, scope, "history", receipts["pdf"])
            assert hist_get.status_code == 200
            body_text = json.dumps(hist_get.json())
            assert pdf_marker in body_text and f"sha256:{pdf_sha16}" in body_text
            for leaked in (pdf_b64, secret_val, email_val, phone_val):
                assert leaked not in body_text

            state.update(
                admin=admin,
                headers=headers,
                other_headers=other_headers,
                other_event=other_event,
                scope=scope,
                device_id=device_id,
                instance_id=base_event["instance_id"],
                token=token,
                claude_cfg=claude_cfg,
                claude_outbox_path=claude_outbox.path,
                replay_source=replay_source,
                t3_cfg=t3_cfg,
                t3_outbox_path=t3_outbox.path,
                md_path=md_path,
                md_before=md_before,
                claude_jsonl=claude_jsonl,
                claude_jsonl_before=claude_jsonl.read_bytes(),
                claude_text=claude_text,
                t3_text=t3_text,
                receipts=receipts,
            )

    asyncio.run(phase_ingest_and_verify_read())

    # 4. Take a real cold three-volume backup BEFORE forget/purge
    manifest = backup_store.create_backup(config, backup_root, revision="pre-governance")
    backup_path = backup_root / manifest["backup_id"]

    async def phase_forget_and_purge():
        async with fixture(config) as (app, web):
            admin = state["admin"]
            headers = state["headers"]
            scope = state["scope"]
            receipts = state["receipts"]
            conn = RemoteConnection(
                origin=config.public_origin,
                instance_id=state["instance_id"],
                device_id=state["device_id"],
                credential=state["token"],
            )
            transport = ASGITransport(app)

            # 5. Forget the PDF attachment
            await _forget_records(web, admin, scope, [receipts["pdf"]])

            after_mem = await web.post(
                "/hub/v1/memories/search",
                headers=headers,
                json={"scope_id": scope, "query": pdf_marker, "limit": 10},
            )
            assert after_mem.status_code == 200
            assert not any(pdf_marker in item["content"] for item in after_mem.json()["items"])

            after_list = await web.post(
                "/hub/v1/history/list",
                headers=headers,
                json={"scope_id": scope, "limit": 10, "offset": 0},
            )
            assert after_list.status_code == 200
            assert receipts["pdf"] not in {i["record_id"] for i in after_list.json()["items"]}

            after_hist_search = await web.post(
                "/hub/v1/history/search",
                headers=headers,
                json={"scope_id": scope, "query": pdf_marker, "limit": 10},
            )
            assert after_hist_search.status_code == 200
            assert receipts["pdf"] not in {
                i["record_id"] for i in after_hist_search.json()["items"]
            }

            # Explicit history/get still works after forget
            assert (await read(web, headers, scope, "history", receipts["pdf"])).status_code == 200
            # Local source file untouched
            assert state["claude_jsonl"].read_bytes() == state["claude_jsonl_before"]

            # Replay same source (cleared cursor) deduplicates locally
            c_outbox = LocalOutbox(
                state["claude_outbox_path"],
                instance_id=state["instance_id"],
                device_id=state["device_id"],
            )
            _clear_capture_cursors(c_outbox)
            replay_same = await collect_source(c_outbox, state["claude_cfg"])
            assert replay_same["queued"] == 0 and replay_same["duplicates"] == 1

            # Fresh empty outbox re-collecting the same claude_source must be rejected 409 by Hub
            fresh_outbox = LocalOutbox.initialize(
                tmp_path / "fresh-claude-state" / "outbox.sqlite3",
                instance_id=state["instance_id"],
                device_id=state["device_id"],
            )
            initialize_capture(fresh_outbox, state["claude_cfg"])
            assert (await collect_source(fresh_outbox, state["claude_cfg"]))["queued"] == 1
            fresh_payload = json.loads(fresh_outbox.pending()[0].payload)
            same_source_replay = await web.post(
                "/hub/v1/events",
                headers=headers,
                json=fresh_payload,
            )
            assert same_source_replay.status_code == 409, same_source_replay.text
            assert same_source_replay.json()["detail"] in {
                "governance_source_suppressed",
                "governance_content_suppressed",
            }

            # Cross-source / fresh event_id re-upload of forgotten content rejected 409
            exact_forget_replay = await web.post(
                "/hub/v1/events",
                headers=headers,
                json={
                    "instance_id": state["instance_id"],
                    "device_id": state["device_id"],
                    "source_id": state["replay_source"],
                    "scope_id": scope,
                    "event_id": str(uuid4()),
                    "conversation_id": str(uuid4()),
                    "record_id": str(uuid4()),
                    "revision": 1,
                    "kind": "conversation_turn",
                    "content": {"messages": [{"role": "user", "text": state["claude_text"]}]},
                },
            )
            assert exact_forget_replay.status_code == 409, exact_forget_replay.text

            # 6. Purge the Markdown attachment
            await _purge_records(web, admin, scope, [receipts["md"]])
            assert (await read(web, headers, scope, "history", receipts["md"])).status_code == 404
            assert scan(tmp_path / "hub", md_marker) == []
            assert state["md_path"].read_bytes() == state["md_before"]
            md_raw_id = receipts["md"].removeprefix("cmhe:")
            pdf_raw_id = receipts["pdf"].removeprefix("cmhe:")
            with app.core.state.cmh_ingest._database() as db:
                assert (
                    db.execute(
                        "SELECT 1 FROM cmh_event_chat_inputs WHERE receipt_id=?", (md_raw_id,)
                    ).fetchone()
                    is None
                )
                assert (
                    db.execute(
                        "SELECT 1 FROM cmh_event_chat_inputs WHERE receipt_id=?", (pdf_raw_id,)
                    ).fetchone()
                    is not None
                )

            # Control project remains intact
            other_list = await web.post(
                "/hub/v1/history/list",
                headers=state["other_headers"],
                json={"scope_id": state["other_event"]["scope_id"], "limit": 10, "offset": 0},
            )
            assert other_list.status_code == 200
            assert len(other_list.json()["items"]) == 1

            # Cross-source replay of purged content rejected 409 as terminal outbox rejection
            t3_replay_outbox = LocalOutbox.initialize(
                tmp_path / "replay-state" / "outbox.sqlite3",
                instance_id=state["instance_id"],
                device_id=state["device_id"],
            )
            t3_replay_outbox.enqueue(
                {
                    "instance_id": state["instance_id"],
                    "device_id": state["device_id"],
                    "source_id": state["replay_source"],
                    "scope_id": scope,
                    "event_id": str(uuid4()),
                    "conversation_id": str(uuid4()),
                    "record_id": str(uuid4()),
                    "revision": 1,
                    "kind": "conversation_turn",
                    "content": {"messages": [{"role": "user", "text": state["t3_text"]}]},
                }
            )
            follow_text = "Valid post-purge follow-up message."
            t3_replay_outbox.enqueue(
                {
                    "instance_id": state["instance_id"],
                    "device_id": state["device_id"],
                    "source_id": state["replay_source"],
                    "scope_id": scope,
                    "event_id": str(uuid4()),
                    "conversation_id": str(uuid4()),
                    "record_id": str(uuid4()),
                    "revision": 1,
                    "kind": "conversation_turn",
                    "content": {"messages": [{"role": "user", "text": follow_text}]},
                }
            )
            accepted_after = await send_pending(conn, t3_replay_outbox, transport=transport)
            assert accepted_after == 1
            assert t3_replay_outbox.status()["queued"] == 0

    asyncio.run(phase_forget_and_purge())

    # 7. Restore pre-governance backup and verify forgotten/purged attachments stay suppressed
    backup_restore.restore_backup(config, backup_path, backup_root)
    from chromadb.api.client import SharedSystemClient

    SharedSystemClient.clear_system_cache()

    async def phase_after_restore():
        async with fixture(config) as (app, web):
            app.core.state.cmh_governance.require_writes_ready()
            headers = state["headers"]
            scope = state["scope"]
            mem_pdf = await web.post(
                "/hub/v1/memories/search",
                headers=headers,
                json={"scope_id": scope, "query": pdf_marker, "limit": 10},
            )
            assert mem_pdf.status_code == 200
            assert not any(pdf_marker in item["content"] for item in mem_pdf.json()["items"])

            mem_md = await web.post(
                "/hub/v1/memories/search",
                headers=headers,
                json={"scope_id": scope, "query": md_marker, "limit": 10},
            )
            assert mem_md.status_code == 200
            assert not any(md_marker in item["content"] for item in mem_md.json()["items"])

            assert (
                await read(web, headers, scope, "history", state["receipts"]["md"])
            ).status_code == 404
            assert scan(tmp_path / "hub", md_marker) == []

    asyncio.run(phase_after_restore())
