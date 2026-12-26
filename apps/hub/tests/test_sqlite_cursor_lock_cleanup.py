"""Regression tests for SQLite cursor cleanup and rollback-journal lock release.

Reproduces the production deadlock where Python's ``sqlite3_close_v2()`` deferred
releasing ``SHARED`` locks whenever an unexhausted ``sqlite3.Cursor`` survived in
a stack frame (e.g., ``SourceHistory._session_briefs`` running embedding scoring
after breaking out of ``candidates``, or an exception traceback retained across
``_joined_thread``).
"""

import asyncio
import json
import sqlite3
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cloud_memory_hub.agent_access import HANDOFF_METADATA
from cloud_memory_hub.computer_inventory import ComputerInventory
from cloud_memory_hub.console_dashboard import dashboard
from cloud_memory_hub.events import EventEnvelope
from cloud_memory_hub.governance_journal import GovernanceJournal
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.remote_access import (
    AccessError,
    DeviceAccessStore,
    GrantRequest,
    NamedResource,
)
from cloud_memory_hub.remote_ingest import RemoteIngest, SourceRegistration
from cloud_memory_hub.source_history import SourceHistory
from one_memory.hy_memory_bridge import _joined_thread
from one_memory.memory_server.durable_queue import DurableWriteQueue


def _assert_immediate_write_unblocked(path):
    """Verify no leaked SHARED lock blocks an immediate rollback-journal write."""
    probe = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0.2)
    try:
        probe.execute("BEGIN IMMEDIATE")
        probe.execute("CREATE TEMP TABLE _lock_probe (id INTEGER)")
        probe.execute("INSERT INTO _lock_probe VALUES (1)")
        # Touch a real user table inside a rolled-back write or PRAGMA write so SQLite
        # upgrades RESERVED -> PENDING -> EXCLUSIVE on COMMIT.
        version = probe.execute("PRAGMA user_version").fetchone()[0]
        probe.execute(f"PRAGMA user_version={version}")
        probe.commit()
    finally:
        probe.close()


def _setup_ingest(tmp_path):
    access = DeviceAccessStore(tmp_path / "config" / "remote-access.sqlite3")
    ComputerInventory(access)
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    queue = DurableWriteQueue(tmp_path / "data" / "one-memory.sqlite3")
    ingest = RemoteIngest(access, lambda: queue)
    scope = access.create_project(NamedResource(display_name="Lock regression scope"))["project_id"]
    issued = access.create_device(NamedResource(display_name="Lock regression device"))
    device_id = issued.device["device_id"]
    access.replace_grants(
        device_id,
        GrantRequest(
            expected_revision=1,
            grants=[{"scope_id": scope, "permissions": ["events:write", "history:read"]}],
        ),
    )
    token = issued.credential.get_secret_value()
    source_id = ingest.create_source(
        SourceRegistration(
            display_name="Synthetic source",
            adapter_id="synthetic",
            device_id=device_id,
            scope_id=scope,
        )
    )["source_id"]
    privacy = CredentialFilter()

    def add_turn(conv_id, user_text, assistant_text):
        for role, text in (("user", user_text), ("assistant", assistant_text)):
            content = privacy.protect({"messages": [{"role": role, "text": text}]}).value
            event = EventEnvelope(
                event_id=str(uuid4()),
                instance_id=access.instance_id,
                device_id=device_id,
                source_id=source_id,
                scope_id=scope,
                conversation_id=conv_id,
                record_id=str(uuid4()),
                revision=1,
                kind="conversation_turn",
                content=content,
            )
            ingest.accept(token, event)

    def add_handoff(summary_text):
        payload = json.dumps(
            {
                "goal": summary_text,
                "state": "in_progress",
                "next_steps": ["Verify cursor cleanup"],
            },
            ensure_ascii=False,
        )
        content = privacy.protect(
            {
                "text": payload,
                "metadata": dict(HANDOFF_METADATA),
            }
        ).value
        event = EventEnvelope(
            event_id=str(uuid4()),
            instance_id=access.instance_id,
            device_id=device_id,
            source_id=source_id,
            scope_id=scope,
            conversation_id=str(uuid4()),
            record_id=str(uuid4()),
            revision=1,
            kind="operation",
            content=content,
        )
        ingest.accept(token, event)

    return access, ingest, scope, add_turn, add_handoff


def test_tracked_connection_releases_shared_lock_with_dangling_cursor_and_traceback(tmp_path):
    access = DeviceAccessStore(tmp_path / "config" / "remote-access.sqlite3")
    for idx in range(10):
        access.create_project(NamedResource(display_name=f"Project {idx}"))

    dangling_refs = []

    def early_break_and_raise():
        with access._connection() as db:
            cursor = db.execute("SELECT project_id FROM projects")
            dangling_refs.append(weakref.ref(cursor))
            next(cursor)
            # Break without exhausting cursor, then exit the with-block and raise.
        raise RuntimeError("simulated_post_query_failure")

    async def exercise():
        with pytest.raises(RuntimeError, match="simulated_post_query_failure"):
            await _joined_thread(early_break_and_raise)

    asyncio.run(exercise())
    # Do not call gc.collect(): the lock must already be released even if the
    # exception traceback still references the stack frame and cursor object.
    _assert_immediate_write_unblocked(access.path)


def test_journal_and_outbox_tracked_connections_release_locks_on_early_break(tmp_path):
    journal_path = tmp_path / "governance" / "journal.sqlite3"
    journal = GovernanceJournal.initialize(journal_path, instance_id=str(uuid4()), key=b"k" * 32)
    with journal._connection() as db:
        cur = db.execute("SELECT name FROM sqlite_master")
        next(cur)
    _assert_immediate_write_unblocked(journal.path)

    outbox_path = tmp_path / "client" / "outbox.sqlite3"
    outbox = LocalOutbox.initialize(outbox_path, instance_id=str(uuid4()), device_id=str(uuid4()))
    with outbox._connection() as db:
        cur = db.execute("SELECT name FROM sqlite_master")
        next(cur)
    _assert_immediate_write_unblocked(outbox.path)


def test_session_briefs_releases_access_lock_before_embedding_inference(tmp_path):
    access, ingest, scope, add_turn, _ = _setup_ingest(tmp_path)
    # Seed more than _BRIEF_EVENTS (12) events so _session_briefs breaks early out of candidates.
    for idx in range(16):
        add_turn(
            str(uuid4()),
            f"排查 SQLite 锁竞争问题 第 {idx} 轮",
            f"第 {idx} 轮完成并发读写核对并记录状态。",
        )

    writes_during_embed = []

    class WritingEmbedder:
        def encode(self, texts):
            # If _session_briefs still held a SHARED lock on remote-access.sqlite3
            # via an unclosed candidates cursor, this immediate write would fail
            # with sqlite3.OperationalError: database is locked.
            _assert_immediate_write_unblocked(access.path)
            created = access.create_project(NamedResource(display_name="Concurrent project"))
            writes_during_embed.append(created["project_id"])
            return [[1.0, 0.0] for _ in texts]

    history = SourceHistory(ingest, embedder=WritingEmbedder())
    briefs = asyncio.run(
        history.session_briefs(
            scope,
            limit=3,
            query="SQLite 锁竞争",
            exclude_conversation_id=None,
            privacy=CredentialFilter(),
        )
    )
    assert briefs
    assert len(writes_during_embed) == 1
    _assert_immediate_write_unblocked(access.path)


def test_session_briefs_confirm_error_via_joined_thread_does_not_leak_shared_lock(
    tmp_path, monkeypatch
):
    access, ingest, scope, add_turn, _ = _setup_ingest(tmp_path)
    for idx in range(16):
        add_turn(str(uuid4()), f"会话请求 {idx}", f"会话回复 {idx}")

    history = SourceHistory(ingest, embedder=None)

    def fail_confirm(_scope_id, _rows, *, resolution_revisions=None):
        del resolution_revisions
        raise AccessError("session_changed", 409)

    monkeypatch.setattr(history, "_confirm_session_rows", fail_confirm)

    with pytest.raises(AccessError) as exc_info:
        asyncio.run(
            history.session_briefs(
                scope,
                limit=3,
                query="会话请求",
                exclude_conversation_id=None,
                privacy=CredentialFilter(),
            )
        )
    assert exc_info.value.code == "session_changed"
    _assert_immediate_write_unblocked(access.path)


def test_latest_handoff_and_dashboard_timeout_release_shared_lock(tmp_path):
    access, ingest, scope, add_turn, add_handoff = _setup_ingest(tmp_path)
    for idx in range(5):
        add_handoff(f"Synthetic handoff checkpoint #{idx}")
    for idx in range(3):
        add_turn(str(uuid4()), f"用户消息 {idx}", f"助手回复 {idx}")

    history = SourceHistory(ingest, embedder=None)
    latest = asyncio.run(history.latest_handoff(scope, CredentialFilter()))
    assert latest is not None
    _assert_immediate_write_unblocked(access.path)

    console = SimpleNamespace(
        access=access,
        ingest=ingest,
        reads=SimpleNamespace(suppressed=lambda _scope: {}),
        _project=lambda _db, _scope: {"scope_id": scope, "display_name": "Scope"},
        _require_scope=lambda _scope: {"scope_id": scope, "display_name": "Scope"},
        _metadata=lambda value, _privacy: value,
    )
    with pytest.raises(AccessError) as exc_info:
        dashboard(console, scope, CredentialFilter(), deadline=0.0)
    assert exc_info.value.code == "console_dashboard_busy"
    _assert_immediate_write_unblocked(access.path)


def test_concurrent_session_briefs_and_event_writes_complete_without_deadlock(tmp_path):
    access, ingest, scope, add_turn, _ = _setup_ingest(tmp_path)
    for idx in range(16):
        add_turn(
            str(uuid4()),
            f"并发召回稳定性验证 第 {idx} 轮",
            f"第 {idx} 轮结果已写入归档。",
        )

    class SlowEmbedder:
        def encode(self, texts):
            time.sleep(0.05)
            return [[1.0, 0.0] for _ in texts]

    history = SourceHistory(ingest, embedder=SlowEmbedder())

    def write_worker(worker_idx):
        for step in range(3):
            add_turn(
                str(uuid4()),
                f"并发写入 worker-{worker_idx}-{step}",
                f"并发写入完成 worker-{worker_idx}-{step}",
            )

    async def exercise():
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=4) as pool:
            writers = [loop.run_in_executor(pool, write_worker, idx) for idx in range(4)]
            readers = [
                history.session_briefs(
                    scope,
                    limit=3,
                    query="并发召回稳定性",
                    exclude_conversation_id=None,
                    privacy=CredentialFilter(),
                )
                for _ in range(4)
            ]
            results = await asyncio.gather(*writers, *readers)
            brief_results = results[4:]
            assert all(brief_results)

    asyncio.run(exercise())
    _assert_immediate_write_unblocked(access.path)


def test_repeated_ingest_recall_and_cache_rotation(tmp_path):
    """FR-04/06/11. Increase CMH_STABILITY_ROUNDS for sustained local contention."""
    import os
    from contextlib import closing

    from cloud_memory_hub.read_cache import ReadCache

    rounds = int(os.environ.get("CMH_STABILITY_ROUNDS", "2"))
    assert rounds > 0
    access, ingest, scope, add_turn, _ = _setup_ingest(tmp_path)
    add_turn(str(uuid4()), "合成并发读取起点", "已建立初始记录")
    device, ledger = str(uuid4()), str(uuid4())
    cache_file = tmp_path / "client" / "read-cache.sqlite3"

    def open_cache():
        return ReadCache(cache_file, instance_id=access.instance_id, device_id=device)

    def advance(step):
        attempt = open_cache().begin()
        assert attempt is not None
        attempt.observe(
            {
                "device": {
                    "revision": 1,
                    "grants": [{"scope_id": scope, "permissions": ["history:read"]}],
                },
                "read_cache": {"ledger_id": ledger, "scopes": {scope: [step, f"{step:064x}"]}},
            }
        )
        assert attempt.epoch is not None
        return attempt

    history = SourceHistory(ingest)
    key = (scope, "session-briefs", {"limit": 3})
    latencies = []

    async def read():
        start = time.monotonic()
        rows = await history.session_briefs(
            scope,
            limit=3,
            query=None,
            exclude_conversation_id=None,
            privacy=CredentialFilter(),
        )
        assert rows
        latencies.append(time.monotonic() - start)

    async def exercise():
        current = advance(0)
        for step in range(1, rounds + 1):
            current.put(*key, {"step": step - 1})
            assert current.get(*key)["step"] == step - 1
            delayed = open_cache().begin()
            jobs = [
                asyncio.to_thread(
                    add_turn, str(uuid4()), f"并发写入 {step} {index}", "合成写入完成"
                )
                for index in range(4)
            ]
            current, *_ = await asyncio.gather(
                asyncio.to_thread(advance, step),
                asyncio.to_thread(delayed.put, *key, {"step": step - 1}),
                *jobs,
                *(read() for _ in range(4)),
            )
            delayed.put(*key, {"step": step - 1})
            assert open_cache().get(*key) is None
            _assert_immediate_write_unblocked(access.path)
            _assert_immediate_write_unblocked(cache_file)

    started = time.monotonic()
    asyncio.run(exercise())
    expected = 2 + rounds * 8
    queue_path = tmp_path / "data" / "one-memory.sqlite3"
    for path, table in (
        (access.path, "cmh_event_receipts"),
        (queue_path, "memory_write_jobs"),
        (cache_file, None),
    ):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            if table:
                assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == expected
    print(
        json.dumps(
            {
                "rounds": rounds,
                "events": expected,
                "reads": len(latencies),
                "elapsed_seconds": round(time.monotonic() - started, 2),
                "read_p95_ms": round(sorted(latencies)[(len(latencies) * 95 - 1) // 100] * 1000, 1),
                "read_max_ms": round(max(latencies) * 1000, 1),
            }
        )
    )
