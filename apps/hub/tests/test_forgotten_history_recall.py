"""FR-03/05/10/11: forgotten originals stay explicit-only, never automatic context."""

import asyncio
import json
import socket
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cloud_memory_hub.agent_hook import _recall
from cloud_memory_hub.transport import RemoteConnection
from httpx import ASGITransport
from one_memory.api import _sdk_library_bridge
from one_memory.hy_memory_bridge import HySdkRawRecord
from test_agent_access import access_for
from test_chat_graph import produce
from test_governance_execution import EXECUTE, preview, read
from test_original_archive import config_for
from test_output_lineage import accepted, fixture
from test_remote_ingest import provision
from test_remote_read import grant_reads


async def history_page(web, headers, scope, *, limit=10, offset=0):
    reply = await web.post(
        "/hub/v1/history/list",
        headers=headers,
        json={"scope_id": scope, "limit": limit, "offset": offset},
    )
    assert reply.status_code == 200, reply.text
    return reply.json()


def context_ids(context):
    records = (json.loads(line) for line in context.text.splitlines() if line.startswith("{"))
    return {
        row["session_ref"] if row["kind"] == "session_summary" else row["memory_id"]
        for row in records
    }


def test_real_forget_excludes_automatic_history_but_keeps_explicit_get(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("external_network_not_allowed")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            jobs, _, _, headers, event, _ = await produce(app, web, config, monkeypatch)
            admin = {"Authorization": "Bearer " + config.admin_token}
            scope = event["scope_id"]
            original = "cmhe:" + jobs[-1]
            raw, retained_raw = str(uuid4()), str(uuid4())
            bridge = _sdk_library_bridge(app.core)
            for identity in (raw, retained_raw):
                await bridge.import_sdk_raw_exact(
                    content="Synthetic explicitly imported original " + identity,
                    raw_id=identity,
                    user_id=f"cmh:{event['instance_id']}:{scope}",
                    agent_id="synthetic",
                    session_id="synthetic",
                    source="synthetic",
                    memory_at=None,
                    metadata={},
                    request_id=str(uuid4()),
                )
            targets = {original, raw}
            unchanged = {"cmhe:" + jobs[0], "cmhe:" + jobs[1], retained_raw}
            originals = {
                identity: (await read(web, headers, scope, "history", identity)).json()
                for identity in targets
            }
            before = await history_page(web, headers, scope)
            before_ids = {item["record_id"] for item in before["items"]}
            assert targets | unchanged <= before_ids
            connection = RemoteConnection(
                origin=config.public_origin,
                instance_id=event["instance_id"],
                device_id=event["device_id"],
                credential=headers["Authorization"].removeprefix("Bearer "),
            )
            service = access_for(
                tmp_path / "agent", connection, event, transport=ASGITransport(app)
            )
            next_conversation = str(uuid4())
            recall_query = "Synthetic fact 决定复用上游队列"
            assert original in context_ids(await _recall(service, recall_query, next_conversation))

            # Another authorized project's original must be unaffected by this forget.
            _, other_headers, _, other_event = await provision(web, config)
            other_original = "cmhe:" + await accepted(web, other_headers, other_event)
            await grant_reads(web, admin, other_event)
            other_before = await history_page(web, other_headers, other_event["scope_id"])
            assert [item["record_id"] for item in other_before["items"]] == [other_original]

            view = await preview(web, admin, scope, [original, raw])
            selected = {item["record_id"] for item in view["items"]}
            assert targets <= selected and not unchanged & selected
            result = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": scope,
                    "action": "forget",
                    "record_ids": [original, raw],
                    "expected_view": view["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert result.status_code == 200, result.text
            assert result.json()["state"] == "completed"

            after = await history_page(web, headers, scope)
            after_ids = {item["record_id"] for item in after["items"]}
            assert after_ids == before_ids - targets
            for identity in targets:
                explicit = await read(web, headers, scope, "history", identity)
                assert explicit.status_code == 200
                assert explicit.json() == originals[identity]
            recalled = context_ids(await _recall(service, recall_query, next_conversation))
            assert not recalled & selected
            assert recalled & unchanged
            assert await history_page(web, other_headers, other_event["scope_id"]) == other_before
            assert (
                await read(web, other_headers, other_event["scope_id"], "history", original)
            ).status_code == 404

            # Pagination still counts underlying slots, including filtered empty pages.
            offset, paged, empty_page = 0, set(), False
            while offset is not None:
                page = await history_page(web, headers, scope, limit=1, offset=offset)
                paged.update(item["record_id"] for item in page["items"])
                assert page["next_offset"] in (None, offset + 1)
                empty_page |= not page["items"] and page["next_offset"] is not None
                offset = page["next_offset"]
            assert paged == after_ids and empty_page

    asyncio.run(scenario())


@pytest.mark.parametrize("suppression", ["raw", "purged"])
def test_history_list_never_exposes_suppressed_raw_and_get_preserves_purge(tmp_path, suppression):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            admin, headers, _, event = await provision(web, config)
            await grant_reads(web, admin, event)
            scope = event["scope_id"]
            record = HySdkRawRecord(
                raw_id=str(uuid4()),
                content="Synthetic retained raw authority row.",
                user_id=f"cmh:{event['instance_id']}:{scope}",
                agent_id="synthetic",
                session_id="synthetic",
                source="synthetic",
            )

            async def listing(**kwargs):
                return [record], 1

            async def get(identity):
                return record if identity == record.raw_id else None

            reads = app.core.state.cmh_reads
            reads.bridge = lambda: SimpleNamespace(list_sdk_raw=listing, get_sdk_raw=get)
            reads.suppressed = lambda selected_scope: {record.raw_id: suppression}
            assert not (await history_page(web, headers, scope))["items"]
            explicit = await read(web, headers, scope, "history", record.raw_id)
            assert explicit.status_code == (404 if suppression == "purged" else 200)
            if suppression == "purged":
                assert explicit.json() == {"detail": "record_not_found"}
            else:
                assert explicit.json()["items"][0]["content"] == record.content

    asyncio.run(scenario())


@pytest.mark.parametrize("action", ["forget", "purge"])
def test_empty_delivery_sync_invalidates_device_cache_after_governance(
    tmp_path, monkeypatch, action
):
    from cloud_memory_hub.agent_access import AgentAccessError
    from cloud_memory_hub.read_cache import CACHE_HEADER, ReadCache
    from cloud_memory_hub.transport import DeliveryScan, send_pending
    from httpx import ConnectError, MockTransport
    from test_governance_execution import PREVIEW

    config = config_for(tmp_path)

    def offline(request):
        raise ConnectError("offline", request=request)

    async def scenario():
        async with fixture(config) as (app, web):
            jobs, _, _, headers, event, _ = await produce(app, web, config, monkeypatch)
            admin = {"Authorization": "Bearer " + config.admin_token}
            connection = RemoteConnection(
                origin=config.public_origin,
                instance_id=event["instance_id"],
                device_id=event["device_id"],
                credential=headers["Authorization"].removeprefix("Bearer "),
            )
            scope = event["scope_id"]
            state = tmp_path / "synthetic-client"
            transport = ASGITransport(app)
            service = access_for(state, connection, event, transport=transport)
            service.cache = ReadCache(
                state / "read-cache.sqlite3",
                instance_id=connection.instance_id,
                device_id=connection.device_id,
            )
            original = "cmhe:" + jobs[-1]
            live = await service.recent()
            assert original in {row["record_id"] for row in live["items"]}
            assert "read_cache" not in (await web.get("/hub/v1/session", headers=headers)).json()
            service.transport = MockTransport(offline)
            selection = {"scope_id": scope, "action": action, "record_ids": [original]}
            preview_result = await web.post(PREVIEW, headers=admin, json=selection)
            result = await web.post(
                EXECUTE,
                headers=admin,
                json={**selection, "expected_view": preview_result.json()["view_digest"]},
            )
            assert result.status_code == 200, result.text
            assert (await service.recent())["served_from_cache"]
            assert not service.outbox.pending()
            session = (
                await web.get("/hub/v1/session", headers={**headers, CACHE_HEADER: "1"})
            ).json()
            assert set(session["read_cache"]["scopes"]) == {scope, "global"}
            assert session["read_cache"]["scopes"][scope][0] > 0
            assert original not in json.dumps(session["read_cache"])
            assert (
                await send_pending(
                    connection, service.outbox, transport=transport, scan=DeliveryScan()
                )
                == 0
            )
            with pytest.raises(AgentAccessError, match="transport_unavailable"):
                await service.recent()
            service.transport = transport
            assert original not in {row["record_id"] for row in (await service.recent())["items"]}

    asyncio.run(scenario())
