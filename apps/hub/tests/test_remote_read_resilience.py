import asyncio
from types import SimpleNamespace

import pytest
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.read_contract import ListRequest, SearchRequest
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
