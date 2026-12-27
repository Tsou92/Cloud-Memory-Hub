"""Offline device governance-rule sync tracking and stale-device reminders (ADR-0093).

Stored in an independent side table inside remote-access.sqlite3 so existing
devices table schemas and historical backup restores remain compatible.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Annotated

from pydantic import UUID4, BaseModel, ConfigDict, Field, StrictInt

from cloud_memory_hub.remote_access import AccessError, has_any_project_permission

DEFAULT_STALE_DAYS = 7
MAX_STALE_DAYS = 365
TABLE = "cmh_device_governance_sync"


class GovernanceAckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    revision: StrictInt = Field(ge=1)
    ledger_id: UUID4
    scopes: dict[
        str,
        tuple[Annotated[StrictInt, Field(ge=0)], Annotated[str, Field(pattern="^[0-9a-f]{64}$")]],
    ] = Field(max_length=256)


def _now_iso(now: datetime | None = None) -> str:
    value = now or datetime.now(UTC)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _parse_iso(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def ensure_schema(db) -> None:
    db.execute(
        f"CREATE TABLE IF NOT EXISTS {TABLE} ("
        "device_id TEXT PRIMARY KEY REFERENCES devices(device_id), "
        "last_seen_at TEXT NOT NULL, "
        "last_sync_at TEXT, "
        "acked_revision INTEGER, "
        "acked_ledger_id TEXT, "
        "acked_heads_json TEXT)"
    )


def clear_governance_sync_state(db) -> None:
    """Force every offline device to re-sync rules after restoring an old backup."""
    present = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)
    ).fetchone()
    if present:
        db.execute(f"DELETE FROM {TABLE}")


def record_device_seen(access, device_id: str, *, now: datetime | None = None) -> None:
    stamp = _now_iso(now)
    try:
        with access._connection(writing=True) as db:
            ensure_schema(db)
            db.execute(
                f"INSERT INTO {TABLE} (device_id, last_seen_at) VALUES (?, ?) "
                "ON CONFLICT(device_id) DO UPDATE SET last_seen_at=excluded.last_seen_at",
                (device_id, stamp),
            )
    except (AccessError, sqlite3.Error):
        # Never block normal authentication if tracking cannot update.
        return


def record_governance_ack(
    access,
    device_id: str,
    device_grants: list[dict],
    request: GovernanceAckRequest,
    *,
    now: datetime | None = None,
) -> dict:
    readable = {
        grant["scope_id"]
        for grant in device_grants
        if {"history:read", "memory:read"}.intersection(grant.get("permissions", ()))
    }
    if not set(request.scopes).issubset(readable):
        raise AccessError("scope_permission_required", 403)
    stamp = _now_iso(now)
    encoded = json.dumps(
        {scope: [seq, digest] for scope, (seq, digest) in sorted(request.scopes.items())},
        sort_keys=True,
        separators=(",", ":"),
    )
    with access._connection(writing=True) as db:
        ensure_schema(db)
        db.execute(
            f"INSERT INTO {TABLE} "
            "(device_id, last_seen_at, last_sync_at, "
            "acked_revision, acked_ledger_id, acked_heads_json) "
            "VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(device_id) DO UPDATE SET "
            "last_seen_at=excluded.last_seen_at, "
            "last_sync_at=excluded.last_sync_at, "
            "acked_revision=excluded.acked_revision, "
            "acked_ledger_id=excluded.acked_ledger_id, "
            "acked_heads_json=excluded.acked_heads_json",
            (
                device_id,
                stamp,
                stamp,
                int(request.revision),
                str(request.ledger_id),
                encoded,
            ),
        )
    return {"status": "acknowledged", "last_sync_at": stamp}


def _scope_heads(journal, scopes: set[str]) -> dict[str, tuple[int, str]]:
    if not scopes:
        return {}
    heads = {}
    for scope_id in sorted(scopes):
        cp = journal.head(scope_id)
        heads[scope_id] = (cp.sequence, cp.digest)
    return heads


def list_offline_governance_status(
    access,
    journal,
    *,
    stale_days: int = DEFAULT_STALE_DAYS,
    now: datetime | None = None,
) -> dict:
    if type(stale_days) is not int or not 1 <= stale_days <= MAX_STALE_DAYS:
        raise AccessError("invalid_request", 422)
    reference = (now or datetime.now(UTC)).astimezone(UTC)
    with access._connection() as db:
        devices = [
            dict(row)
            for row in db.execute(
                "SELECT device_id, display_name, revision, created_at "
                "FROM devices WHERE status='active' ORDER BY created_at, device_id"
            ).fetchall()
        ]
        grants_by_device: dict[str, set[str]] = {}
        for row in db.execute("SELECT device_id, scope_id, permissions FROM grants").fetchall():
            try:
                perms = json.loads(row["permissions"])
            except (ValueError, TypeError):
                continue
            if has_any_project_permission(perms):
                grants_by_device.setdefault(row["device_id"], set()).add(row["scope_id"])
        sync_rows = {}
        has_sync = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)
        ).fetchone()
        if has_sync:
            for row in db.execute(f"SELECT * FROM {TABLE}").fetchall():
                sync_rows[row["device_id"]] = dict(row)
        computers = {}
        has_computers = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cmh_computer_assignments'"
        ).fetchone()
        if has_computers:
            computers = dict(
                db.execute("SELECT device_id, computer_id FROM cmh_computer_assignments").fetchall()
            )

    all_scopes = set().union(*grants_by_device.values()) if grants_by_device else set()
    current_heads = _scope_heads(journal, all_scopes)
    current_ledger = journal.ledger_id

    entries = []
    stale_count = 0
    pending_count = 0
    high_risk_count = 0
    for device in devices:
        device_id = device["device_id"]
        sync = sync_rows.get(device_id)
        last_seen_str = sync["last_seen_at"] if sync else None
        last_sync_str = sync["last_sync_at"] if sync else None
        anchor = (
            _parse_iso(last_sync_str)
            or _parse_iso(last_seen_str)
            or _parse_iso(device["created_at"])
        )
        offline_seconds = max(0.0, (reference - anchor).total_seconds()) if anchor else 0.0
        offline_days = int(offline_seconds // 86400)
        is_stale = offline_seconds >= stale_days * 86400

        acked_heads = {}
        if sync and sync.get("acked_heads_json"):
            try:
                raw_heads = json.loads(sync["acked_heads_json"])
                if isinstance(raw_heads, dict):
                    acked_heads = raw_heads
            except (ValueError, TypeError):
                acked_heads = {}
        ledger_matches = bool(sync and sync.get("acked_ledger_id") == current_ledger)
        revision_matches = bool(sync and sync.get("acked_revision") == device["revision"])

        pending_scopes = []
        for scope_id in sorted(grants_by_device.get(device_id, set())):
            cur_seq, cur_digest = current_heads.get(scope_id, (0, ""))
            if cur_seq == 0:
                continue
            acked = acked_heads.get(scope_id) if ledger_matches else None
            acked_seq = (
                acked[0]
                if isinstance(acked, list) and len(acked) == 2 and type(acked[0]) is int
                else 0
            )
            acked_digest = acked[1] if isinstance(acked, list) and len(acked) == 2 else ""
            if acked_seq != cur_seq or acked_digest != cur_digest:
                pending_scopes.append(
                    {
                        "scope_id": scope_id,
                        "current_sequence": cur_seq,
                        "acked_sequence": acked_seq,
                        "lag_operations": max(0, cur_seq - acked_seq),
                    }
                )
        has_pending = bool(pending_scopes) or (
            any(
                current_heads.get(s, (0, ""))[0] > 0 for s in grants_by_device.get(device_id, set())
            )
            and (not ledger_matches or not revision_matches)
        )
        if is_stale and has_pending:
            status = "long_offline_rules_pending"
            recommended = "revoke_or_reconnect"
            stale_count += 1
            pending_count += 1
            high_risk_count += 1
        elif has_pending:
            status = "rules_pending"
            recommended = "reconnect_sync"
            pending_count += 1
        elif is_stale:
            status = "long_offline"
            recommended = "revoke_or_reconnect"
            stale_count += 1
        else:
            status = "up_to_date"
            recommended = "none"

        entries.append(
            {
                "device_id": device_id,
                "display_name": device["display_name"],
                "computer_id": computers.get(device_id),
                "revision": device["revision"],
                "last_seen_at": last_seen_str,
                "last_sync_at": last_sync_str,
                "offline_days": offline_days,
                "status": status,
                "recommended_action": recommended,
                "pending_governance_scopes": pending_scopes,
            }
        )

    return {
        "schema_version": 1,
        "stale_days": stale_days,
        "checked_at": _now_iso(reference),
        "active_devices": len(entries),
        "stale_devices": stale_count,
        "rules_pending_devices": pending_count,
        "high_risk_devices": high_risk_count,
        "devices": entries,
    }
