"""Offline reads serve the last reply only for retryable transport failures."""

import asyncio
import json
import os
from uuid import uuid4

import pytest
from cloud_memory_hub.agent_access import AgentAccess, AgentAccessError
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.read_cache import ReadCache
from cloud_memory_hub.read_contract import ReadReply
from cloud_memory_hub.transport import RemoteConnection, TransportError


def _ids():
    return str(uuid4()), str(uuid4())


def _cache(tmp_path, instance_id, device_id):
    return ReadCache(tmp_path / "read-cache.sqlite3", instance_id=instance_id, device_id=device_id)


def _reply(instance_id, device_id, operation="memory-search"):
    return ReadReply(
        instance_id=instance_id,
        device_id=device_id,
        device_revision=1,
        scope_id="global",
        operation=operation,
        items=(),
        next_offset=None,
    )


def _access(tmp_path, cache, instance_id, device_id):
    connection = RemoteConnection(
        origin="http://127.0.0.1:9",
        instance_id=instance_id,
        device_id=device_id,
        credential="cmhdev_v1_" + device_id + "_" + "c" * 43,
    )
    outbox = LocalOutbox.initialize(
        tmp_path / "outbox.sqlite3", instance_id=instance_id, device_id=device_id
    )
    return AgentAccess(connection, outbox, scope_id="global", source_id=str(uuid4()), cache=cache)


def test_roundtrip_marks_the_reply_and_keeps_it_private(tmp_path):
    instance_id, device_id = _ids()
    cache = _cache(tmp_path, instance_id, device_id)
    cache.put("global", "memory-search", {"query": "x"}, {"items": [1], "next_offset": None})
    value = cache.get("global", "memory-search", {"query": "x"})
    assert value["items"] == [1]
    assert value["served_from_cache"] is True
    assert value["cached_at"].endswith("+00:00")
    assert os.stat(cache.path).st_mode & 0o777 == 0o600


def test_a_different_request_scope_or_operation_misses(tmp_path):
    instance_id, device_id = _ids()
    cache = _cache(tmp_path, instance_id, device_id)
    cache.put("global", "memory-search", {"query": "x"}, {"items": [1]})
    assert cache.get("global", "memory-search", {"query": "y"}) is None
    assert cache.get("other-scope", "memory-search", {"query": "x"}) is None
    assert cache.get("global", "history-list", {"query": "x"}) is None


def test_entries_expire(tmp_path, monkeypatch):
    instance_id, device_id = _ids()
    cache = _cache(tmp_path, instance_id, device_id)
    cache.put("global", "memory-search", {"query": "x"}, {"items": []})
    now = __import__("time").time()
    monkeypatch.setattr("cloud_memory_hub.read_cache.time.time", lambda: now + 31 * 24 * 3600)
    assert cache.get("global", "memory-search", {"query": "x"}) is None


def test_a_corrupt_cache_only_disables_offline_reads(tmp_path):
    path = tmp_path / "read-cache.sqlite3"
    path.write_bytes(b"not a database")
    cache = ReadCache(path, instance_id=str(uuid4()), device_id=str(uuid4()))
    assert cache.get("global", "memory-search", {"query": "x"}) is None
    cache.put("global", "memory-search", {"query": "x"}, {"items": []})


def test_success_is_cached_and_served_when_the_transport_fails(tmp_path, monkeypatch):
    instance_id, device_id = _ids()
    cache = _cache(tmp_path, instance_id, device_id)
    access = _access(tmp_path, cache, instance_id, device_id)
    reply = _reply(instance_id, device_id)

    async def online(*_args, **_kwargs):
        return reply

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", online)
    first = asyncio.run(access.search("synthetic"))
    assert "served_from_cache" not in first

    async def offline(*_args, **_kwargs):
        raise TransportError("transport_unavailable", retryable=True)

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", offline)
    second = asyncio.run(access.search("synthetic"))
    assert second["served_from_cache"] is True
    assert second["cached_at"]
    assert second["items"] == first["items"]


def test_a_non_retryable_failure_is_never_masked(tmp_path, monkeypatch):
    instance_id, device_id = _ids()
    cache = _cache(tmp_path, instance_id, device_id)
    access = _access(tmp_path, cache, instance_id, device_id)

    async def online(*_args, **_kwargs):
        return _reply(instance_id, device_id)

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", online)
    asyncio.run(access.search("synthetic"))

    async def revoked(*_args, **_kwargs):
        raise TransportError("scope_permission_required")

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", revoked)
    with pytest.raises(AgentAccessError) as error:
        asyncio.run(access.search("synthetic"))
    assert error.value.code == "scope_permission_required"


def test_a_different_query_is_not_served_from_another_requests_cache(tmp_path, monkeypatch):
    instance_id, device_id = _ids()
    cache = _cache(tmp_path, instance_id, device_id)
    access = _access(tmp_path, cache, instance_id, device_id)

    async def online(*_args, **_kwargs):
        return _reply(instance_id, device_id)

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", online)
    asyncio.run(access.search("first"))

    async def offline(*_args, **_kwargs):
        raise TransportError("transport_unavailable", retryable=True)

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", offline)
    with pytest.raises(AgentAccessError):
        asyncio.run(access.search("second"))


def test_without_a_cache_a_transport_failure_still_raises(tmp_path, monkeypatch):
    instance_id, device_id = _ids()
    access = _access(tmp_path, None, instance_id, device_id)

    async def offline(*_args, **_kwargs):
        raise TransportError("transport_unavailable", retryable=True)

    monkeypatch.setattr("cloud_memory_hub.agent_access.read_remote", offline)
    with pytest.raises(AgentAccessError):
        asyncio.run(access.search("synthetic"))


def _session(ledger, *, sequence=1, revision=1):
    return {
        "device": {
            "revision": revision,
            "grants": [
                {"scope_id": scope, "permissions": ["history:read"]}
                for scope in ("global", "project")
            ],
        },
        "read_cache": {
            "ledger_id": ledger,
            "scopes": {"global": [sequence, "a" * 64], "project": [0, "b" * 64]},
        },
    }


def test_scoped_watermarks_fence_delayed_pages_and_other_processes(tmp_path):
    ids = _ids()
    cache = _cache(tmp_path, *ids)
    ledger = str(uuid4())
    read = cache.begin()
    read.observe(_session(ledger))
    for scope in ("global", "project"):
        read.put(scope, "history-list", {}, {"items": [1]})
    pending = cache.begin()
    reconnected = _cache(tmp_path, *ids).begin()
    reconnected.observe(_session(ledger, sequence=2))
    pending.observe(_session(ledger))
    pending.put("global", "history-list", {}, {"items": [2]})
    read.put("global", "history-list", {}, {"items": [3]})
    assert read.get("global", "history-list", {}) is None
    assert cache.get("global", "history-list", {}) is None
    assert cache.get("project", "history-list", {})["items"] == [1]
    paged = cache.begin()
    paged.observe(_session(ledger, sequence=2))
    paged.observe(_session(ledger, sequence=3))
    paged.put("global", "handoff-load", {}, {"items": [4]})
    assert cache.get("global", "handoff-load", {}) is None
    cache.begin().observe(_session(ledger, sequence=3, revision=2))
    assert cache.get("project", "history-list", {}) is None


@pytest.mark.parametrize("grants_first", [True, False])
def test_crossed_grants_and_governance_cannot_restore_a_stale_reply(tmp_path, grants_first):
    ids = _ids()
    cache = _cache(tmp_path, *ids)
    ledger = str(uuid4())
    key = ("global", "history-list", {})
    other = ("project", "history-list", {})
    cache.begin().observe(_session(ledger))
    first, delayed = cache.begin(), _cache(tmp_path, *ids).begin()
    grants = _session(ledger, revision=2)
    governance = _session(ledger, sequence=2)
    early, late = (grants, governance) if grants_first else (governance, grants)
    first.observe(early)
    for request in (key, other):
        first.put(*request, {"items": [1]})
        assert cache.get(*request) is not None

    delayed.observe(late)
    first.put(*key, {"items": [2]})
    delayed.put(*key, {"items": [3]})
    reopened = _cache(tmp_path, *ids)
    assert reopened.get(*key) is None
    assert (reopened.get(*other) is not None) == grants_first

    # Neither half alone is sufficient to re-enable writes after a restart.
    for incomplete in (grants, governance):
        stale = reopened.begin()
        stale.observe(incomplete)
        stale.put(*key, {"items": [4]})
        assert reopened.get(*key) is None
    fresh = reopened.begin()
    fresh.observe(_session(ledger, sequence=2, revision=2))
    fresh.put(*key, {"items": [5]})
    assert reopened.get(*key)["items"] == [5]


def test_delayed_governance_cannot_reinstate_revoked_project(tmp_path):
    cache = _cache(tmp_path, *_ids())
    ledger = str(uuid4())
    cache.begin().observe(_session(ledger))
    delayed = cache.begin()
    restricted = _session(ledger, revision=2)
    restricted["device"]["grants"].pop()
    del restricted["read_cache"]["scopes"]["project"]
    cache.begin().observe(restricted)
    delayed.observe(_session(ledger, sequence=2))

    # The next valid preflight has only the surviving grant.
    restricted["read_cache"]["scopes"]["global"][0] = 2
    current = cache.begin()
    current.observe(restricted)
    key = ("global", "history-list", {})
    current.put(*key, {"items": [1]})
    delayed.put("project", "history-list", {}, {"items": [2]})
    assert cache.get(*key)["items"] == [1]
    assert cache.get("project", "history-list", {}) is None


@pytest.mark.parametrize("change", ["fork", "ledger", "grants"])
def test_incompatible_concurrent_preflights_disable_cached_reads(tmp_path, change):
    cache = _cache(tmp_path, *_ids())
    ledger = str(uuid4())
    first, delayed = cache.begin(), cache.begin()
    first.observe(_session(ledger))
    key = ("global", "history-list", {})
    first.put(*key, {"items": [1]})
    session = _session(ledger)
    if change == "fork":
        session["read_cache"]["scopes"]["global"][1] = "f" * 64
    elif change == "ledger":
        session["read_cache"]["ledger_id"] = str(uuid4())
    else:
        session["device"]["grants"].pop()
        del session["read_cache"]["scopes"]["project"]
    delayed.observe(session)
    delayed.put(*key, {"items": [2]})
    first.put(*key, {"items": [3]})
    assert cache.get(*key) is None


@pytest.mark.parametrize(
    "change", ["older", "fork", "ledger", "missing", "invalid", "denied", "revision"]
)
def test_cache_cannot_downgrade_or_repopulate_after_denial(tmp_path, change):
    ids = _ids()
    other = _cache(tmp_path, *_ids())
    cache = _cache(tmp_path, *ids)
    ledger = str(uuid4())
    key = ("global", "memory-search", {"query": "example"})
    other.put(*key, {"items": [1]})
    cache.begin().observe(_session(ledger, revision=2))
    cache.put(*key, {"items": [2]})
    late = cache.begin()
    session = _session(ledger, revision=2)
    if change == "older":
        session["read_cache"]["scopes"]["global"][0] = 0
    if change == "fork":
        session["read_cache"]["scopes"]["global"][1] = "b" * 64
    if change == "ledger":
        session["read_cache"]["ledger_id"] = str(uuid4())
    if change == "missing":
        del session["read_cache"]
    if change == "invalid":
        del session["read_cache"]["scopes"]["project"]
    if change == "revision":
        session["device"]["revision"] = 1
    update = cache.begin()
    if change == "denied":
        update.deny()
    else:
        update.observe(session)
    update.put(*key, {"items": [3]})
    late.observe(_session(ledger, revision=2))
    late.put(*key, {"items": [4]})
    assert _cache(tmp_path, *ids).get(*key) is None
    assert other.get(*key)["items"] == [1]


def test_v1_is_discarded_but_unknown_versions_are_not_modified(tmp_path):
    import sqlite3
    from contextlib import closing

    path = tmp_path / "read-cache.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE read_cache(reply_json TEXT)")
        db.execute("INSERT INTO read_cache VALUES ('obsolete')")
        db.execute("PRAGMA user_version=1")
    cache = _cache(tmp_path, *_ids())
    assert cache.begin(populated=True) is None
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='read_cache'").fetchall()
        db.execute("PRAGMA user_version=3")
    before = path.read_bytes()
    assert _cache(tmp_path, *_ids()).begin() is None
    assert path.read_bytes() == before


def test_idle_watch_only_probes_populated_cache_and_observes_revocation(tmp_path):
    from cloud_memory_hub.transport import DeliveryScan, send_pending
    from httpx import ByteStream, MockTransport, Response

    ids = _ids()
    cache = _cache(tmp_path, *ids)
    access = _access(tmp_path, cache, *ids)
    calls = []
    ledger = str(uuid4())

    def handle(request):
        calls.append(request.url.path)
        if len(calls) > 1:
            return Response(401)
        session = _session(ledger)
        session["device"].update(device_id=ids[1], status="active")
        body = json.dumps({**session, "instance_id": ids[0], "protocol_version": 1})
        return Response(
            200, headers={"content-type": "application/json"}, stream=ByteStream(body.encode())
        )

    scan = DeliveryScan()

    def sync():
        return asyncio.run(
            send_pending(
                access.connection, access.outbox, scan=scan, transport=MockTransport(handle)
            )
        )

    assert sync() == 0 and not calls
    cache.begin().observe(_session(ledger))
    cache.put("global", "history-list", {}, {"items": [1]})
    scan.next_cache_check = 0
    assert sync() == 0
    assert sync() == 0
    assert calls == ["/hub/v1/session"]
    scan.next_cache_check = 0
    with pytest.raises(TransportError, match="device_authentication_required"):
        sync()
    assert cache.begin(populated=True) is None
    assert len(calls) == 2


@pytest.mark.parametrize("link", ["symlink", "hardlink"])
def test_cache_never_migrates_another_file_via_link(tmp_path, link):
    source = tmp_path / "other"
    source.write_bytes(b"")
    target = tmp_path / "read-cache.sqlite3"
    if link == "symlink":
        target.symlink_to(source)
    else:
        target.hardlink_to(source)
    cache = _cache(tmp_path, *_ids())
    assert cache.begin() is None
    assert not source.read_bytes()


@pytest.mark.parametrize("lock_type", ["IMMEDIATE", "EXCLUSIVE"])
def test_locked_cache_stays_disabled_across_process_reopen_until_fresh_preflight(
    tmp_path, lock_type
):
    import sqlite3
    from contextlib import closing

    ids = _ids()
    cache = _cache(tmp_path, *ids)
    ledger = str(uuid4())
    key = ("global", "history-list", {"limit": 3})
    cache.begin().observe(_session(ledger))
    cache.put(*key, {"items": [1]})
    pending = cache.begin()
    with closing(sqlite3.connect(cache.path)) as lock:
        lock.execute(f"BEGIN {lock_type}")
        if lock_type == "EXCLUSIVE":
            assert cache.begin() is None
        else:
            pending.observe(_session(ledger, sequence=2))
            assert pending.get(*key) is None
    reloaded = _cache(tmp_path, *ids)
    assert reloaded.get(*key) is None
    fresh = reloaded.begin()
    fresh.observe(_session(ledger, sequence=2))
    assert fresh.get(*key) is None
    fresh.put(*key, {"items": [2]})
    assert _cache(tmp_path, *ids).get(*key)["items"] == [2]
