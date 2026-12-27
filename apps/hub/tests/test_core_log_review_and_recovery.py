"""FR-10/FR-11: Core legacy log review, physical block cleanup, and restore pause (ADR-0093)."""

import asyncio
import os
import pty
import select
import shutil
import subprocess
import sys
import threading
import time
from uuid import uuid4

import pytest
from cloud_memory_hub.backup_restore import RestoreError, restore_backup
from cloud_memory_hub.backup_store import create_backup
from cloud_memory_hub.governance_core_log_review import (
    UNPROVEN_ERROR,
    execute_core_log_cleanup,
    inspect_core_legacy_logs,
    review_and_submit_core_logs,
    verify_core_log_recovery_state,
)
from cloud_memory_hub.governance_journal import GovernanceError
from test_core_records import native as core_native_fixture
from test_governance_execution import EXECUTE, PREVIEW, produce
from test_original_archive import config_for
from test_output_lineage import fixture
from test_remote_read import grant_reads

core_native = core_native_fixture


def _write_private_credentials(config):
    for name, value in (
        ("admin-token", config.admin_token.encode("ascii") + b"\n"),
        ("encryption-key", config.encryption_key + b"\n"),
    ):
        credential_path = config.config_dir / name
        credential_path.write_bytes(value)
        credential_path.chmod(0o600)


def _drive_pty_review(config, parent_operation_id, answers):
    master_fd, slave_fd = pty.openpty()
    reader = os.fdopen(slave_fd, "r", encoding="utf-8", closefd=False)
    writer = os.fdopen(slave_fd, "w", encoding="utf-8", closefd=False)
    result = {}
    error = {}

    def worker():
        try:
            result["receipt"] = review_and_submit_core_logs(
                config,
                parent_operation_id,
                reader=reader,
                writer=writer,
            )
        except BaseException as exc:
            error["exc"] = exc
        finally:
            reader.close()
            writer.close()

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    transcript = bytearray()
    answer_iter = iter(answers)
    deadline = time.monotonic() + 10
    try:
        while thread.is_alive() and time.monotonic() < deadline:
            ready, _, _ = select.select([master_fd], [], [], 0.05)
            if ready:
                try:
                    chunk = os.read(master_fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                transcript.extend(chunk)
                text = chunk.decode("utf-8", errors="ignore")
                if any(
                    marker in text
                    for marker in (
                        "输入 n 查看下一页/完成本条显示",
                        "是否批准删除该物理原始块",
                        "输入 CONFIRM 签署授权",
                    )
                ):
                    try:
                        reply = next(answer_iter)
                        os.write(master_fd, (reply + "\n").encode("utf-8"))
                    except StopIteration:
                        break
    finally:
        thread.join(timeout=5)
        os.close(master_fd)
    if "exc" in error:
        raise error["exc"]
    return result["receipt"], transcript.decode("utf-8", errors="replace")


def _create_committed_purge(config, monkeypatch):
    async def scenario():
        async with fixture(config) as (app, web):
            jobs, _, _, headers, event, _ = await produce(app, web, config, monkeypatch)
            admin = {"Authorization": "Bearer " + config.admin_token}
            await grant_reads(
                web,
                admin,
                event,
                permissions=("events:write", "memory:read", "history:read"),
                revision=3,
            )
            record = "cmhe:" + jobs[2]
            preview = await web.post(
                PREVIEW,
                headers=admin,
                json={"scope_id": event["scope_id"], "action": "purge", "record_ids": [record]},
            )
            assert preview.status_code == 200, preview.text
            operation_id = str(uuid4())
            done = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "purge",
                    "record_ids": [record],
                    "expected_view": preview.json()["view_digest"],
                    "operation_id": operation_id,
                },
            )
            assert done.status_code == 200, done.text
            return operation_id, event["scope_id"]

    return asyncio.run(scenario())


def test_core_log_review_blocks_cross_scope_and_invalid_utf8(tmp_path, monkeypatch, core_native):
    config = config_for(tmp_path)
    parent_op, _ = _create_committed_purge(config, monkeypatch)
    logs_dir = config.data_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    other_scope = str(uuid4())
    # Mixed block with foreign scope marker + invalid UTF-8 line in another file.
    (logs_dir / "core.log").write_bytes(
        core_native["strict"]["core-log"]
        + f"ERROR cmh:{uuid4()}:{other_scope} leaked foreign scope\n".encode()
        + b"ERROR safe raw block in core log\n"
    )
    (logs_dir / "diagnostic-core.jsonl").write_bytes(b"\xff\xfe invalid utf8 raw\n")

    review = inspect_core_legacy_logs(config, parent_operation_id=parent_op)
    assert len(review.files) == 2
    assert len(review.blocks) == 2
    by_key = {block.file_key: block for block in review.blocks}
    assert by_key["core.log"].blocked is True
    assert by_key["core.log"].block_reason == "cross_scope_marker"
    assert by_key["diagnostic-core.jsonl"].blocked is True
    assert by_key["diagnostic-core.jsonl"].block_reason == "invalid_utf8"

    # Attempting to approve when all blocks are blocked must fail cleanly.
    with pytest.raises(GovernanceError, match="diagnostic_review_nothing_selected"):
        _drive_pty_review(config, parent_op, [])


def test_core_log_cleanup_and_identical_restored_copy_pauses_recovery(
    tmp_path, monkeypatch, core_native
):
    config = config_for(tmp_path)
    backup_root = tmp_path / "backups"
    parent_op, _ = _create_committed_purge(config, monkeypatch)
    logs_dir = config.data_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    strict_bytes = core_native["strict"]["core-log"]
    raw_bytes = b"ERROR legacy core body token_secret_should_redact=abc123456789012345\n"
    original_content = strict_bytes + raw_bytes
    core_log = logs_dir / "core.log"
    core_log.write_bytes(original_content)

    # Save a cold backup containing the legacy core log before cleanup.
    _write_private_credentials(config)
    cold_backup = create_backup(config, backup_root, revision="pre-log-clean")
    cold_path = backup_root / cold_backup["backup_id"]

    # First TTY review: page -> approve -> CONFIRM.
    receipt, transcript = _drive_pty_review(config, parent_op, ["n", "y", "CONFIRM"])
    assert "同字节恢复副本无法证明来源" in transcript
    assert "core.log" in transcript
    approval_id = receipt["approval_id"]

    cleaned = execute_core_log_cleanup(config, approval_id)
    assert cleaned.files_cleaned == 1
    assert cleaned.blocks_removed == 1
    assert cleaned.strict_frames_retained >= 1
    assert core_log.read_bytes() == strict_bytes

    # Already-executed approval cannot be reused.
    with pytest.raises(GovernanceError, match=f"^{UNPROVEN_ERROR}$"):
        execute_core_log_cleanup(config, approval_id)

    # Restoring the cold backup with the identical-byte copy must pause recovery
    # and preserve the live files untouched.
    with pytest.raises(RestoreError) as exc_info:
        restore_backup(config, cold_path, backup_root)
    assert exc_info.value.code == UNPROVEN_ERROR
    assert core_log.read_bytes() == strict_bytes

    # Copying the identical-byte old file back directly must also pause verification
    # without deleting the restored copy.
    backup_copy = tmp_path / "old-core.log"
    backup_copy.write_bytes(original_content)
    shutil.copyfile(backup_copy, core_log)
    with pytest.raises(GovernanceError, match=f"^{UNPROVEN_ERROR}$"):
        verify_core_log_recovery_state(config)
    assert core_log.read_bytes() == original_content

    # Fresh inspection marks it as unproven_restored_copy=True.
    re_review = inspect_core_legacy_logs(config, parent_operation_id=parent_op)
    assert len(re_review.blocks) == 1
    assert re_review.blocks[0].unproven_restored_copy is True

    # Re-review and sign a brand-new approval bound to the new file instance -> succeeds.
    receipt2, transcript2 = _drive_pty_review(config, parent_op, ["n", "y", "CONFIRM"])
    assert "检测到与已清理指纹相同的副本" in transcript2
    cleaned2 = execute_core_log_cleanup(config, receipt2["approval_id"])
    assert cleaned2.blocks_removed == 1
    assert core_log.read_bytes() == strict_bytes
    assert verify_core_log_recovery_state(config)["unproven_copies"] == 0


def test_core_log_cli_requires_writers_stopped_flag(tmp_path):
    for subcommand, extra in (
        ("core-log-review", ["--operation-id", str(uuid4())]),
        ("core-log-cleanup", ["--approval-id", str(uuid4())]),
    ):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "cloud_memory_hub",
                subcommand,
                "--data-dir",
                str(tmp_path / "data"),
                "--config-dir",
                str(tmp_path / "config"),
                "--governance-dir",
                str(tmp_path / "governance"),
                *extra,
            ],
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        assert "--writers-stopped" in (proc.stdout + proc.stderr)
