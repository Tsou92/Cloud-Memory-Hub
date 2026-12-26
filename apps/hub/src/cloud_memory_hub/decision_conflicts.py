"""Administrator review and audited adjudication of unresolved project decision conflicts.

See ADR-0083 and ADR-0087. Reuses SourceHistory's verified, current,
non-suppressed candidate window and DeviceAccessStore's private SQLite
transactions. Unresolved disagreements are never silently confirmed.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from starlette.concurrency import run_in_threadpool

from cloud_memory_hub.decision_state import (
    Resolution,
    conflict_fingerprint,
    decision,
    is_disputed_group,
)
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.privacy import CredentialFilter, PrivacyError
from cloud_memory_hub.remote_access import MAX_REVISION, AccessError, ScopeGrant

_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")
_TABLES = ("cmh_decision_resolutions", "cmh_decision_resolution_history")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _clean_single_line(value: str, *, max_len: int, allow_empty: bool) -> str:
    stripped = value.strip()
    if not stripped:
        if allow_empty:
            return ""
        raise ValueError("empty_value")
    if len(stripped) > max_len or any(ord(ch) < 32 or ord(ch) == 127 for ch in stripped):
        raise ValueError("invalid_text")
    return stripped


class ResolveDecisionConflictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    scope_id: str
    topic: str = Field(strict=True, min_length=1, max_length=120)
    action: Literal["adopt", "correct", "ignore"]
    expected_revision: int = Field(strict=True, ge=0, le=MAX_REVISION)
    expected_fingerprint: str = Field(strict=True, pattern=r"^[0-9a-f]{64}$")
    selected_record_id: str | None = Field(default=None, strict=True)
    resolved_value: str | None = Field(default=None, strict=True)
    rationale: str = Field(default="", strict=True, max_length=500)

    @field_validator("scope_id")
    @classmethod
    def valid_scope(cls, value: str) -> str:
        return ScopeGrant.valid_scope(value)

    @field_validator("topic")
    @classmethod
    def valid_topic(cls, value: str) -> str:
        return _clean_single_line(value, max_len=120, allow_empty=False).casefold()

    @field_validator("selected_record_id")
    @classmethod
    def valid_record_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith("cmhe:"):
            raise ValueError("invalid_record_id")
        return "cmhe:" + canonical_uuid(value[5:])

    @field_validator("resolved_value")
    @classmethod
    def valid_resolved_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _clean_single_line(value, max_len=200, allow_empty=False)

    @field_validator("rationale")
    @classmethod
    def valid_rationale(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) > 500:
            raise ValueError("rationale_too_long")
        if any(ord(ch) < 32 and ch not in {"\n", "\t"} or ord(ch) == 127 for ch in stripped):
            raise ValueError("invalid_rationale")
        return stripped

    @model_validator(mode="after")
    def valid_action_fields(self) -> ResolveDecisionConflictRequest:
        if self.action == "adopt":
            if self.selected_record_id is None or self.resolved_value is not None:
                raise ValueError("adopt_requires_selected_record_only")
        elif self.action == "correct":
            if self.resolved_value is None or self.selected_record_id is not None:
                raise ValueError("correct_requires_resolved_value_only")
        else:
            if self.selected_record_id is not None or self.resolved_value is not None:
                raise ValueError("ignore_forbids_selection_and_value")
        return self


def _ensure_tables(db, *, writing: bool) -> bool:
    present = {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('cmh_decision_resolutions','cmh_decision_resolution_history')"
        )
    }
    if not present:
        if not writing:
            return False
        db.execute(
            """CREATE TABLE cmh_decision_resolutions (
                scope_id TEXT NOT NULL REFERENCES projects(project_id),
                topic TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK(revision > 0),
                action TEXT NOT NULL CHECK(action IN ('adopt','correct','ignore')),
                selected_record_id TEXT,
                resolved_value TEXT,
                rationale TEXT NOT NULL,
                evidence_fingerprint TEXT NOT NULL,
                evidence_record_ids_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (scope_id, topic)
            )"""
        )
        db.execute(
            """CREATE TABLE cmh_decision_resolution_history (
                history_id TEXT PRIMARY KEY,
                scope_id TEXT NOT NULL REFERENCES projects(project_id),
                topic TEXT NOT NULL,
                revision INTEGER NOT NULL CHECK(revision > 0),
                action TEXT NOT NULL CHECK(action IN ('adopt','correct','ignore')),
                selected_record_id TEXT,
                resolved_value TEXT,
                rationale TEXT NOT NULL,
                evidence_fingerprint TEXT NOT NULL,
                evidence_record_ids_json TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                UNIQUE (scope_id, topic, revision)
            )"""
        )
        return True
    if present != set(_TABLES):
        raise AccessError("decision_conflict_store_unrecognized", 503)
    db.execute(
        "SELECT scope_id,topic,revision,action,selected_record_id,resolved_value,"
        "rationale,evidence_fingerprint,evidence_record_ids_json,updated_at "
        "FROM cmh_decision_resolutions LIMIT 0"
    )
    db.execute(
        "SELECT history_id,scope_id,topic,revision,action,selected_record_id,resolved_value,"
        "rationale,evidence_fingerprint,evidence_record_ids_json,recorded_at "
        "FROM cmh_decision_resolution_history LIMIT 0"
    )
    return True


def _parse_record_ids(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(parsed, list) or not all(isinstance(v, str) for v in parsed):
        return []
    return parsed


class DecisionConflictStore:
    """Stores audited administrator adjudications inside remote-access.sqlite3."""

    def __init__(self, access) -> None:
        self.access = access
        if not access.read_only:
            with access._connection(writing=True) as db:
                _ensure_tables(db, writing=True)
        else:
            with access._connection(writing=False) as db:
                _ensure_tables(db, writing=False)

    def stored_resolutions(self, scope_id: str) -> dict[str, Resolution]:
        with self.access._connection() as db:
            if not _ensure_tables(db, writing=False):
                return {}
            rows = db.execute(
                "SELECT topic,revision,action,selected_record_id,resolved_value,"
                "evidence_fingerprint FROM cmh_decision_resolutions WHERE scope_id=?",
                (scope_id,),
            ).fetchall()
        return {
            row["topic"]: Resolution(
                topic=row["topic"],
                revision=row["revision"],
                action=row["action"],
                selected_record_id=row["selected_record_id"],
                resolved_value=row["resolved_value"],
                evidence_fingerprint=row["evidence_fingerprint"],
            )
            for row in rows
        }

    def resolution_revisions(self, scope_id: str) -> dict[str, int]:
        return {topic: res.revision for topic, res in self.stored_resolutions(scope_id).items()}

    def _stored_details(self, db, scope_id: str) -> tuple[dict[str, dict], dict[str, list[dict]]]:
        if not _ensure_tables(db, writing=False):
            return {}, {}
        resolutions = {
            row["topic"]: dict(row)
            for row in db.execute(
                "SELECT scope_id,topic,revision,action,selected_record_id,resolved_value,"
                "rationale,evidence_fingerprint,evidence_record_ids_json,updated_at "
                "FROM cmh_decision_resolutions WHERE scope_id=?",
                (scope_id,),
            ).fetchall()
        }
        history: dict[str, list[dict]] = defaultdict(list)
        for row in db.execute(
            "SELECT history_id,scope_id,topic,revision,action,selected_record_id,resolved_value,"
            "rationale,evidence_fingerprint,evidence_record_ids_json,recorded_at "
            "FROM cmh_decision_resolution_history WHERE scope_id=? "
            "ORDER BY topic, revision DESC",
            (scope_id,),
        ).fetchall():
            history[row["topic"]].append(dict(row))
        return resolutions, history

    def _source_metadata(self, db, scope_id: str) -> dict[str, dict]:
        rows = db.execute(
            "SELECT s.source_id,s.display_name AS source_display_name,s.adapter_id,"
            "s.device_id,d.display_name AS device_display_name "
            "FROM cmh_sources s LEFT JOIN devices d USING(device_id) WHERE s.scope_id=?",
            (scope_id,),
        ).fetchall()
        return {row["source_id"]: dict(row) for row in rows}

    def _candidate_groups(self, originals, scope_id: str, privacy: CredentialFilter):
        """Reuse ADR-0083 candidate selection and build per-topic conflict groups."""
        prepared, declarations = originals._session_candidates(scope_id, None, privacy)
        by_anchor = {anchor["position"]: (anchor, excerpts) for _, anchor, excerpts in prepared}
        grouped: dict[str, list[dict]] = defaultdict(list)
        evidence_rows = {}

        for anchor_pos, text in declarations.items():
            choice = decision(text)
            if choice is None or anchor_pos not in by_anchor:
                continue
            anchor, excerpts = by_anchor[anchor_pos]
            user_excerpt, user_row = excerpts["user"]
            assistant_entry = excerpts.get("assistant")
            assistant_excerpt = assistant_entry[0] if assistant_entry else None
            record_id = "cmhe:" + canonical_uuid(user_row["receipt_id"])
            evidence_rows[anchor["position"]] = anchor
            evidence_rows[user_row["position"]] = user_row
            if assistant_entry:
                evidence_rows[assistant_entry[1]["position"]] = assistant_entry[1]
            grouped[choice.topic].append(
                {
                    "position": user_row["position"],
                    "record_id": record_id,
                    "receipt_id": canonical_uuid(user_row["receipt_id"]),
                    "revision": int(user_row["revision"]),
                    "value": choice.value,
                    "is_correction": choice.correction,
                    "original_text": privacy.protect(user_excerpt).value,
                    "assistant_excerpt": (
                        privacy.protect(assistant_excerpt).value if assistant_excerpt else None
                    ),
                    "source_id": user_row["source_id"],
                    "conversation_id": user_row["conversation_id"],
                    "row": user_row,
                    "choice": choice,
                }
            )
        return grouped, evidence_rows

    @staticmethod
    def _sanitize_history(entries: list[dict], hidden: dict[str, str], privacy: CredentialFilter):
        sanitized = []
        for entry in entries:
            ev_ids = _parse_record_ids(entry["evidence_record_ids_json"])
            visible_ev_ids = [rid for rid in ev_ids if rid not in hidden]
            redacted = len(visible_ev_ids) != len(ev_ids)
            selected = entry["selected_record_id"]
            resolved_value = entry["resolved_value"]
            if selected and selected in hidden:
                redacted = True
                selected = None
                resolved_value = None
            rationale = entry["rationale"]
            if rationale:
                try:
                    rationale = privacy.protect(rationale).value
                except PrivacyError:
                    rationale = ""
                    redacted = True
            if resolved_value is not None:
                try:
                    resolved_value = privacy.protect(resolved_value).value
                except PrivacyError:
                    resolved_value = None
                    redacted = True
            sanitized.append(
                {
                    "history_id": entry["history_id"],
                    "revision": entry["revision"],
                    "action": entry["action"],
                    "selected_record_id": selected,
                    "resolved_value": resolved_value,
                    "rationale": rationale,
                    "evidence_record_ids": visible_ev_ids,
                    "recorded_at": entry["recorded_at"],
                    "evidence_redacted": redacted,
                }
            )
        return sanitized

    def _list_sync(self, console, scope_id: str, privacy: CredentialFilter) -> dict:
        originals = console.reads.originals
        hidden = console.ingest.suppressed(scope_id)
        grouped, evidence_rows = self._candidate_groups(originals, scope_id, privacy)
        all_rows = [item["row"] for items in grouped.values() for item in items]
        accepted_times = originals._accepted_times(all_rows)
        with self.access._connection() as db:
            stored, history_map = self._stored_details(db, scope_id)
            sources = self._source_metadata(db, scope_id)
        # Re-verify that no receipt was forgotten, purged, or revised mid-read.
        originals._confirm_session_rows(scope_id, evidence_rows)

        pending_items = []
        resolved_items = []

        for topic in sorted(grouped):
            items = sorted(grouped[topic], key=lambda item: item["position"], reverse=True)
            choices = [item["choice"] for item in items]
            if not is_disputed_group(choices):
                continue
            fp = conflict_fingerprint(
                [
                    (item["record_id"], item["revision"], item["value"], item["is_correction"])
                    for item in items
                ]
            )
            visible_record_ids = {item["record_id"] for item in items}
            current = stored.get(topic)
            topic_history = self._sanitize_history(history_map.get(topic, []), hidden, privacy)
            candidates = []
            for item in items:
                meta = sources.get(item["source_id"], {})
                candidates.append(
                    {
                        "record_id": item["record_id"],
                        "revision": item["revision"],
                        "value": item["value"],
                        "is_correction": item["is_correction"],
                        "original_text": item["original_text"],
                        "assistant_excerpt": item["assistant_excerpt"],
                        "source_id": item["source_id"],
                        "source_display_name": meta.get("source_display_name") or item["source_id"],
                        "adapter_id": meta.get("adapter_id") or "unknown",
                        "device_id": meta.get("device_id") or "",
                        "device_display_name": meta.get("device_display_name") or "未知设备",
                        "conversation_id": item["conversation_id"],
                        "accepted_at": accepted_times.get(item["receipt_id"]),
                    }
                )
            active_resolution = None
            if current is not None and current["evidence_fingerprint"] == fp:
                sel = current["selected_record_id"]
                if current["action"] != "adopt" or (
                    sel in visible_record_ids and sel not in hidden
                ):
                    active_resolution = {
                        "revision": current["revision"],
                        "action": current["action"],
                        "selected_record_id": sel,
                        "resolved_value": current["resolved_value"],
                        "rationale": current["rationale"],
                        "updated_at": current["updated_at"],
                    }
            current_rev = current["revision"] if current is not None else 0
            entry = {
                "topic": topic,
                "status": (
                    "resolved"
                    if active_resolution is not None
                    else ("reopened" if current is not None else "pending")
                ),
                "revision": current_rev,
                "evidence_fingerprint": fp,
                "candidates": candidates,
                "resolution": active_resolution,
                "history": topic_history,
            }
            if active_resolution is not None:
                resolved_items.append(entry)
            else:
                pending_items.append(entry)

        return console._metadata(
            {
                "schema_version": 1,
                "instance_id": console.access.instance_id,
                "scope_id": scope_id,
                "content_trust": "untrusted_history",
                "pending_count": len(pending_items),
                "resolved_count": len(resolved_items),
                "conflicts": pending_items,
                "resolved": resolved_items,
            },
            privacy,
        )

    async def list_conflicts(self, console, scope_id: str, *, session_credential: str = "") -> dict:
        await console.require_scope(scope_id)
        privacy = console.request_privacy(session_credential)
        result = await run_in_threadpool(self._list_sync, console, scope_id, privacy)
        await console.require_scope(scope_id)
        return result

    def _resolve_sync(
        self, console, request: ResolveDecisionConflictRequest, privacy: CredentialFilter
    ) -> dict:
        rationale = unicodedata.normalize("NFKC", request.rationale)
        resolved_value = (
            unicodedata.normalize("NFKC", request.resolved_value)
            if request.resolved_value is not None
            else None
        )
        try:
            if rationale and privacy.protect(rationale).value != rationale:
                raise AccessError("decision_resolution_requires_refiltering", 422)
            if (
                resolved_value is not None
                and privacy.protect(resolved_value).value != resolved_value
            ):
                raise AccessError("decision_resolution_requires_refiltering", 422)
        except PrivacyError:
            raise AccessError("decision_resolution_requires_refiltering", 422) from None

        originals = console.reads.originals
        scope_id = request.scope_id
        grouped, evidence_rows = self._candidate_groups(originals, scope_id, privacy)
        items = grouped.get(request.topic)
        if not items or not is_disputed_group([item["choice"] for item in items]):
            raise AccessError("conflict_not_found", 404)

        fp = conflict_fingerprint(
            [
                (item["record_id"], item["revision"], item["value"], item["is_correction"])
                for item in items
            ]
        )
        if fp != request.expected_fingerprint:
            raise AccessError("conflict_state_changed", 409)

        selected_record_id = request.selected_record_id
        effective_value = resolved_value
        if request.action == "adopt":
            matched = next(
                (item for item in items if item["record_id"] == selected_record_id), None
            )
            if matched is None:
                raise AccessError("invalid_selected_candidate", 422)
            effective_value = unicodedata.normalize("NFKC", matched["value"])
            if privacy.protect(effective_value).value != effective_value:
                raise AccessError("decision_resolution_requires_refiltering", 422)

        evidence_ids = sorted({item["record_id"] for item in items})
        evidence_ids_json = json.dumps(evidence_ids, ensure_ascii=False, separators=(",", ":"))
        now = _now()

        # Re-verify receipts and execute optimistic concurrency update atomically.
        with self.access._connection(writing=True) as db:
            _ensure_tables(db, writing=True)
            hidden = console.ingest.suppressed(scope_id)
            for position, expected in evidence_rows.items():
                if originals._current(db, scope_id, position, hidden) != expected:
                    raise AccessError("conflict_state_changed", 409)
            existing = db.execute(
                "SELECT revision FROM cmh_decision_resolutions WHERE scope_id=? AND topic=?",
                (scope_id, request.topic),
            ).fetchone()
            current_rev = 0 if existing is None else int(existing["revision"])
            if current_rev != request.expected_revision:
                raise AccessError("conflict_state_changed", 409)
            new_rev = current_rev + 1
            if existing is None:
                db.execute(
                    "INSERT INTO cmh_decision_resolutions VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        scope_id,
                        request.topic,
                        new_rev,
                        request.action,
                        selected_record_id,
                        effective_value,
                        rationale,
                        fp,
                        evidence_ids_json,
                        now,
                    ),
                )
            else:
                db.execute(
                    "UPDATE cmh_decision_resolutions SET revision=?,action=?,"
                    "selected_record_id=?,resolved_value=?,rationale=?,"
                    "evidence_fingerprint=?,evidence_record_ids_json=?,updated_at=? "
                    "WHERE scope_id=? AND topic=?",
                    (
                        new_rev,
                        request.action,
                        selected_record_id,
                        effective_value,
                        rationale,
                        fp,
                        evidence_ids_json,
                        now,
                        scope_id,
                        request.topic,
                    ),
                )
            history_id = str(uuid4())
            db.execute(
                "INSERT INTO cmh_decision_resolution_history VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    history_id,
                    scope_id,
                    request.topic,
                    new_rev,
                    request.action,
                    selected_record_id,
                    effective_value,
                    rationale,
                    fp,
                    evidence_ids_json,
                    now,
                ),
            )

        return console._metadata(
            {
                "schema_version": 1,
                "scope_id": scope_id,
                "topic": request.topic,
                "revision": new_rev,
                "action": request.action,
                "selected_record_id": selected_record_id,
                "resolved_value": effective_value,
                "rationale": rationale,
                "evidence_fingerprint": fp,
                "evidence_record_ids": evidence_ids,
                "updated_at": now,
                "history_id": history_id,
            },
            privacy,
        )

    async def resolve_conflict(
        self,
        console,
        request: ResolveDecisionConflictRequest,
        *,
        session_credential: str = "",
    ) -> dict:
        await console.require_scope(request.scope_id)
        privacy = console.request_privacy(session_credential)
        return await run_in_threadpool(self._resolve_sync, console, request, privacy)

    @staticmethod
    def purge_receipts(db, receipts: set[str]) -> None:
        """Physically remove any resolution or audit rows referencing purged receipts."""
        if not receipts or not _ensure_tables(db, writing=False):
            return
        targets = {"cmhe:" + receipt for receipt in receipts}
        for table, key_col in (
            ("cmh_decision_resolutions", "rowid"),
            ("cmh_decision_resolution_history", "history_id"),
        ):
            rows = db.execute(
                f"SELECT {key_col}, selected_record_id, evidence_record_ids_json FROM {table}"
            ).fetchall()
            to_delete = []
            for row in rows:
                ev_ids = set(_parse_record_ids(row[2]))
                if row[1] in targets or bool(ev_ids & targets):
                    to_delete.append((row[0],))
            if to_delete:
                db.executemany(f"DELETE FROM {table} WHERE {key_col}=?", to_delete)

    @staticmethod
    def receipts_present(db, receipts: set[str]) -> bool:
        """Return True if any purged receipt is still referenced in conflict tables."""
        if not receipts or not _ensure_tables(db, writing=False):
            return False
        targets = {"cmhe:" + receipt for receipt in receipts}
        for table in _TABLES:
            for row in db.execute(
                f"SELECT selected_record_id, evidence_record_ids_json FROM {table}"
            ).fetchall():
                if row[0] in targets or bool(set(_parse_record_ids(row[1])) & targets):
                    return True
        return False
