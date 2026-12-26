"""FR-07/08/15: media cannot block unrelated turns or leave the source device."""

import base64
import io
import json
import os
import sqlite3
from pathlib import Path

import pytest
from cloud_memory_hub.capture_store import CaptureError
from cloud_memory_hub.local_outbox import LocalOutbox, OutboxError
from cloud_memory_hub.source_capture import initialize_capture
from cryptography.fernet import Fernet
from pypdf import PdfWriter
from test_dsh_source import _capture, _records, session_file
from test_media_text import _document
from test_source_capture import (
    append,
    claude_config,
    codex_config,
    codex_header,
    codex_message,
    collect,
    native,
    payloads,
)
from test_t3_source import _add_message, _add_project, _add_thread, _setup

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}
PRIVATE = "Private text from a mixed turn"
LATER = "Valid follow-up in the same conversation."
OTHER = "Valid text from another conversation."


def _claude(tmp_path):
    outbox, config, path = claude_config(tmp_path)
    mixed = native(config, [{"type": "text", "text": PRIVATE}, IMAGE])
    append(path, mixed, native(config, LATER))
    append(path.with_name("other.jsonl"), native(config, OTHER, sessionId="other"))
    return outbox, config


def _codex(tmp_path):
    outbox, config, path = codex_config(tmp_path)
    mixed = codex_message(PRIVATE)
    mixed["payload"]["content"].append(
        {"type": "input_image", "image_url": "data:image/png;base64," + PNG}
    )
    append(path, codex_header(config), mixed, codex_message(LATER))
    other = codex_header(config)
    other["payload"]["id"] = "other"
    append(path.with_name("rollout-other.jsonl"), other, codex_message(OTHER))
    return outbox, config


def _dsh(tmp_path):
    outbox, config = _capture(tmp_path, records=[])
    root = Path(config.source_root)
    mixed = _records(config.workspace, attachment=IMAGE)[1]
    mixed["data"]["content"][0]["text"] = PRIVATE
    follow = _records(config.workspace)[1]
    follow["data"]["id"] = "later"
    follow["seq"] = 2
    follow["data"]["content"][0]["text"] = LATER
    session_file(root, config.workspace, [mixed, follow], session="mixed")
    other = _records(config.workspace)[1]
    other["data"]["content"][0]["text"] = OTHER
    session_file(root, config.workspace, [other], session="other")
    return outbox, config


def _t3(tmp_path):
    outbox, config, root, _, con = _setup(tmp_path, wal=True)
    (root / "attachments").mkdir(mode=0o700)
    (root / "attachments" / "image.png").write_bytes(base64.b64decode(PNG))
    try:
        _add_project(con, "project", config.workspace)
        for thread in ("mixed", "other"):
            _add_thread(con, thread, "project")
        _add_message(
            con,
            "private",
            "mixed",
            text=PRIVATE,
            attachments=[{"id": "image", "type": "image", "mimeType": "image/png"}],
        )
        _add_message(con, "later", "mixed", text=LATER)
        _add_message(con, "other", "other", text=OTHER)
        con.commit()
    finally:
        con.close()
    return outbox, config


def _reopen(outbox):
    return LocalOutbox(outbox.path, instance_id=outbox.instance_id, device_id=outbox.device_id)


@pytest.mark.parametrize("setup", [_claude, _codex, _dsh, _t3])
def test_isolate_mixed_turn_and_resume_across_restarts(tmp_path, setup):
    outbox, config = setup(tmp_path)
    batches = [collect(_reopen(outbox), config, max_messages=1) for _ in range(3)]
    assert [b["queued"] for b in batches] == [1, 1, 0]
    assert sum(b["skipped"].get("source_media_not_supported", 0) for b in batches) == 1
    assert not any(b["duplicates"] for b in batches)
    rows = payloads(outbox)
    assert {row["content"]["messages"][0]["text"] for row in rows} == {LATER, OTHER}
    assert len({row["conversation_id"] for row in rows}) == 2
    assert "source_media_not_supported" not in collect(_reopen(outbox), config)["skipped"]

    enabled = config.model_copy(update={"media_text_extraction": True})
    retry = collect(_reopen(outbox), enabled)
    assert retry["queued"] == 0
    assert retry["skipped"]["source_media_not_supported"] == 1
    assert collect(_reopen(outbox), enabled)["skipped"] == {}
    assert payloads(outbox) == rows
    for value in (PRIVATE, PNG):
        assert value not in json.dumps([batches, retry, rows])
        assert value.encode() not in outbox.path.read_bytes()


def test_opt_in_replay_does_not_import_pre_seed_t3_history(tmp_path):
    outbox, config, root, _, con = _setup(tmp_path, wal=True)
    (root / "attachments").mkdir(mode=0o700)
    (root / "attachments" / "note.txt").write_text("Derived attachment.")
    try:
        _add_project(con, "project", config.workspace)
        _add_thread(con, "thread", "project")
        _add_message(con, "old", "thread", text="Before opt-in boundary.")
        con.commit()
        initialize_capture(outbox, config, from_now=True)
        _add_message(
            con,
            "new",
            "thread",
            text="See note.",
            attachments=[{"id": "note", "name": "note.txt", "mimeType": "text/plain"}],
        )
        _add_message(con, "later", "thread", text=LATER)
        con.commit()
    finally:
        con.close()
    assert collect(outbox, config)["queued"] == 1
    enabled = config.model_copy(update={"media_text_extraction": True})
    assert collect(_reopen(outbox), enabled, max_messages=1)["queued"] == 1
    assert collect(_reopen(outbox), enabled)["duplicates"] == 1
    rows = payloads(outbox)
    assert len(rows) == 2
    assert "Before opt-in boundary." not in json.dumps(rows)
    assert "Derived attachment." in json.dumps(rows)


def test_replay_preserves_first_deferred_doc_until_commit(tmp_path, monkeypatch):
    outbox, config, path = claude_config(tmp_path)
    doc = {
        "type": "document",
        "source": {"type": "text", "media_type": "text/plain", "data": "Note."},
    }
    append(path, native(config, LATER))
    assert collect(outbox, config)["queued"] == 1
    append(path, native(config, [doc]), native(config, OTHER), native(config, [doc]))
    assert collect(_reopen(outbox), config, max_messages=1)["queued"] == 1
    assert collect(_reopen(outbox), config)["skipped"]["source_media_not_supported"] == 1

    def fail(*args):
        raise OSError("synthetic storage interruption")

    enabled = config.model_copy(update={"media_text_extraction": True})
    with monkeypatch.context() as m:
        m.setattr(LocalOutbox, "_insert_event", fail)
        with pytest.raises(OutboxError, match="outbox_unavailable"):
            collect(_reopen(outbox), enabled)
    assert len(payloads(outbox)) == 2
    assert collect(_reopen(outbox), enabled, max_messages=1)["queued"] == 1
    result = collect(_reopen(outbox), enabled)
    assert result["queued"] == result["duplicates"] == 1
    assert len(payloads(outbox)) == 4
    assert collect(_reopen(outbox), enabled)["queued"] == 0


@pytest.mark.parametrize("source", [{}, {"type": "base64", "data": "%%%"}])
def test_malformed_attachment_does_not_advance_past_the_error(tmp_path, source):
    outbox, config, path = claude_config(tmp_path)
    bad = {"type": "document", "source": source}
    append(path, native(config, [bad]), native(config, LATER))
    enabled = config.model_copy(update={"media_text_extraction": True})
    for _ in range(2):
        with pytest.raises(CaptureError, match="media_source_invalid"):
            collect(_reopen(outbox), enabled)
    assert not outbox.pending()


@pytest.mark.parametrize(
    "record", [{"type": "image"}, {"image_url": "data:image/png;base64," + PNG}]
)
def test_t3_context_with_only_inline_image_metadata_is_rejected(tmp_path, record):
    outbox, config, _, _, con = _setup(tmp_path)
    try:
        _add_project(con, "project", config.workspace)
        _add_thread(con, "thread", "project")
        _add_message(con, "image", "thread", text=PRIVATE, context={"records": [record]})
        _add_message(con, "text", "thread", text=LATER)
        con.commit()
    finally:
        con.close()
    result = collect(outbox, config)
    assert result["skipped"] == {"source_media_not_supported": 1}
    assert result["queued"] == 1
    assert payloads(outbox)[0]["content"]["messages"][0]["text"] == LATER


def test_missing_t3_replay_anchor_cannot_restore_pre_seed_messages(tmp_path):
    outbox, config, _, _, con = _setup(tmp_path, wal=True)
    try:
        _add_project(con, "project", config.workspace)
        _add_thread(con, "thread", "project")
        _add_message(con, "old", "thread", text="Outside authorized history.")
        _add_message(con, "boundary", "thread")
        con.commit()
        initialize_capture(outbox, config, from_now=True)
        _add_message(con, "image", "thread", text=PRIVATE, attachments=[{"type": "image"}])
        _add_message(con, "later", "thread", text=LATER)
        con.commit()
        assert collect(outbox, config)["queued"] == 1
        con.execute("DELETE FROM orchestration_v2_projection_messages WHERE message_id='boundary'")
        con.commit()
        enabled = config.model_copy(update={"media_text_extraction": True})
        for _ in range(2):
            with pytest.raises(CaptureError, match="source_checkpoint_invalid"):
                collect(_reopen(outbox), enabled)
        assert [r["content"]["messages"][0]["text"] for r in payloads(outbox)] == [LATER]
    finally:
        con.close()


def test_t3_edit_of_current_watermark_preserves_the_cutoff(tmp_path):
    outbox, config, _, _, con = _setup(tmp_path, wal=True)
    try:
        _add_project(con, "project", config.workspace)
        _add_thread(con, "thread", "project")
        _add_message(con, "old", "thread", text="Outside authorized history.")
        _add_message(con, "boundary", "thread")
        con.commit()
        initialize_capture(outbox, config, from_now=True)
        con.execute(
            "UPDATE orchestration_v2_projection_messages SET updated_at=?, payload_json=? "
            "WHERE message_id='boundary'",
            ("2026-11-24T02:00:00.000Z", json.dumps({"text": LATER, "role": "user"})),
        )
        con.commit()
        assert collect(outbox, config)["queued"] == 1
        assert payloads(outbox)[0]["content"]["messages"][0]["text"] == LATER
    finally:
        con.close()


def test_same_size_rewrite_before_valid_tail_resets_deferred_position(tmp_path):
    outbox, config, path = claude_config(tmp_path)
    replaced = native(config, [_document("note.md", "text/markdown", b"Rewritten content.")])
    initial = native(config, "")
    initial["message"]["content"] = "x" * (len(json.dumps(replaced)) - len(json.dumps(initial)))
    tail = native(config, LATER)
    append(path, initial, tail)
    assert collect(outbox, config)["queued"] == 2
    before = path.stat()
    path.write_text(json.dumps(replaced) + "\n" + json.dumps(tail) + "\n")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    assert collect(_reopen(outbox), config)["skipped"] == {"source_media_not_supported": 1}
    enabled = config.model_copy(update={"media_text_extraction": True})
    result = collect(_reopen(outbox), enabled)
    assert result["queued"] == result["duplicates"] == 1
    assert "Rewritten content." in json.dumps(payloads(outbox))


@pytest.mark.parametrize("field", ["file_key", "file_identity", "checkpoint"])
def test_invalid_sealed_replay_position_stops_before_read(tmp_path, field):
    outbox, config, path = claude_config(tmp_path)
    append(path, native(config, LATER), native(config, [IMAGE]))
    assert collect(outbox, config)["queued"] == 1
    cipher = Fernet((outbox.path.parent / "capture-key").read_bytes())
    with sqlite3.connect(outbox.path) as db:
        (sealed,) = db.execute("SELECT sealed FROM capture_cursors").fetchone()
        state = json.loads(cipher.decrypt(sealed))
        state["media_resume"][field] = "" if field == "checkpoint" else "x" * 64
        db.execute(
            "UPDATE capture_cursors SET sealed=?", (cipher.encrypt(json.dumps(state).encode()),)
        )
    with pytest.raises(CaptureError, match="capture_state_corrupted"):
        collect(_reopen(outbox), config.model_copy(update={"media_text_extraction": True}))
    assert len(payloads(outbox)) == 1


def test_unsupported_documents_skip_only_the_complete_mixed_record(tmp_path):
    outbox, config, path = claude_config(tmp_path)
    enabled = config.model_copy(update={"media_text_extraction": True})
    docs = [
        _document("ref", "text/plain", "https://example.invalid", source_type="url"),
        _document("file.docx", "application/vnd.openxmlformats", b"PK"),
    ]
    for encrypted in (False, True):
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=100)
        if encrypted:
            pdf.encrypt("synthetic")
        stream = io.BytesIO()
        pdf.write(stream)
        docs.append(_document("sample.pdf", "application/pdf", stream.getvalue()))
    for doc in docs:
        append(path, native(config, [{"type": "text", "text": PRIVATE}, doc]))
    append(path, native(config, LATER))
    assert collect(outbox, enabled)["skipped"] == {"source_media_not_supported": len(docs)}
    assert [r["content"]["messages"][0]["text"] for r in payloads(outbox)] == [LATER]
    assert collect(_reopen(outbox), enabled)["skipped"] == {}
