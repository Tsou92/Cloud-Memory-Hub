import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.read_contract import ListRequest, SearchRequest, SessionBriefRequest
from cloud_memory_hub.remote_access import AccessError
from cloud_memory_hub.remote_read import RemoteRead
from one_memory.hy_memory_bridge import (
    HyMemoryBridgeError,
    HySdkMemoryPage,
    HySdkMemoryRecord,
)


class _Access:
    instance_id = "test-instance"


def _record(memory_id):
    return HySdkMemoryRecord(
        memory_id=memory_id,
        content=f"synthetic memory {memory_id}",
        layer="l2_fact",
        status="active",
        is_latest=True,
        user_id="cmh:test-instance:global",
        agent_id="agent-a",
        memory_at=1,
        gmt_created=1,
    )


class _Bridge:
    async def list_sdk_memories(self, *, user_id, statuses, limit, offset):
        return HySdkMemoryPage(
            memories=(_record("a"), _record("b")),
            total=2,
            limit=limit,
            offset=offset,
        )

    async def get_sdk_memory(self, memory_id):
        if memory_id == "b":
            raise RuntimeError("synthetic hydration failure")
        return _record(memory_id)

    async def enrich_memory(self, record):
        if record.memory_id == "a":
            raise RuntimeError("synthetic lineage failure")
        return record


def test_one_failed_hydration_or_lineage_does_not_hide_the_library():
    reader = RemoteRead(_Access(), _Bridge)
    page = asyncio.run(
        reader.query(
            "memory-list",
            ListRequest(scope_id="global", limit=10, offset=0),
            privacy=CredentialFilter(),
        )
    )
    assert {item.record_id for item in page.items} == {"a", "b"}
    assert all(item.kind == "memory" for item in page.items)


def test_search_skips_blank_record_shape_error_but_fails_closed_on_backend_error():
    class _SearchBridge:
        def __init__(self, hits, failure_kind="hy_memory_record_shape_unknown"):
            self.hits = hits
            self.failure_kind = failure_kind

        async def search_memories(self, query, *, user_id, agent_id, limit):
            return tuple(SimpleNamespace(memory_id=hit, member_ids=()) for hit in self.hits)

        async def get_sdk_memory(self, memory_id):
            if memory_id == "blank":
                raise HyMemoryBridgeError(self.failure_kind)
            return _record(memory_id)

    reader = RemoteRead(_Access(), lambda: _SearchBridge(("blank", "valid")))
    page = asyncio.run(
        reader.query(
            "memory-search",
            SearchRequest(scope_id="global", query="你好", limit=6),
            privacy=CredentialFilter(),
        )
    )
    assert [item.record_id for item in page.items] == ["valid"]

    empty_reader = RemoteRead(_Access(), lambda: _SearchBridge(("blank",)))
    empty_page = asyncio.run(
        empty_reader.query(
            "memory-search",
            SearchRequest(scope_id="global", query="你好", limit=1),
            privacy=CredentialFilter(),
        )
    )
    assert empty_page.items == ()

    failing_reader = RemoteRead(
        _Access(), lambda: _SearchBridge(("blank", "valid"), failure_kind="hy_memory_get_failed")
    )
    with pytest.raises(AccessError) as exc_info:
        asyncio.run(
            failing_reader.query(
                "memory-search",
                SearchRequest(scope_id="global", query="你好", limit=6),
                privacy=CredentialFilter(),
            )
        )
    assert exc_info.value.code == "read_unavailable"
    assert exc_info.value.status == 503


def test_list_uses_batch_enrich_memories_when_available():
    batch_calls = []
    single_calls = []

    class _BatchBridge(_Bridge):
        async def enrich_memory(self, record):
            single_calls.append(record.memory_id)
            return record

        async def enrich_memories(self, records, *, tolerate_errors=False):
            batch_calls.append(([r.memory_id for r in records], tolerate_errors))
            return [
                r.model_copy(update={"source_raw_ids": ("cmhe:" + r.memory_id,)}) for r in records
            ]

    reader = RemoteRead(_Access(), _BatchBridge)
    page = asyncio.run(
        reader.query(
            "memory-list",
            ListRequest(scope_id="global", limit=10, offset=0),
            privacy=CredentialFilter(),
        )
    )
    assert batch_calls == [(["a", "b"], True)]
    assert single_calls == []
    assert {item.record_id: item.source_raw_ids for item in page.items} == {
        "a": ("cmhe:a",),
        "b": ("cmhe:b",),
    }


def test_default_remote_read_serves_three_concurrent_recall_reads_without_read_busy():
    async def scenario():
        entered, release = asyncio.Event(), asyncio.Event()
        active = 0
        project_scope = str(uuid4())

        class _Originals:
            async def session_briefs(
                self, scope_id, *, limit, query, exclude_conversation_id, privacy
            ):
                nonlocal active
                active += 1
                if active == 3:
                    entered.set()
                await asyncio.wait_for(release.wait(), timeout=2)
                return [{"session_ref": "cmhs:1", "summary": "synthetic brief"}]

        class _ConcurrentBridge:
            async def search_memories(self, query, *, user_id, agent_id, limit):
                nonlocal active
                active += 1
                if active == 3:
                    entered.set()
                await asyncio.wait_for(release.wait(), timeout=2)
                scope = user_id.split(":")[-1]
                return (SimpleNamespace(memory_id=f"mem-{scope}", member_ids=()),)

            async def get_sdk_memory(self, memory_id):
                scope = memory_id.removeprefix("mem-")
                return HySdkMemoryRecord(
                    memory_id=memory_id,
                    content=f"synthetic {scope}",
                    layer="l2_fact",
                    status="active",
                    is_latest=True,
                    user_id=f"cmh:test-instance:{scope}",
                    agent_id="agent-a",
                    memory_at=1,
                    gmt_created=1,
                )

        reader = RemoteRead(_Access(), _ConcurrentBridge, originals=_Originals())
        assert reader._slot_limit >= 6
        tasks = [
            asyncio.create_task(
                reader.query(
                    "session-briefs",
                    SessionBriefRequest(scope_id=project_scope, query="继续", limit=3),
                    privacy=CredentialFilter(),
                )
            ),
            asyncio.create_task(
                reader.query(
                    "memory-search",
                    SearchRequest(scope_id=project_scope, query="继续", limit=5),
                    privacy=CredentialFilter(),
                )
            ),
            asyncio.create_task(
                reader.query(
                    "memory-search",
                    SearchRequest(scope_id="global", query="继续", limit=5),
                    privacy=CredentialFilter(),
                )
            ),
        ]
        await asyncio.wait_for(entered.wait(), timeout=2)
        release.set()
        pages = await asyncio.gather(*tasks)
        assert [page.items[0].record_id for page in pages] == [
            "cmhs:1",
            f"mem-{project_scope}",
            "mem-global",
        ]

        # Saturation beyond configured slots still raises read_busy.
        saturated = RemoteRead(
            _Access(),
            _ConcurrentBridge,
            originals=_Originals(),
            slots=2,
            slot_wait_timeout=0.05,
        )
        active = 0
        entered_two, release_two = asyncio.Event(), asyncio.Event()

        class _SlowOriginals:
            async def session_briefs(self, *args, **kwargs):
                nonlocal active
                active += 1
                if active == 2:
                    entered_two.set()
                await asyncio.wait_for(release_two.wait(), timeout=2)
                return []

        saturated.originals = _SlowOriginals()
        blocked = [
            asyncio.create_task(
                saturated.query(
                    "session-briefs",
                    SessionBriefRequest(scope_id=project_scope, query="继续", limit=3),
                    privacy=CredentialFilter(),
                )
            )
            for _ in range(2)
        ]
        await asyncio.wait_for(entered_two.wait(), timeout=2)
        with pytest.raises(AccessError) as exc_info:
            await saturated.query(
                "session-briefs",
                SessionBriefRequest(scope_id=project_scope, query="继续", limit=3),
                privacy=CredentialFilter(),
            )
        assert exc_info.value.code == "read_busy" and exc_info.value.status == 503
        release_two.set()
        await asyncio.gather(*blocked)

    asyncio.run(scenario())
