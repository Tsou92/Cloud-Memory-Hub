"""Synthetic isolation tests for OpenCode, WorkBuddy, Hermes, and Antigravity imports.

Covers FR-02, FR-07, FR-08, FR-10, FR-15 (ADR-0086, ADR-0090). Never reads real
user host directories; all transcripts, databases, and attachments live in tmp_path.
"""

import asyncio
import base64
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cloud_memory_hub.capture_store import CaptureError
from cloud_memory_hub.events import EventEnvelope
from cloud_memory_hub.governance_execution import ExecutionStore
from cloud_memory_hub.governance_journal import GovernanceJournal, Intent
from cloud_memory_hub.governance_sources import SourceSuppression, capture_rules
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.remote_access import (
    AccessError,
    DeviceAccessStore,
    GrantRequest,
    NamedResource,
    ScopeGrant,
)
from cloud_memory_hub.remote_ingest import RemoteIngest, SourceRegistration
from cloud_memory_hub.source_capture import (
    SourceConfiguration,
    collect_source,
    initialize_capture,
)

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
IMAGE_BLOCK = {
    "type": "image",
    "source": {"type": "base64", "media_type": "image/png", "data": PNG},
}
DOC_TEXT = "Synthetic attachment document body for extraction verification."
DOC_BLOCK = {
    "type": "document",
    "name": "notes.txt",
    "source": {
        "type": "base64",
        "media_type": "text/plain",
        "data": base64.b64encode(DOC_TEXT.encode()).decode(),
    },
}
PRIVATE_MIXED = "Private text inside a mixed image message must stay local."
USER_FIRST = "First synthetic user prompt covering project configuration details."
ASSISTANT_FIRST = "First synthetic assistant reply summarizing the configuration steps."
OTHER_WS_TEXT = "Unrelated workspace message must never enter this project scope."
FOLLOWUP_TEXT = "Follow-up incremental synthetic message captured after initial import."
THINKING_TEXT = "Internal planner reasoning must never be imported or stored."


def _write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records))


def _append_jsonl(path: Path, *records: dict) -> None:
    with path.open("a", encoding="utf-8") as handle:
        for item in records:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def _new_outbox(base: Path, *, instance_id=None, device_id=None, credentials=()) -> LocalOutbox:
    outbox = LocalOutbox.initialize(
        base / "outbox.sqlite3",
        instance_id=instance_id or str(uuid4()),
        device_id=device_id or str(uuid4()),
    )
    if credentials:
        outbox.privacy = CredentialFilter(credentials)
    return outbox


def _reopen(outbox: LocalOutbox, *, credentials=()) -> LocalOutbox:
    reopened = LocalOutbox(outbox.path, instance_id=outbox.instance_id, device_id=outbox.device_id)
    if credentials:
        reopened.privacy = CredentialFilter(credentials)
    return reopened


def _payloads(outbox: LocalOutbox) -> list[dict]:
    return [json.loads(item.payload) for item in outbox.pending(limit=128)]


def _config(
    adapter_id: str,
    root: Path,
    workspace: str,
    *,
    source_id=None,
    scope_id=None,
    media_text_extraction=False,
) -> SourceConfiguration:
    return SourceConfiguration(
        adapter_id=adapter_id,
        source_id=source_id or str(uuid4()),
        scope_id=scope_id or str(uuid4()),
        source_root=str(root),
        workspace=workspace,
        media_text_extraction=media_text_extraction,
    )


def _create_opencode_db(db_path: Path, *, wal: bool = True) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.executescript(
        """
        CREATE TABLE session (id TEXT PRIMARY KEY, directory TEXT);
        CREATE TABLE message (
            id TEXT PRIMARY KEY, session_id TEXT, time_created INTEGER, data TEXT
        );
        CREATE TABLE part (id TEXT PRIMARY KEY, message_id TEXT, time_created INTEGER, data TEXT);
        """
    )
    return con


def _add_opencode_msg(con, msg_id, session_id, role, parts, ts=1_789_000_000_000):
    con.execute(
        "INSERT INTO message VALUES (?,?,?,?)",
        (msg_id, session_id, ts, json.dumps({"role": role})),
    )
    for idx, (part_id, part_data) in enumerate(parts):
        con.execute(
            "INSERT INTO part VALUES (?,?,?,?)",
            (part_id, msg_id, ts + idx, json.dumps(part_data)),
        )


def _create_hermes_db(db_path: Path, *, wal: bool = True) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.executescript(
        """
        CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, cwd TEXT);
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            role TEXT,
            content TEXT,
            timestamp REAL,
            platform_message_id TEXT,
            active INTEGER,
            tool_name TEXT,
            tool_calls TEXT
        );
        """
    )
    return con


def _setup_workbuddy(
    tmp_path: Path,
    *,
    token_marker: str | None = None,
    include_media: bool = False,
    include_doc: bool = False,
    include_other_ws: bool = False,
    state_name: str = "state",
):
    root = tmp_path / "workbuddy"
    root.mkdir(mode=0o700)
    workspace = str(tmp_path / "project")
    other_ws = str(tmp_path / "other-project")
    (root / "wb-conv-1.meta.json").write_text(
        json.dumps({"sourceConversationId": "wb-conv-1", "cwd": workspace})
    )
    first_text = f"{USER_FIRST} token={token_marker}" if token_marker else USER_FIRST
    records = [
        {
            "type": "message",
            "id": "wb-compact-1",
            "sessionId": "wb-conv-1",
            "role": "user",
            "content": [{"type": "text", "text": "internal compact summary"}],
            "providerData": {"isCompactInternal": True},
            "timestamp": "2026-12-26T10:00:00Z",
        },
        {
            "type": "message",
            "id": "wb-u-1",
            "sessionId": "wb-conv-1",
            "role": "user",
            "content": [{"type": "text", "text": first_text}],
            "timestamp": "2026-12-26T10:00:01Z",
        },
        {
            "type": "message",
            "id": "wb-a-1",
            "sessionId": "wb-conv-1",
            "role": "assistant",
            "message": {"content": [{"type": "text", "text": ASSISTANT_FIRST}]},
            "timestamp": "2026-12-26T10:00:02Z",
        },
    ]
    if include_media:
        records.insert(
            2,
            {
                "type": "message",
                "id": "wb-mixed-1",
                "sessionId": "wb-conv-1",
                "role": "user",
                "content": [{"type": "text", "text": PRIVATE_MIXED}, IMAGE_BLOCK],
                "timestamp": "2026-12-26T10:00:01.500Z",
            },
        )
    if include_doc:
        records.append(
            {
                "type": "message",
                "id": "wb-doc-1",
                "sessionId": "wb-conv-1",
                "role": "user",
                "content": [DOC_BLOCK],
                "timestamp": "2026-12-26T10:00:03Z",
            }
        )
    target = root / "wb-conv-1.jsonl"
    _write_jsonl(target, records)
    if include_other_ws:
        (root / "wb-other.meta.json").write_text(
            json.dumps({"sourceConversationId": "wb-other", "cwd": other_ws})
        )
        _write_jsonl(
            root / "wb-other.jsonl",
            [
                {
                    "type": "message",
                    "id": "wb-other-1",
                    "sessionId": "wb-other",
                    "role": "user",
                    "content": [{"type": "text", "text": OTHER_WS_TEXT}],
                    "timestamp": "2026-12-26T10:00:04Z",
                }
            ],
        )

    def append_followup():
        _append_jsonl(
            target,
            {
                "type": "message",
                "id": "wb-u-2",
                "sessionId": "wb-conv-1",
                "role": "user",
                "content": [{"type": "text", "text": FOLLOWUP_TEXT}],
                "timestamp": "2026-12-26T10:05:00Z",
            },
        )

    def rewrite_same_size():
        old_lines = target.read_text().splitlines()
        new_rec = {
            "type": "message",
            "id": "wb-u-1",
            "sessionId": "wb-conv-1",
            "role": "user",
            "content": [{"type": "text", "text": USER_FIRST.replace("First", "Fixed")}],
            "timestamp": "2026-12-26T10:00:01Z",
        }
        old_lines[1] = json.dumps(new_rec, ensure_ascii=False)
        before = target.stat()
        target.write_text("\n".join(old_lines) + "\n")
        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))

    outbox = _new_outbox(tmp_path / state_name, credentials=(token_marker,) if token_marker else ())
    cfg = _config("workbuddy", root, workspace)
    initialize_capture(outbox, cfg)
    return SimpleNamespace(
        outbox=outbox,
        config=cfg,
        root=root,
        workspace=workspace,
        target=target,
        append_followup=append_followup,
        rewrite_same_size=rewrite_same_size,
        expected_initial=2,
        forbidden_substrings=["internal compact summary"],
    )


def _setup_opencode(
    tmp_path: Path,
    *,
    token_marker: str | None = None,
    include_media: bool = False,
    include_doc: bool = False,
    include_other_ws: bool = False,
    state_name: str = "state",
):
    root = tmp_path / "opencode"
    root.mkdir(mode=0o700)
    workspace = str(tmp_path / "project")
    other_ws = str(tmp_path / "other-project")
    db_path = root / "opencode.db"
    con = _create_opencode_db(db_path, wal=True)
    con.execute("INSERT INTO session VALUES (?,?)", ("oc-s-1", workspace))
    first_text = f"{USER_FIRST} token={token_marker}" if token_marker else USER_FIRST
    _add_opencode_msg(
        con, "oc-m-1", "oc-s-1", "user", [("oc-p-1", {"type": "text", "text": first_text})]
    )
    if include_media:
        _add_opencode_msg(
            con,
            "oc-m-mixed",
            "oc-s-1",
            "user",
            [
                ("oc-p-m1", {"type": "text", "text": PRIVATE_MIXED}),
                ("oc-p-m2", IMAGE_BLOCK),
            ],
            ts=1_789_000_000_500,
        )
    _add_opencode_msg(
        con,
        "oc-m-2",
        "oc-s-1",
        "assistant",
        [("oc-p-2", {"type": "text", "text": ASSISTANT_FIRST})],
        ts=1_789_000_001_000,
    )
    if include_doc:
        data_url = "data:text/plain;base64," + base64.b64encode(DOC_TEXT.encode()).decode()
        _add_opencode_msg(
            con,
            "oc-m-doc",
            "oc-s-1",
            "user",
            [
                (
                    "oc-p-doc",
                    {
                        "type": "file",
                        "filename": "notes.txt",
                        "mime": "text/plain",
                        "url": data_url,
                    },
                )
            ],
            ts=1_789_000_002_000,
        )
    if include_other_ws:
        con.execute("INSERT INTO session VALUES (?,?)", ("oc-other", other_ws))
        _add_opencode_msg(
            con,
            "oc-other-1",
            "oc-other",
            "user",
            [
                ("oc-other-p1", {"type": "text", "text": OTHER_WS_TEXT}),
                ("oc-other-p2", IMAGE_BLOCK),
            ],
            ts=1_789_000_003_000,
        )
    con.commit()
    con.execute("PRAGMA wal_checkpoint(FULL)")

    def append_followup():
        # Write into WAL without checkpointing to verify WAL-aware detection.
        _add_opencode_msg(
            con,
            "oc-m-3",
            "oc-s-1",
            "user",
            [("oc-p-3", {"type": "text", "text": FOLLOWUP_TEXT})],
            ts=1_789_000_010_000,
        )
        con.commit()

    outbox = _new_outbox(tmp_path / state_name, credentials=(token_marker,) if token_marker else ())
    cfg = _config("opencode", root, workspace)
    initialize_capture(outbox, cfg)
    return SimpleNamespace(
        outbox=outbox,
        config=cfg,
        root=root,
        workspace=workspace,
        target=db_path,
        con=con,
        append_followup=append_followup,
        rewrite_same_size=None,
        expected_initial=2,
        forbidden_substrings=[],
    )


def _setup_hermes_db(
    tmp_path: Path,
    *,
    token_marker: str | None = None,
    include_media: bool = False,
    include_doc: bool = False,
    include_other_ws: bool = False,
    state_name: str = "state",
):
    root = tmp_path / "hermes-db"
    root.mkdir(mode=0o700)
    workspace = str(tmp_path / "project")
    other_ws = str(tmp_path / "other-project")
    db_path = root / "state.db"
    con = _create_hermes_db(db_path, wal=True)
    con.execute("INSERT INTO sessions VALUES (?,?,?)", ("hm-s-1", "cli", workspace))
    first_text = f"{USER_FIRST} token={token_marker}" if token_marker else USER_FIRST
    con.execute(
        "INSERT INTO messages (session_id, role, content, timestamp, platform_message_id, active) "
        "VALUES (?,?,?,?,?,?)",
        ("hm-s-1", "user", "inactive row must be skipped", 1_789_000_000.0, "hm-off", 0),
    )
    con.execute(
        "INSERT INTO messages (session_id, role, content, timestamp, platform_message_id, active) "
        "VALUES (?,?,?,?,?,?)",
        ("hm-s-1", "user", first_text, 1_789_000_001.0, "hm-u-1", 1),
    )
    if include_media:
        con.execute(
            "INSERT INTO messages "
            "(session_id, role, content, timestamp, platform_message_id, active) "
            "VALUES (?,?,?,?,?,?)",
            (
                "hm-s-1",
                "user",
                json.dumps([{"type": "text", "text": PRIVATE_MIXED}, IMAGE_BLOCK]),
                1_789_000_001.5,
                "hm-mixed-1",
                1,
            ),
        )
    con.execute(
        "INSERT INTO messages (session_id, role, content, timestamp, platform_message_id, active) "
        "VALUES (?,?,?,?,?,?)",
        ("hm-s-1", "assistant", ASSISTANT_FIRST, 1_789_000_002.0, "hm-a-1", 1),
    )
    if include_doc:
        con.execute(
            "INSERT INTO messages "
            "(session_id, role, content, timestamp, platform_message_id, active) "
            "VALUES (?,?,?,?,?,?)",
            ("hm-s-1", "user", json.dumps([DOC_BLOCK]), 1_789_000_003.0, "hm-doc-1", 1),
        )
    if include_other_ws:
        con.execute("INSERT INTO sessions VALUES (?,?,?)", ("hm-other", "cli", other_ws))
        con.execute(
            "INSERT INTO messages "
            "(session_id, role, content, timestamp, platform_message_id, active) "
            "VALUES (?,?,?,?,?,?)",
            (
                "hm-other",
                "user",
                json.dumps([{"type": "text", "text": OTHER_WS_TEXT}, IMAGE_BLOCK]),
                1_789_000_004.0,
                "hm-other-1",
                1,
            ),
        )
    con.commit()
    con.execute("PRAGMA wal_checkpoint(FULL)")

    def append_followup():
        con.execute(
            "INSERT INTO messages "
            "(session_id, role, content, timestamp, platform_message_id, active) "
            "VALUES (?,?,?,?,?,?)",
            ("hm-s-1", "user", FOLLOWUP_TEXT, 1_789_000_010.0, "hm-u-2", 1),
        )
        con.commit()

    outbox = _new_outbox(tmp_path / state_name, credentials=(token_marker,) if token_marker else ())
    cfg = _config("hermes", root, workspace)
    initialize_capture(outbox, cfg)
    return SimpleNamespace(
        outbox=outbox,
        config=cfg,
        root=root,
        workspace=workspace,
        target=db_path,
        con=con,
        append_followup=append_followup,
        rewrite_same_size=None,
        expected_initial=2,
        forbidden_substrings=["inactive row must be skipped"],
    )


def _setup_hermes_jsonl(
    tmp_path: Path,
    *,
    token_marker: str | None = None,
    include_media: bool = False,
    include_doc: bool = False,
    include_other_ws: bool = False,
    state_name: str = "state",
):
    root = tmp_path / "hermes-jsonl"
    sessions = root / "sessions"
    sessions.mkdir(parents=True, mode=0o700)
    workspace = str(tmp_path / "project")
    other_ws = str(tmp_path / "other-project")
    first_text = f"{USER_FIRST} token={token_marker}" if token_marker else USER_FIRST
    records = [
        {
            "type": "message",
            "id": "hj-u-1",
            "sessionId": "hj-s-1",
            "cwd": workspace,
            "role": "user",
            "content": [{"type": "text", "text": first_text}],
            "timestamp": "2026-12-26T10:00:01Z",
        },
        {
            "type": "message",
            "id": "hj-a-1",
            "sessionId": "hj-s-1",
            "cwd": workspace,
            "role": "assistant",
            "content": [{"type": "text", "text": ASSISTANT_FIRST}],
            "timestamp": "2026-12-26T10:00:02Z",
        },
    ]
    if include_media:
        records.insert(
            1,
            {
                "type": "message",
                "id": "hj-mixed-1",
                "sessionId": "hj-s-1",
                "cwd": workspace,
                "role": "user",
                "content": [{"type": "text", "text": PRIVATE_MIXED}, IMAGE_BLOCK],
                "timestamp": "2026-12-26T10:00:01.500Z",
            },
        )
    if include_doc:
        records.append(
            {
                "type": "message",
                "id": "hj-doc-1",
                "sessionId": "hj-s-1",
                "cwd": workspace,
                "role": "user",
                "content": [DOC_BLOCK],
                "timestamp": "2026-12-26T10:00:03Z",
            }
        )
    target = sessions / "rollout-1.jsonl"
    _write_jsonl(target, records)
    if include_other_ws:
        _write_jsonl(
            sessions / "other.jsonl",
            [
                {
                    "type": "message",
                    "id": "hj-other-1",
                    "sessionId": "hj-other",
                    "cwd": other_ws,
                    "role": "user",
                    "content": [{"type": "text", "text": OTHER_WS_TEXT}],
                    "timestamp": "2026-12-26T10:00:04Z",
                }
            ],
        )

    def append_followup():
        _append_jsonl(
            target,
            {
                "type": "message",
                "id": "hj-u-2",
                "sessionId": "hj-s-1",
                "cwd": workspace,
                "role": "user",
                "content": [{"type": "text", "text": FOLLOWUP_TEXT}],
                "timestamp": "2026-12-26T10:05:00Z",
            },
        )

    def rewrite_same_size():
        lines = target.read_text().splitlines()
        updated = json.loads(lines[0])
        updated["content"][0]["text"] = USER_FIRST.replace("First", "Fixed")
        lines[0] = json.dumps(updated, ensure_ascii=False)
        before = target.stat()
        target.write_text("\n".join(lines) + "\n")
        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))

    outbox = _new_outbox(tmp_path / state_name, credentials=(token_marker,) if token_marker else ())
    cfg = _config("hermes", root, workspace)
    initialize_capture(outbox, cfg)
    return SimpleNamespace(
        outbox=outbox,
        config=cfg,
        root=root,
        workspace=workspace,
        target=target,
        append_followup=append_followup,
        rewrite_same_size=rewrite_same_size,
        expected_initial=2,
        forbidden_substrings=[],
    )


def _setup_antigravity(
    tmp_path: Path,
    *,
    token_marker: str | None = None,
    include_media: bool = False,
    include_doc: bool = False,
    include_other_ws: bool = False,
    use_full: bool = True,
    state_name: str = "state",
):
    root = tmp_path / "antigravity"
    conv_dir = root / "agy-conv-1"
    logs_dir = conv_dir / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True, mode=0o700)
    workspace = str(tmp_path / "project")
    other_ws = str(tmp_path / "other-project")
    (conv_dir / "metadata.json").write_text(
        json.dumps({"conversationId": "agy-conv-1", "workspacePaths": [workspace]})
    )
    first_text = f"{USER_FIRST} token={token_marker}" if token_marker else USER_FIRST
    records = [
        {
            "type": "USER_INPUT",
            "step_index": 0,
            "content": first_text,
            "timestamp": "2026-12-26T10:00:01Z",
        },
        {
            "type": "USER_INPUT",
            "step_index": 1,
            "content": "Truncated user text must be skipped",
            "truncated_fields": ["content"],
            "timestamp": "2026-12-26T10:00:01.200Z",
        },
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 2,
            "status": "RUNNING",
            "thinking": THINKING_TEXT,
            "content": "In-progress planner text must be skipped",
            "timestamp": "2026-12-26T10:00:01.400Z",
        },
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 3,
            "status": "DONE",
            "thinking": THINKING_TEXT,
            "content": "Intermediate tool call planner text",
            "tool_calls": [{"name": "read_file"}],
            "timestamp": "2026-12-26T10:00:01.600Z",
        },
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 4,
            "status": "DONE",
            "thinking": THINKING_TEXT,
            "content": ASSISTANT_FIRST,
            "timestamp": "2026-12-26T10:00:02Z",
        },
    ]
    if include_media:
        records.insert(
            1,
            {
                "type": "USER_INPUT",
                "step_index": 10,
                "content": [{"type": "text", "text": PRIVATE_MIXED}, IMAGE_BLOCK],
                "timestamp": "2026-12-26T10:00:01.100Z",
            },
        )
    if include_doc:
        records.append(
            {
                "type": "USER_INPUT",
                "step_index": 11,
                "content": [DOC_BLOCK],
                "timestamp": "2026-12-26T10:00:03Z",
            }
        )
    target = logs_dir / ("transcript_full.jsonl" if use_full else "transcript.jsonl")
    _write_jsonl(target, records)
    if use_full:
        # Sibling compact transcript must be ignored when transcript_full.jsonl exists.
        _write_jsonl(
            logs_dir / "transcript.jsonl",
            [
                {
                    "type": "USER_INPUT",
                    "step_index": 99,
                    "content": "stale sibling compact transcript line",
                    "timestamp": "2026-12-26T09:59:59Z",
                }
            ],
        )
    if include_other_ws:
        other_logs = root / "agy-no-ws" / ".system_generated" / "logs"
        other_logs.mkdir(parents=True, mode=0o700)
        _write_jsonl(
            other_logs / "transcript_full.jsonl",
            [
                {
                    "type": "USER_INPUT",
                    "step_index": 0,
                    "content": OTHER_WS_TEXT,
                    "timestamp": "2026-12-26T10:00:04Z",
                }
            ],
        )
        other_ws_dir = root / "agy-other-ws"
        other_ws_logs = other_ws_dir / ".system_generated" / "logs"
        other_ws_logs.mkdir(parents=True, mode=0o700)
        (other_ws_dir / "metadata.json").write_text(
            json.dumps({"conversationId": "agy-other-ws", "workspacePath": other_ws})
        )
        _write_jsonl(
            other_ws_logs / "transcript_full.jsonl",
            [
                {
                    "type": "USER_INPUT",
                    "step_index": 0,
                    "content": OTHER_WS_TEXT,
                    "timestamp": "2026-12-26T10:00:05Z",
                }
            ],
        )

    def append_followup():
        _append_jsonl(
            target,
            {
                "type": "USER_INPUT",
                "step_index": 20,
                "content": FOLLOWUP_TEXT,
                "timestamp": "2026-12-26T10:05:00Z",
            },
        )

    def rewrite_same_size():
        lines = target.read_text().splitlines()
        updated = json.loads(lines[0])
        updated["content"] = USER_FIRST.replace("First", "Fixed")
        lines[0] = json.dumps(updated, ensure_ascii=False)
        before = target.stat()
        target.write_text("\n".join(lines) + "\n")
        os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))

    outbox = _new_outbox(tmp_path / state_name, credentials=(token_marker,) if token_marker else ())
    cfg = _config("antigravity", root, workspace)
    initialize_capture(outbox, cfg)
    return SimpleNamespace(
        outbox=outbox,
        config=cfg,
        root=root,
        workspace=workspace,
        target=target,
        append_followup=append_followup,
        rewrite_same_size=rewrite_same_size,
        expected_initial=2,
        forbidden_substrings=[
            THINKING_TEXT,
            "Truncated user text",
            "In-progress planner text",
            "Intermediate tool call planner text",
            "stale sibling compact transcript line",
        ],
    )


HOST_SETUPS = [
    pytest.param(_setup_workbuddy, id="workbuddy"),
    pytest.param(_setup_opencode, id="opencode"),
    pytest.param(_setup_hermes_db, id="hermes-state-db"),
    pytest.param(_setup_hermes_jsonl, id="hermes-jsonl"),
    pytest.param(_setup_antigravity, id="antigravity-full"),
]


def _close_if_open(env) -> None:
    con = getattr(env, "con", None)
    if con is not None:
        con.close()


@pytest.mark.parametrize("setup", HOST_SETUPS)
def test_history_import_interrupt_resume_dedup_and_incremental(tmp_path, setup):
    env = setup(tmp_path)
    try:
        # Interrupt/resume with max_messages=1 and outbox reopen between batches.
        batches = [
            asyncio.run(collect_source(_reopen(env.outbox), env.config, max_messages=1))
            for _ in range(env.expected_initial + 1)
        ]
        assert [b["queued"] for b in batches] == [1] * env.expected_initial + [0]
        assert not any(b["duplicates"] for b in batches)
        rows = _payloads(env.outbox)
        assert len(rows) == env.expected_initial
        serialized = json.dumps(rows, ensure_ascii=False)
        assert USER_FIRST in serialized
        assert ASSISTANT_FIRST in serialized
        for forbidden in env.forbidden_substrings:
            assert forbidden not in serialized
        for row in rows:
            meta = row["content"]["metadata"]
            assert meta["adapter_id"] == env.config.adapter_id
            assert meta["capture_kind"] == "history_import"
            assert meta["native_conversation_id"]
            assert meta["native_message_id"]
            assert meta["origin"]

        # Immediate repeat queues nothing.
        assert asyncio.run(collect_source(_reopen(env.outbox), env.config))["queued"] == 0

        # Clearing cursors still deduplicates via capture_records.
        with sqlite3.connect(env.outbox.path) as db:
            db.execute("DELETE FROM capture_cursors")
            db.commit()
        rescan = asyncio.run(collect_source(_reopen(env.outbox), env.config))
        assert rescan["queued"] == 0
        assert rescan["duplicates"] == env.expected_initial
        assert len(_payloads(env.outbox)) == env.expected_initial

        # Incremental capture (including uncheckpointed SQLite WAL writes).
        env.append_followup()
        inc = asyncio.run(
            collect_source(_reopen(env.outbox), env.config, capture_kind="incremental_capture")
        )
        assert inc["queued"] == 1
        assert inc["duplicates"] == 0
        all_rows = _payloads(env.outbox)
        followup_rows = [
            r for r in all_rows if FOLLOWUP_TEXT in r["content"]["messages"][0]["text"]
        ]
        assert len(followup_rows) == 1
        assert followup_rows[0]["content"]["metadata"]["capture_kind"] == "incremental_capture"

        # Same-size in-place rewrite detection for JSONL hosts.
        if env.rewrite_same_size is not None:
            env.rewrite_same_size()
            rewritten = asyncio.run(
                collect_source(_reopen(env.outbox), env.config, capture_kind="incremental_capture")
            )
            assert rewritten["queued"] == 1
            revisions = [r for r in _payloads(env.outbox) if r["revision"] == 2]
            assert len(revisions) == 1
            assert "Fixed synthetic user prompt" in revisions[0]["content"]["messages"][0]["text"]
    finally:
        _close_if_open(env)


def test_antigravity_falls_back_to_transcript_jsonl_without_full(tmp_path):
    env = _setup_antigravity(tmp_path, use_full=False)
    result = asyncio.run(collect_source(env.outbox, env.config))
    assert result["queued"] == 2
    assert "source_media_not_supported" not in result["skipped"]
    serialized = json.dumps(_payloads(env.outbox), ensure_ascii=False)
    assert USER_FIRST in serialized
    assert ASSISTANT_FIRST in serialized
    assert THINKING_TEXT not in serialized


@pytest.mark.parametrize("setup", HOST_SETUPS)
def test_workspace_isolation_and_unrelated_media_do_not_block(tmp_path, setup):
    env = setup(tmp_path, include_other_ws=True)
    try:
        result = asyncio.run(collect_source(env.outbox, env.config))
        assert result["queued"] == env.expected_initial
        assert result["skipped"].get("workspace_mismatch", 0) >= 1
        assert "source_media_not_supported" not in result["skipped"]
        assert OTHER_WS_TEXT not in json.dumps(_payloads(env.outbox), ensure_ascii=False)
    finally:
        _close_if_open(env)


@pytest.mark.parametrize("setup", HOST_SETUPS)
def test_media_isolation_and_opt_in_document_extraction(tmp_path, setup):
    env = setup(tmp_path, include_media=True, include_doc=True)
    try:
        default_run = asyncio.run(collect_source(env.outbox, env.config))
        assert default_run["queued"] == env.expected_initial
        assert default_run["skipped"]["source_media_not_supported"] == 2
        serialized = json.dumps(_payloads(env.outbox), ensure_ascii=False)
        assert PRIVATE_MIXED not in serialized
        assert PNG not in serialized
        assert DOC_TEXT not in serialized

        enabled = env.config.model_copy(update={"media_text_extraction": True})
        replay = asyncio.run(collect_source(_reopen(env.outbox), enabled))
        assert replay["queued"] == 1
        # Replay resumes at the first deferred record (after USER_FIRST), so only
        # ASSISTANT_FIRST is re-seen as a duplicate.
        assert replay["duplicates"] == 1
        assert replay["skipped"]["source_media_not_supported"] == 1
        assert len(_payloads(env.outbox)) == env.expected_initial + 1
        assert asyncio.run(collect_source(_reopen(env.outbox), enabled))["skipped"] == {}
        after = json.dumps(_payloads(env.outbox), ensure_ascii=False)
        assert DOC_TEXT in after
        assert PRIVATE_MIXED not in after
        assert PNG not in after
    finally:
        _close_if_open(env)


@pytest.mark.parametrize("setup", HOST_SETUPS)
def test_credential_filtering_hides_marker_from_outbox(tmp_path, setup):
    token_marker = uuid4().hex
    env = setup(tmp_path, token_marker=token_marker)
    try:
        result = asyncio.run(
            collect_source(_reopen(env.outbox, credentials=(token_marker,)), env.config)
        )
        assert result["queued"] == env.expected_initial
        for item in env.outbox.path.parent.iterdir():
            if item.is_file():
                assert token_marker.encode() not in item.read_bytes()
        assert "<redacted-secret>" in json.dumps(_payloads(env.outbox), ensure_ascii=False)
    finally:
        _close_if_open(env)


@pytest.mark.parametrize("adapter_id", ["workbuddy", "opencode", "hermes", "antigravity"])
def test_explicit_authorization_rejects_sensitive_root_symlink_and_mismatch(
    tmp_path, monkeypatch, adapter_id
):
    monkeypatch.setenv("HOME", str(tmp_path))
    sensitive = tmp_path / "Desktop"
    sensitive.mkdir()
    outbox = _new_outbox(tmp_path / "state")
    bad_cfg = _config(adapter_id, sensitive, str(tmp_path / "project"))
    with pytest.raises(CaptureError, match="source_access_denied"):
        initialize_capture(outbox, bad_cfg)

    valid_root = tmp_path / "data"
    valid_root.mkdir(mode=0o700)
    uninit_cfg = _config(adapter_id, valid_root, str(tmp_path / "project"))
    with pytest.raises(CaptureError, match="capture_not_initialized"):
        asyncio.run(collect_source(outbox, uninit_cfg))

    initialize_capture(outbox, uninit_cfg)
    changed_ws = uninit_cfg.model_copy(update={"workspace": str(tmp_path / "other")})
    with pytest.raises(CaptureError, match="capture_binding_mismatch"):
        asyncio.run(collect_source(outbox, changed_ws))

    outside = tmp_path / "outside.jsonl"
    outside.write_text("{}\n")
    link_name = {
        "workbuddy": "linked.jsonl",
        "opencode": "opencode.db",
        "hermes": "state.db",
        "antigravity": "transcript_full.jsonl",
    }[adapter_id]
    (valid_root / link_name).symlink_to(outside)
    with pytest.raises(CaptureError, match="source_scan_"):
        asyncio.run(collect_source(outbox, uninit_cfg))


class _FakeQueue:
    def __init__(self):
        self._jobs = {}

    def submit(self, request):
        existing = self._jobs.get(request.idempotency_key)
        if existing is not None:
            return existing
        now = datetime.now(UTC).isoformat()
        job = SimpleNamespace(
            job_id=str(uuid4()),
            request_id=request.idempotency_key,
            state="queued",
            created_at=now,
            updated_at=now,
        )
        self._jobs[request.idempotency_key] = job
        return job

    def get(self, request_id):
        return self._jobs.get(request_id)


@pytest.mark.parametrize("setup", HOST_SETUPS)
def test_forget_prevents_resurrection_on_same_and_new_source(tmp_path, setup):
    env = setup(tmp_path)
    try:
        access = DeviceAccessStore(tmp_path / "hub" / "access.sqlite3")
        scope = access.create_project(NamedResource(display_name="Synthetic Project"))["project_id"]
        device = access.create_device(NamedResource(display_name="Synthetic Device"))
        access.replace_grants(
            device.device["device_id"],
            GrantRequest(
                expected_revision=1,
                grants=(ScopeGrant(scope_id=scope, permissions=("events:write",)),),
            ),
        )
        device_token = device.credential.get_secret_value()
        queue = _FakeQueue()
        ingest = RemoteIngest(access, lambda: queue)
        source = ingest.create_source(
            SourceRegistration(
                display_name="Synthetic Source",
                device_id=device.device["device_id"],
                scope_id=scope,
                adapter_id=env.config.adapter_id,
            )
        )
        journal = GovernanceJournal.initialize(
            tmp_path / "hub" / "journal.sqlite3",
            instance_id=access.instance_id,
            key=os.urandom(32),
        )
        store = ExecutionStore(journal)
        suppression = SourceSuppression(store)
        ingest.require_source_allowed = suppression.require_allowed

        assert asyncio.run(collect_source(env.outbox, env.config))["queued"] == env.expected_initial
        collected = _payloads(env.outbox)
        target_raw = next(
            row for row in collected if USER_FIRST in row["content"]["messages"][0]["text"]
        )
        event = EventEnvelope.model_validate(
            {
                **target_raw,
                "instance_id": access.instance_id,
                "device_id": device.device["device_id"],
                "source_id": source["source_id"],
                "scope_id": scope,
            }
        )
        receipt = ingest.accept(device_token, event)
        records = {"cmhe:" + receipt["receipt_id"]: "raw"}
        rules = capture_rules(journal, ingest, scope, records)
        intent = Intent(
            operation_id=str(uuid4()),
            actor_id=str(uuid4()),
            scope_id=scope,
            action="forget",
            targets=(journal.target(scope, "raw", "cmhe:" + receipt["receipt_id"]),) + tuple(rules),
        )
        store.plan(intent, records)
        journal.append(intent)
        store.complete(intent)

        # Same source revision 2 is blocked by durable source suppression.
        revised = EventEnvelope.model_validate(
            {**event.model_dump(), "event_id": str(uuid4()), "revision": 2}
        )
        with pytest.raises(AccessError) as same_err:
            ingest.accept(device_token, revised)
        assert (same_err.value.code, same_err.value.status) == ("governance_source_suppressed", 409)

        # Fresh source_id re-importing the same host transcript is blocked by content suppression.
        source_b = ingest.create_source(
            SourceRegistration(
                display_name="Synthetic Source B",
                device_id=device.device["device_id"],
                scope_id=scope,
                adapter_id=env.config.adapter_id,
            )
        )
        outbox_b = _new_outbox(tmp_path / "state-b")
        cfg_b = _config(
            env.config.adapter_id,
            env.root,
            env.workspace,
            source_id=source_b["source_id"],
            scope_id=scope,
        )
        initialize_capture(outbox_b, cfg_b)
        assert asyncio.run(collect_source(outbox_b, cfg_b))["queued"] == env.expected_initial
        reimport_raw = next(
            row
            for row in _payloads(outbox_b)
            if USER_FIRST in row["content"]["messages"][0]["text"]
        )
        reimport_event = EventEnvelope.model_validate(
            {
                **reimport_raw,
                "instance_id": access.instance_id,
                "device_id": device.device["device_id"],
                "source_id": source_b["source_id"],
                "scope_id": scope,
            }
        )
        with pytest.raises(AccessError) as content_err:
            ingest.accept(device_token, reimport_event)
        assert (content_err.value.code, content_err.value.status) == (
            "governance_content_suppressed",
            409,
        )
    finally:
        _close_if_open(env)
