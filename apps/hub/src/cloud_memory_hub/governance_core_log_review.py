"""Stopped-service review, physical grant signing and recovery gating for legacy Core logs.

Implements ADR-0047 and ADR-0093:
- PhysicalRecordGrant binds a concrete file instance (dev, ino, sha256, byte_length),
  exact raw block (offset, byte_length, sha256) and committed parent purge operation_id.
- Cleaned file/block fingerprints are signed into governance_dir/core-log-governance.sqlite3.
- Restoring an identical-byte copy without fresh provenance/review pauses recovery and
  leaves the file untouched until an administrator completes a new TTY review and cleanup.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import stat
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4
from weakref import WeakKeyDictionary

from cloud_memory_hub import diagnostics
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.governance_authority import open_authority
from cloud_memory_hub.governance_core_records import CoreFramer, CoreRecordError
from cloud_memory_hub.governance_diagnostic_inventory import _CORE_NAMES, InventoryBudget
from cloud_memory_hub.governance_diagnostic_review import (
    MAX_DISPLAY_BYTES,
    _answer,
    _BoundedWriter,
    _scope_conflict,
    _terminal_text,
    _tty,
    _write,
)
from cloud_memory_hub.governance_execution_store import ExecutionStore
from cloud_memory_hub.governance_journal import GovernanceError, _json
from cloud_memory_hub.privacy import CredentialFilter, PrivacyError
from cloud_memory_hub.remote_access import DeviceAccessStore
from cloud_memory_hub.sqlite_connection import TrackedSQLiteConnection
from cloud_memory_hub.storage_lease import StorageLease

SCHEMA = 1
STORE_FILENAME = "core-log-governance.sqlite3"
UNPROVEN_ERROR = "diagnostic_core_unproven_copy_review_required"
CoreDomain = Literal["core-log", "core-diagnostic"]

_REVIEWS: WeakKeyDictionary = WeakKeyDictionary()
_APPROVALS: WeakKeyDictionary = WeakKeyDictionary()


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest(value) -> str:
    return _sha256_bytes(_json(value).encode("utf-8"))


@dataclass(frozen=True, slots=True)
class PhysicalRecordGrant:
    """Exact physical raw block bound to one concrete file instance and parent purge."""

    domain: CoreDomain
    file_key: str
    file_dev: int
    file_ino: int
    file_sha256: str
    file_bytes: int
    offset: int
    byte_length: int
    sha256: str
    parent_operation_id: str

    def __post_init__(self):
        if (
            self.domain not in _CORE_NAMES
            or self.file_key not in _CORE_NAMES[self.domain]
            or type(self.file_dev) is not int
            or type(self.file_ino) is not int
            or type(self.file_bytes) is not int
            or self.file_bytes <= 0
            or type(self.offset) is not int
            or self.offset < 0
            or type(self.byte_length) is not int
            or self.byte_length <= 0
            or self.offset + self.byte_length > self.file_bytes
        ):
            raise GovernanceError("diagnostic_core_grant_invalid")
        try:
            canonical_uuid(self.parent_operation_id)
        except (ValueError, TypeError, AttributeError):
            raise GovernanceError("diagnostic_core_grant_invalid") from None
        for h in (self.file_sha256, self.sha256):
            if (
                not isinstance(h, str)
                or len(h) != 64
                or any(c not in "0123456789abcdef" for c in h)
            ):
                raise GovernanceError("diagnostic_core_grant_invalid")


@dataclass(frozen=True, slots=True)
class CoreLogFileState:
    domain: CoreDomain
    file_key: str
    file_dev: int
    file_ino: int
    file_bytes: int
    file_sha256: str
    strict_count: int
    raw_count: int


@dataclass(frozen=True, slots=True)
class CoreLogBlock:
    domain: CoreDomain
    file_key: str
    file_dev: int
    file_ino: int
    file_bytes: int
    file_sha256: str
    offset: int
    byte_length: int
    sha256: str
    text: str = field(repr=False)
    redacted: bool
    blocked: bool
    unproven_restored_copy: bool
    block_reason: str | None = None


@dataclass(frozen=True, eq=False, slots=True, weakref_slot=True)
class CoreLogReview:
    instance_id: str
    ledger_id: str
    logs_root: Path
    parent_operation_id: str | None
    files: tuple[CoreLogFileState, ...]
    blocks: tuple[CoreLogBlock, ...] = field(repr=False)
    digest: str
    budget: InventoryBudget


@dataclass(frozen=True, eq=False, slots=True, weakref_slot=True)
class CoreLogApproval:
    approval_id: str
    parent_operation_id: str
    review_digest: str
    grants: tuple[PhysicalRecordGrant, ...]


@dataclass(frozen=True, slots=True)
class CoreLogCleanupResult:
    approval_id: str
    parent_operation_id: str
    files_cleaned: int
    blocks_removed: int
    strict_frames_retained: int


class CoreLogGovernanceStore:
    """Signed side ledger in governance_dir; lazily created only on first write."""

    def __init__(self, journal, *, read_only: bool = False):
        self.journal = journal
        self.path = journal.path.with_name(STORE_FILENAME)
        self.read_only = read_only

    def _sign(self, values) -> str:
        return self.journal._mac("core-log-v1", values)

    def _check(self, row, table: str) -> None:
        values = [row[key] for key in row.keys() if key != "signature"]
        if not hmac.compare_digest(row["signature"], self._sign([table, *values])):
            raise GovernanceError("diagnostic_core_ledger_tampered")

    def _connection(self, *, writing: bool = False):
        if writing and self.read_only:
            raise GovernanceError("diagnostic_core_ledger_read_only")
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            DeviceAccessStore._check_private(self.path.parent, directory=True)
            if writing and not self.path.exists():
                descriptor = os.open(
                    self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
                )
                os.close(descriptor)
            DeviceAccessStore._check_private(self.path)
            mode = "ro" if self.read_only else "rw"
            db = sqlite3.connect(
                self.path.as_uri() + "?mode=" + mode,
                uri=True,
                timeout=10,
                factory=TrackedSQLiteConnection,
            )
            db.row_factory = sqlite3.Row
            try:
                if self.read_only:
                    db.execute("PRAGMA query_only=ON")
                else:
                    db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0 and writing:
                    db.execute(
                        "CREATE TABLE approvals ("
                        "approval_id TEXT PRIMARY KEY,"
                        "parent_operation_id TEXT NOT NULL,"
                        "review_digest TEXT NOT NULL,"
                        "grants_json TEXT NOT NULL,"
                        "state TEXT NOT NULL CHECK(state IN ('approved','executed')),"
                        "created_at TEXT NOT NULL,"
                        "executed_at TEXT,"
                        "signature TEXT NOT NULL)"
                    )
                    db.execute(
                        "CREATE TABLE purged_fingerprints ("
                        "fingerprint_id TEXT PRIMARY KEY,"
                        "domain TEXT NOT NULL,"
                        "file_key TEXT NOT NULL,"
                        "file_sha256 TEXT NOT NULL,"
                        "file_bytes INTEGER NOT NULL,"
                        "block_sha256 TEXT NOT NULL,"
                        "file_dev INTEGER NOT NULL,"
                        "file_ino INTEGER NOT NULL,"
                        "parent_operation_id TEXT NOT NULL,"
                        "approval_id TEXT NOT NULL,"
                        "executed_at TEXT NOT NULL,"
                        "signature TEXT NOT NULL)"
                    )
                    db.execute(f"PRAGMA user_version={SCHEMA}")
                elif version != SCHEMA:
                    raise GovernanceError("diagnostic_core_ledger_version_unsupported")
                yield db
                db.close_cursors()
                db.commit()
            except BaseException:
                db.close_cursors()
                db.rollback()
                raise
            finally:
                db.close()

        return _ctx()

    def exists(self) -> bool:
        return self.path.exists()

    def fingerprints(self) -> tuple[set[str], set[str], set[tuple[str, str, int, int]]]:
        """Return (purged_file_sha256s, purged_block_sha256s, executed_file_instances)."""
        if not self.path.exists():
            return set(), set(), set()
        with self._connection() as db:
            rows = db.execute("SELECT * FROM purged_fingerprints").fetchall()
        files, blocks, instances = set(), set(), set()
        for row in rows:
            self._check(row, "purged_fingerprints")
            files.add(row["file_sha256"])
            blocks.add(row["block_sha256"])
            instances.add((row["domain"], row["file_key"], row["file_dev"], row["file_ino"]))
        return files, blocks, instances

    def has_fingerprints(self) -> bool:
        files, blocks, _ = self.fingerprints()
        return bool(files or blocks)

    def save_approval(
        self,
        *,
        approval_id: str,
        parent_operation_id: str,
        review_digest: str,
        grants: tuple[PhysicalRecordGrant, ...],
    ) -> dict:
        grants_json = _json([asdict(grant) for grant in grants])
        created_at = _now()
        values = [
            approval_id,
            parent_operation_id,
            review_digest,
            grants_json,
            "approved",
            created_at,
            None,
        ]
        signature = self._sign(["approvals", *values])
        with self._connection(writing=True) as db:
            existing = db.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
            if existing is not None:
                self._check(existing, "approvals")
                if (
                    existing["parent_operation_id"] != parent_operation_id
                    or existing["review_digest"] != review_digest
                    or existing["grants_json"] != grants_json
                ):
                    raise GovernanceError("diagnostic_core_approval_conflict")
                return dict(existing)
            db.execute(
                "INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?)",
                (*values, signature),
            )
        return {
            "approval_id": approval_id,
            "parent_operation_id": parent_operation_id,
            "review_digest": review_digest,
            "state": "approved",
            "created_at": created_at,
        }

    def get_approval(self, approval_id: str) -> tuple[dict, tuple[PhysicalRecordGrant, ...]]:
        if not self.path.exists():
            raise GovernanceError("diagnostic_core_approval_not_found")
        with self._connection() as db:
            row = db.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
        if row is None:
            raise GovernanceError("diagnostic_core_approval_not_found")
        self._check(row, "approvals")
        items = json.loads(row["grants_json"])
        grants = tuple(PhysicalRecordGrant(**item) for item in items)
        return dict(row), grants

    def mark_executed(
        self,
        approval_id: str,
        grants: tuple[PhysicalRecordGrant, ...],
        *,
        executed_at: str | None = None,
    ) -> None:
        stamp = executed_at or _now()
        with self._connection(writing=True) as db:
            row = db.execute(
                "SELECT * FROM approvals WHERE approval_id=?", (approval_id,)
            ).fetchone()
            if row is None:
                raise GovernanceError("diagnostic_core_approval_not_found")
            self._check(row, "approvals")
            if row["state"] == "executed":
                raise GovernanceError(UNPROVEN_ERROR)
            updated = [
                row["approval_id"],
                row["parent_operation_id"],
                row["review_digest"],
                row["grants_json"],
                "executed",
                row["created_at"],
                stamp,
            ]
            sig = self._sign(["approvals", *updated])
            db.execute(
                "UPDATE approvals SET state='executed', executed_at=?, signature=? "
                "WHERE approval_id=?",
                (stamp, sig, approval_id),
            )
            for grant in grants:
                fp_id = _digest(
                    [
                        approval_id,
                        grant.domain,
                        grant.file_key,
                        grant.file_dev,
                        grant.file_ino,
                        grant.file_sha256,
                        grant.offset,
                        grant.sha256,
                    ]
                )
                fp_values = [
                    fp_id,
                    grant.domain,
                    grant.file_key,
                    grant.file_sha256,
                    grant.file_bytes,
                    grant.sha256,
                    grant.file_dev,
                    grant.file_ino,
                    grant.parent_operation_id,
                    approval_id,
                    stamp,
                ]
                fp_sig = self._sign(["purged_fingerprints", *fp_values])
                db.execute(
                    "INSERT OR IGNORE INTO purged_fingerprints VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (*fp_values, fp_sig),
                )


def _open_logs_dir(logs_root: Path) -> int | None:
    if not logs_root.is_absolute() or ".." in logs_root.parts:
        raise GovernanceError("diagnostic_inventory_path_unsafe")
    descriptor = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in logs_root.parts[1:]:
            try:
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            except FileNotFoundError:
                os.close(descriptor)
                return None
            os.close(descriptor)
            descriptor = nxt
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _read_regular_file(dir_fd: int, name: str, max_bytes: int) -> tuple[os.stat_result, bytes]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise GovernanceError("diagnostic_inventory_path_unsafe")
        if info.st_size > max_bytes:
            raise GovernanceError("diagnostic_inventory_budget_exceeded")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(max_bytes + 1)
        if len(data) > max_bytes or len(data) != info.st_size:
            raise GovernanceError("diagnostic_inventory_changed")
        after = os.fstat(fd)
        if (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) != (
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
        ):
            raise GovernanceError("diagnostic_inventory_changed")
        return info, data
    finally:
        os.close(fd)


def _frame_file(domain: CoreDomain, data: bytes, budget: InventoryBudget):
    framer = CoreFramer(
        domain,
        max_line_bytes=budget.max_record_bytes,
        max_raw_block_bytes=budget.max_core_block_bytes,
    )
    try:
        frames = list(framer.feed(data))
        frames.extend(framer.finish())
    except CoreRecordError as error:
        if str(error) == "diagnostic_core_budget_exceeded":
            raise GovernanceError("diagnostic_inventory_budget_exceeded") from None
        raise GovernanceError("diagnostic_inventory_unavailable") from None
    return frames


def _scan_core_logs(
    logs_root: Path,
    *,
    expected_scope: str | None,
    privacy: CredentialFilter,
    purged_files: set[str],
    purged_blocks: set[str],
    budget: InventoryBudget,
) -> tuple[tuple[CoreLogFileState, ...], tuple[CoreLogBlock, ...]]:
    dir_fd = _open_logs_dir(logs_root)
    if dir_fd is None:
        return (), ()
    files_out: list[CoreLogFileState] = []
    blocks_out: list[CoreLogBlock] = []
    total_bytes = 0
    display_bytes = 0
    try:
        with os.scandir(dir_fd) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            domain = next((d for d, valid in _CORE_NAMES.items() if name in valid), None)
            if domain is None:
                continue
            info, data = _read_regular_file(dir_fd, name, budget.max_file_bytes)
            total_bytes += len(data)
            if total_bytes > budget.max_total_bytes:
                raise GovernanceError("diagnostic_inventory_budget_exceeded")
            file_sha = _sha256_bytes(data)
            frames = _frame_file(domain, data, budget)
            strict_count = 0
            raw_count = 0
            for frame in frames:
                if frame.kind == "strict":
                    strict_count += 1
                    continue
                raw_count += 1
                block_sha = _sha256_bytes(frame.raw)
                unproven_copy = file_sha in purged_files or block_sha in purged_blocks
                blocked = False
                block_reason = None
                redacted = False
                text = ""
                try:
                    decoded = frame.raw.decode("utf-8", errors="strict")
                except UnicodeDecodeError:
                    blocked = True
                    block_reason = "invalid_utf8"
                    text = "<invalid-utf8>"
                else:
                    if expected_scope is not None:
                        try:
                            if _scope_conflict(frame.raw, expected_scope):
                                blocked = True
                                block_reason = "cross_scope_marker"
                        except GovernanceError:
                            blocked = True
                            block_reason = "scope_unresolved"
                    try:
                        filtered = privacy.protect({"content": decoded})
                        text = filtered.value["content"]
                        redacted = filtered.redacted
                    except PrivacyError:
                        blocked = True
                        block_reason = "privacy_unavailable"
                        text = "<privacy-unavailable>"
                display_bytes += len(text.encode("utf-8"))
                if display_bytes > MAX_DISPLAY_BYTES:
                    raise GovernanceError("diagnostic_core_budget_exceeded")
                blocks_out.append(
                    CoreLogBlock(
                        domain=domain,
                        file_key=name,
                        file_dev=info.st_dev,
                        file_ino=info.st_ino,
                        file_bytes=len(data),
                        file_sha256=file_sha,
                        offset=frame.offset,
                        byte_length=len(frame.raw),
                        sha256=block_sha,
                        text=text,
                        redacted=redacted,
                        blocked=blocked,
                        unproven_restored_copy=unproven_copy,
                        block_reason=block_reason,
                    )
                )
            files_out.append(
                CoreLogFileState(
                    domain=domain,
                    file_key=name,
                    file_dev=info.st_dev,
                    file_ino=info.st_ino,
                    file_bytes=len(data),
                    file_sha256=file_sha,
                    strict_count=strict_count,
                    raw_count=raw_count,
                )
            )
    finally:
        os.close(dir_fd)
    return tuple(files_out), tuple(blocks_out)


def _review_digest(instance_id, ledger_id, parent_operation_id, files, blocks) -> str:
    return _digest(
        [
            1,
            "core-log-review-v1",
            instance_id,
            ledger_id,
            parent_operation_id,
            [asdict(f) for f in files],
            [
                [
                    b.domain,
                    b.file_key,
                    b.file_dev,
                    b.file_ino,
                    b.file_bytes,
                    b.file_sha256,
                    b.offset,
                    b.byte_length,
                    b.sha256,
                    b.redacted,
                    b.blocked,
                    b.unproven_restored_copy,
                ]
                for b in blocks
            ],
        ]
    )


def _require_committed_purge(authority, parent_operation_id: str) -> str:
    try:
        canonical_uuid(parent_operation_id)
    except (ValueError, TypeError, AttributeError):
        raise GovernanceError("governance_diagnostic_parent_unproven") from None
    store = ExecutionStore(authority.journal, read_only=True)
    if authority.journal.execution_store_id() is None:
        snapshot = store.inspect_legacy()
        operation = snapshot.operations.get(parent_operation_id)
        committed = parent_operation_id in snapshot.committed
    else:
        snapshot = store.recovery_snapshot()
        operation = snapshot.snapshot.operations.get(parent_operation_id)
        committed = parent_operation_id in snapshot.committed
    if not committed or operation is None or operation.intent.action != "purge":
        raise GovernanceError("governance_diagnostic_parent_unproven")
    return operation.intent.scope_id


def inspect_core_legacy_logs(
    config,
    *,
    parent_operation_id: str | None = None,
    budget: InventoryBudget | None = None,
) -> CoreLogReview:
    """Read-only inspection of data/logs legacy Core files and raw blocks."""
    budget = InventoryBudget() if budget is None else budget
    authority = open_authority(config, read_only=True)
    expected_scope = None
    if parent_operation_id is not None:
        scope_id = _require_committed_purge(authority, parent_operation_id)
        expected_scope = f"cmh:{authority.access.instance_id}:{scope_id}"
    ledger = CoreLogGovernanceStore(authority.journal, read_only=True)
    purged_files, purged_blocks, _ = ledger.fingerprints()
    logs_root = config.data_dir.absolute() / "logs"
    privacy = CredentialFilter((config.admin_token, config.encryption_key.decode()))
    files, blocks = _scan_core_logs(
        logs_root,
        expected_scope=expected_scope,
        privacy=privacy,
        purged_files=purged_files,
        purged_blocks=purged_blocks,
        budget=budget,
    )
    digest = _review_digest(
        authority.journal.instance_id,
        authority.journal.ledger_id,
        parent_operation_id,
        files,
        blocks,
    )
    review = CoreLogReview(
        instance_id=authority.journal.instance_id,
        ledger_id=authority.journal.ledger_id,
        logs_root=logs_root,
        parent_operation_id=parent_operation_id,
        files=files,
        blocks=blocks,
        digest=digest,
        budget=budget,
    )
    _REVIEWS[review] = digest
    return review


def confirm_core_log_review_tty(
    review: CoreLogReview,
    *,
    parent_operation_id: str,
    reader,
    writer,
    page_chars: int = 3000,
) -> CoreLogApproval:
    """Interactive TTY pagination and explicit confirmation for raw Core log blocks."""
    if type(review) is not CoreLogReview or _REVIEWS.get(review) != review.digest:
        raise GovernanceError("diagnostic_review_unproven")
    if review.parent_operation_id is not None and review.parent_operation_id != parent_operation_id:
        raise GovernanceError("diagnostic_review_selection_invalid")
    try:
        canonical_uuid(parent_operation_id)
    except (ValueError, TypeError, AttributeError):
        raise GovernanceError("governance_diagnostic_parent_unproven") from None
    if not _tty(reader) or not _tty(writer):
        raise GovernanceError("diagnostic_review_tty_required")
    if type(page_chars) is not int or not 64 <= page_chars <= 16_384:
        raise GovernanceError("diagnostic_review_pagination_invalid")
    writer = _BoundedWriter(writer)
    _write(
        writer,
        f"Core 旧日志审阅：{len(review.files)} 个文件，{len(review.blocks)} 个原始块。\n"
        "提示：同字节恢复副本无法证明来源，仅授权本次针对当前文件实例的清理。\n",
    )
    chosen: list[PhysicalRecordGrant] = []
    for index, block in enumerate(review.blocks, 1):
        _write(
            writer,
            f"\n原始块 {index}/{len(review.blocks)}：{block.domain}/{block.file_key} "
            f"offset={block.offset} bytes={block.byte_length} sha256={block.sha256}\n"
            f"文件实例 dev={block.file_dev} ino={block.file_ino} file_sha256={block.file_sha256}\n",
        )
        if block.unproven_restored_copy:
            _write(
                writer,
                "警告：检测到与已清理指纹相同的副本，无法证明来源；请重新核对后再决定。\n",
            )
        if block.blocked:
            _write(writer, f"该原始块受阻（{block.block_reason}），不能批准。\n")
            continue
        if block.redacted:
            _write(writer, "隐私凭证已遮盖；以下为脱敏展示。\n")
        escaped = _terminal_text(block.text)
        pages = tuple(
            escaped[start : start + page_chars] for start in range(0, len(escaped), page_chars)
        )
        for number, page in enumerate(pages, 1):
            _write(writer, f"内容页 {number}/{len(pages)}：\n{page}\n")
            if _answer(reader, writer, "输入 n 查看下一页/完成本条显示；q 取消：") != "n":
                raise GovernanceError("diagnostic_review_cancelled")
        decision = _answer(
            reader, writer, "是否批准删除该物理原始块？输入 y 批准，s 跳过，q 取消："
        )
        if decision == "q":
            raise GovernanceError("diagnostic_review_cancelled")
        if decision == "y":
            chosen.append(
                PhysicalRecordGrant(
                    domain=block.domain,
                    file_key=block.file_key,
                    file_dev=block.file_dev,
                    file_ino=block.file_ino,
                    file_sha256=block.file_sha256,
                    file_bytes=block.file_bytes,
                    offset=block.offset,
                    byte_length=block.byte_length,
                    sha256=block.sha256,
                    parent_operation_id=parent_operation_id,
                )
            )
    if not chosen:
        raise GovernanceError("diagnostic_review_nothing_selected")
    if (
        _answer(
            writer=writer,
            reader=reader,
            prompt=f"审阅摘要 {review.digest}\n共选择 {len(chosen)} 块，输入 CONFIRM 签署授权：",
        )
        != "CONFIRM"
    ):
        raise GovernanceError("diagnostic_review_cancelled")
    approval = CoreLogApproval(
        approval_id=str(uuid4()),
        parent_operation_id=parent_operation_id,
        review_digest=review.digest,
        grants=tuple(chosen),
    )
    _APPROVALS[approval] = (review, approval.grants)
    return approval


def submit_core_log_approval_locked(
    config,
    review: CoreLogReview,
    approval: CoreLogApproval,
) -> dict:
    """Persist a verified Core log approval under the caller's StorageLease."""
    if type(approval) is not CoreLogApproval or approval not in _APPROVALS:
        raise GovernanceError("diagnostic_review_confirmation_required")
    registered_review, approved_grants = _APPROVALS[approval]
    if registered_review is not review or approved_grants != approval.grants:
        raise GovernanceError("diagnostic_review_confirmation_invalid")
    fresh = inspect_core_legacy_logs(
        config,
        parent_operation_id=review.parent_operation_id,
        budget=review.budget,
    )
    if fresh.digest != review.digest:
        raise GovernanceError("diagnostic_review_changed")
    authority = open_authority(config, read_only=True)
    _require_committed_purge(authority, approval.parent_operation_id)
    store = CoreLogGovernanceStore(authority.journal, read_only=False)
    return store.save_approval(
        approval_id=approval.approval_id,
        parent_operation_id=approval.parent_operation_id,
        review_digest=approval.review_digest,
        grants=approval.grants,
    )


def execute_core_log_cleanup(config, approval_id: str) -> CoreLogCleanupResult:
    """Atomically remove only approved raw blocks from exact matching file instances."""
    try:
        canonical_uuid(approval_id)
    except (ValueError, TypeError, AttributeError):
        raise GovernanceError("diagnostic_core_approval_not_found") from None
    logs_root = config.data_dir.absolute() / "logs"
    with (
        StorageLease(config.data_dir, config.config_dir, config.governance_dir),
        diagnostics.diagnostic_file_maintenance(roots=(logs_root,)) as gate,
    ):
        authority = open_authority(config, read_only=True)
        store = CoreLogGovernanceStore(authority.journal, read_only=False)
        row, grants = store.get_approval(approval_id)
        if row["state"] != "approved":
            raise GovernanceError(UNPROVEN_ERROR)
        diagnostics.require_diagnostic_file_maintenance(gate, roots=(logs_root,))
        grouped: dict[tuple[CoreDomain, str], list[PhysicalRecordGrant]] = {}
        for grant in grants:
            grouped.setdefault((grant.domain, grant.file_key), []).append(grant)

        dir_fd = _open_logs_dir(logs_root)
        if dir_fd is None:
            raise GovernanceError(UNPROVEN_ERROR)
        blocks_removed = 0
        strict_retained = 0
        files_cleaned = 0
        budget = InventoryBudget()
        try:
            # Verify every targeted file instance matches before mutating any file.
            prepared = []
            for (domain, file_key), file_grants in sorted(grouped.items()):
                info, data = _read_regular_file(dir_fd, file_key, budget.max_file_bytes)
                file_sha = _sha256_bytes(data)
                for grant in file_grants:
                    if (
                        grant.file_dev != info.st_dev
                        or grant.file_ino != info.st_ino
                        or grant.file_bytes != len(data)
                        or grant.file_sha256 != file_sha
                    ):
                        raise GovernanceError(UNPROVEN_ERROR)
                frames = _frame_file(domain, data, budget)
                grant_map = {(grant.offset, grant.byte_length): grant for grant in file_grants}
                kept_chunks: list[bytes] = []
                matched_keys: set[tuple[int, int]] = set()
                file_strict = 0
                for frame in frames:
                    if frame.kind == "strict":
                        kept_chunks.append(frame.raw)
                        file_strict += 1
                        continue
                    key = (frame.offset, len(frame.raw))
                    grant = grant_map.get(key)
                    if grant is not None:
                        if _sha256_bytes(frame.raw) != grant.sha256:
                            raise GovernanceError(UNPROVEN_ERROR)
                        matched_keys.add(key)
                    else:
                        kept_chunks.append(frame.raw)
                if matched_keys != set(grant_map):
                    raise GovernanceError(UNPROVEN_ERROR)
                prepared.append(
                    (domain, file_key, info, b"".join(kept_chunks), len(matched_keys), file_strict)
                )

            # Atomically replace each file via private temp file + fsync + os.replace.
            for _domain, file_key, info, retained_bytes, removed_count, file_strict in prepared:
                stage = f".cmh-core-cleanup-{approval_id}-{file_key}.tmp"
                fd = os.open(
                    stage,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=dir_fd,
                )
                try:
                    os.fchmod(fd, 0o600)
                    view = memoryview(retained_bytes)
                    written_total = 0
                    while written_total < len(view):
                        n = os.write(fd, view[written_total : written_total + 64 * 1024])
                        if n <= 0:
                            raise GovernanceError("diagnostic_file_write_failed")
                        written_total += n
                    os.fsync(fd)
                finally:
                    os.close(fd)
                current = os.stat(file_key, dir_fd=dir_fd, follow_symlinks=False)
                if (current.st_dev, current.st_ino, current.st_size) != (
                    info.st_dev,
                    info.st_ino,
                    info.st_size,
                ):
                    os.unlink(stage, dir_fd=dir_fd)
                    raise GovernanceError(UNPROVEN_ERROR)
                os.replace(stage, file_key, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                os.fsync(dir_fd)
                _, verify_bytes = _read_regular_file(dir_fd, file_key, budget.max_file_bytes)
                if verify_bytes != retained_bytes:
                    raise GovernanceError("diagnostic_file_retained_unproven")
                blocks_removed += removed_count
                strict_retained += file_strict
                files_cleaned += 1
        finally:
            os.close(dir_fd)

        store.mark_executed(approval_id, grants)
    return CoreLogCleanupResult(
        approval_id=approval_id,
        parent_operation_id=row["parent_operation_id"],
        files_cleaned=files_cleaned,
        blocks_removed=blocks_removed,
        strict_frames_retained=strict_retained,
    )


def verify_core_log_recovery_state(
    config,
    *,
    logs_root: Path | None = None,
    governance_journal=None,
    budget: InventoryBudget | None = None,
) -> dict:
    """Pause recovery and preserve evidence if any purged Core byte fingerprint reappears.

    Read-only: never deletes or alters any file.
    """
    budget = InventoryBudget() if budget is None else budget
    if governance_journal is None:
        authority = open_authority(config, read_only=True)
        governance_journal = authority.journal
    ledger = CoreLogGovernanceStore(governance_journal, read_only=True)
    if not ledger.exists():
        return {"checked": False, "unproven_copies": 0}
    purged_files, purged_blocks, _ = ledger.fingerprints()
    if not purged_files and not purged_blocks:
        return {"checked": True, "unproven_copies": 0}
    target_logs = (logs_root or (config.data_dir.absolute() / "logs")).absolute()
    dir_fd = _open_logs_dir(target_logs)
    if dir_fd is None:
        return {"checked": True, "unproven_copies": 0}
    try:
        with os.scandir(dir_fd) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            domain = next((d for d, valid in _CORE_NAMES.items() if name in valid), None)
            if domain is None:
                continue
            _info, data = _read_regular_file(dir_fd, name, budget.max_file_bytes)
            file_sha = _sha256_bytes(data)
            frames = _frame_file(domain, data, budget)
            raw_frames = [frame for frame in frames if frame.kind == "raw"]
            if not raw_frames:
                continue
            if file_sha in purged_files or any(
                _sha256_bytes(frame.raw) in purged_blocks for frame in raw_frames
            ):
                # Preserve the restored file verbatim and pause recovery for fresh review.
                raise GovernanceError(UNPROVEN_ERROR)
    finally:
        os.close(dir_fd)
    return {"checked": True, "unproven_copies": 0}


def review_and_submit_core_logs(
    config,
    parent_operation_id: str,
    *,
    reader,
    writer,
    budget: InventoryBudget | None = None,
) -> dict:
    """One stopped StorageLease spans inspection, TTY confirmation and signed approval."""
    with StorageLease(config.data_dir, config.config_dir, config.governance_dir):
        review = inspect_core_legacy_logs(
            config, parent_operation_id=parent_operation_id, budget=budget
        )
        approval = confirm_core_log_review_tty(
            review,
            parent_operation_id=parent_operation_id,
            reader=reader,
            writer=writer,
        )
        return submit_core_log_approval_locked(config, review, approval)
