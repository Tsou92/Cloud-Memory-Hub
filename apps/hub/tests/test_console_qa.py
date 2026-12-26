"""FR-03/07/10/12: scoped administrator QA with real stores and synthetic Messages."""

import asyncio
import json
import socket
from uuid import uuid4

import httpx
import pytest
from cloud_memory_hub.secret_store import EncryptedSecretStore
from one_memory.api import _model_profile_store, _sdk_library_bridge, _secret_store
from one_memory.model_profiles import (
    ModelCapabilities,
    ModelProfileInput,
    ModelProfilePatch,
    ProviderKind,
)
from pydantic import SecretStr
from test_chat_graph import produce
from test_governance_execution import EXECUTE, preview
from test_original_archive import config_for
from test_output_lineage import fixture
from test_remote_ingest import provision

ASK = "/hub/v1/console/ask"
STREAM = "/hub/v1/console/ask-stream"
QUESTION = "What Synthetic fact should I remember?"


@pytest.fixture(autouse=True)
def forbid_external_network(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("console_qa_test_must_not_open_a_socket")

    monkeypatch.setattr(socket.socket, "connect", denied)


def activate_model(app, *, provider_kind=ProviderKind.ANTHROPIC, structured_output=False):
    profiles, secrets = _model_profile_store(app.core), _secret_store(app.core)
    assert isinstance(secrets, EncryptedSecretStore)
    credential = "synthetic-" + uuid4().hex
    profile = profiles.create(
        ModelProfileInput(
            name="Synthetic console QA",
            provider_kind=provider_kind,
            base_url="https://synthetic.invalid/v1"
            if provider_kind is ProviderKind.OPENAI_COMPATIBLE
            else "https://synthetic.invalid",
            model="synthetic-messages-model",
            api_key=SecretStr(credential),
            disable_thinking=True,
        ),
        secrets,
    )
    profiles.record_capabilities(
        profile.profile_id,
        expected_revision=profile.revision,
        capabilities=ModelCapabilities(
            endpoint_reachable=True,
            model_available=True,
            structured_output=structured_output,
            embedding_available=True,
        ),
        secrets=secrets,
    )
    active = profiles.activate(profile.profile_id, secrets)
    assert (
        profiles.resolve_snapshot_secret(active.profile_id, active.revision, secrets) == credential
    )
    assert credential.encode() not in secrets.path.read_bytes()
    return active, credential


def model_input(request):
    assert request.method == "POST" and request.url.path == "/v1/messages"
    payload = json.loads(request.content)
    assert payload["thinking"] == {"type": "disabled"}
    assert "JSON" in payload["system"][0]["text"]
    return json.loads(payload["messages"][0]["content"][0]["text"])


def model_reply(citation, *, text=None):
    return httpx.Response(
        200,
        json={
            "type": "message",
            "role": "assistant",
            "content": [
                {
                    "type": "text",
                    "text": text
                    if text is not None
                    else json.dumps(
                        {"answer": "合成回答：根据本项目记忆。", "citations": [citation]}
                    ),
                }
            ],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 10, "output_tokens": 10},
        },
    )


def sse_events(reply):
    assert reply.status_code == 200, reply.text
    assert reply.headers["content-type"].startswith("text/event-stream")
    assert reply.headers["cache-control"] == "no-store"
    return [json.loads(line[5:]) for line in reply.text.splitlines() if line.startswith("data:")]


async def ask(web, headers, scope, *, path=ASK, question=QUESTION):
    return await web.post(path, headers=headers, json={"scope_id": scope, "question": question})


def test_anthropic_answers_only_cite_the_selected_real_project(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            groups = [await produce(app, web, config, monkeypatch) for _ in range(2)]
            _, credential = activate_model(app)
            admin = {"Authorization": "Bearer " + config.admin_token}
            expected, requests, chosen = set(), [], []

            def handler(request):
                value = model_input(request)
                assert request.headers["x-api-key"] == credential
                identities = {memory["memory_id"] for memory in value["memories"]}
                assert identities and identities <= expected
                chosen.append(value["memories"][0]["memory_id"])
                requests.append(value)
                return model_reply(chosen[-1])

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            for group in groups:
                expected = {result["memory_ids"][0] for result in group[2]}
                for path in (ASK, STREAM):
                    reply = await ask(web, admin, group[4]["scope_id"], path=path)
                    assert reply.status_code == 200, reply.text
                    if path == STREAM:
                        events = sse_events(reply)
                        assert [event["type"] for event in events] == ["recall", "delta", "final"]
                        value = events[-1]
                        assert events[0]["memories"] == value["memories"]
                        assert events[1]["text"] == value["answer"]
                    else:
                        value = reply.json()
                        assert reply.headers["cache-control"] == "no-store"
                    assert value["mode"] == "generated"
                    assert "本项目记忆" in value["answer"]
                    assert [memory["memory_id"] for memory in value["memories"]] == [chosen[-1]]
                    assert credential not in reply.text and config.admin_token not in reply.text
            assert len(requests) == 4

    asyncio.run(scenario())


def test_unconfigured_extract_empty_global_and_real_forget_are_distinct(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            jobs, _, results, _, event, _ = await produce(app, web, config, monkeypatch)
            admin, _, _, empty = await provision(web, config)
            assert _model_profile_store(app.core).active_identity() is None

            def no_model(request):
                pytest.fail("empty or unconfigured QA must not send a model request")

            app.core.state.cmh_questions.transport = httpx.MockTransport(no_model)
            scope = event["scope_id"]
            before = await ask(web, admin, scope)
            assert before.status_code == 200 and before.json()["mode"] == "extractive", before.text
            expected = {result["memory_ids"][0] for result in results}
            assert {memory["memory_id"] for memory in before.json()["memories"]} <= expected
            assert before.json()["memories"]
            for empty_scope in (empty["scope_id"], "global"):
                reply = await ask(web, admin, empty_scope)
                assert reply.status_code == 200 and reply.json()["mode"] == "empty"
                assert reply.json()["memories"] == []
            unknown = await ask(web, admin, str(uuid4()))
            assert unknown.status_code == 404
            assert unknown.json() == {"detail": "console_scope_not_found"}

            original = "cmhe:" + jobs[0]
            view = await preview(web, admin, scope, [original])
            forgotten = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": scope,
                    "action": "forget",
                    "record_ids": [original],
                    "expected_view": view["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert forgotten.status_code == 200 and forgotten.json()["state"] == "completed"
            after = await ask(web, admin, scope)
            assert after.status_code == 200 and after.json()["mode"] == "empty"
            assert after.json()["memories"] == []
            assert all(memory["content"] not in after.text for memory in before.json()["memories"])

    asyncio.run(scenario())


def test_ask_requires_administrator_and_cookie_origin_for_both_routes(tmp_path):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            admin, device, _, event = await provision(web, config)
            scope = event["scope_id"]
            for path in (ASK, STREAM):
                for headers in ({}, device):
                    denied = await ask(web, headers, scope, path=path)
                    assert denied.status_code == 403
                    assert denied.json() == {"detail": "administrator_required"}
            code, _ = app.sessions.issue_exchange()
            web.cookies.set("cmh_session", app.sessions.consume_exchange(code))
            for path in (ASK, STREAM):
                missing = await ask(web, {}, scope, path=path)
                assert missing.status_code == 403 and missing.json() == {
                    "detail": "origin_required"
                }
                foreign = await ask(web, {"Origin": "https://foreign.invalid"}, scope, path=path)
                assert foreign.status_code == 403
                assert foreign.json() == {"detail": "origin_not_allowed"}
                allowed = await ask(web, {"Origin": config.public_origin}, scope, path=path)
                assert allowed.status_code == 200
                value = sse_events(allowed)[-1] if path == STREAM else allowed.json()
                assert value["mode"] == "empty"
            assert (await ask(web, admin, scope)).status_code == 200

    asyncio.run(scenario())


def test_question_credentials_are_rejected_before_model_egress(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, _, _, event, _ = await produce(app, web, config, monkeypatch)
            _, credential = activate_model(app)
            calls = []

            def handler(request):
                value = model_input(request)
                calls.append(value)
                return model_reply(value["memories"][0]["memory_id"])

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            code, _ = app.sessions.issue_exchange()
            cookie = app.sessions.consume_exchange(code)
            web.cookies.set("cmh_session", cookie)
            headers = {"Origin": config.public_origin}
            assert (await ask(web, headers, event["scope_id"])).json()["mode"] == "generated"
            for question in (config.admin_token, cookie, "api_key=" + credential):
                reply = await ask(web, headers, event["scope_id"], question=question)
                assert reply.status_code == 422
                assert reply.json() == {"detail": "query_requires_refiltering"}
                assert question not in reply.text
            assert len(calls) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "failure,expected",
    [
        ("json", "memory_answer_invalid_model_output"),
        ("citation", "memory_answer_invalid_citation"),
        ("network", "memory_answer_model_unavailable"),
    ],
)
def test_model_failures_have_fixed_errors_and_no_streamed_answer(
    tmp_path, monkeypatch, failure, expected
):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, _, _, event, _ = await produce(app, web, config, monkeypatch)
            _, credential = activate_model(app)
            admin = {"Authorization": "Bearer " + config.admin_token}

            def handler(request):
                model_input(request)
                if failure == "network":
                    raise httpx.RemoteProtocolError("Synthetic private failure " + credential)
                if failure == "json":
                    return model_reply("unused", text="Synthetic invalid body " + credential)
                return model_reply("outside-project-" + uuid4().hex)

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            sync = await ask(web, admin, event["scope_id"])
            assert sync.status_code == 503 and sync.json() == {"detail": expected}
            streamed = await ask(web, admin, event["scope_id"], path=STREAM)
            assert sse_events(streamed) == [{"type": "error", "code": expected}]
            assert credential not in sync.text + streamed.text

    asyncio.run(scenario())


@pytest.mark.parametrize("change,path", [("profile", ASK), ("record", STREAM)])
def test_model_completion_rechecks_real_profile_or_memory(tmp_path, monkeypatch, change, path):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, _, _, event, _ = await produce(app, web, config, monkeypatch)
            profile, _ = activate_model(app)
            admin = {"Authorization": "Bearer " + config.admin_token}
            changed = []

            async def handler(request):
                identity = model_input(request)["memories"][0]["memory_id"]
                if change == "profile":
                    updated = _model_profile_store(app.core).update(
                        profile.profile_id,
                        ModelProfilePatch(
                            expected_revision=profile.revision,
                            name="Synthetic changed configuration",
                        ),
                        _secret_store(app.core),
                    )
                    assert updated.revision != profile.revision
                else:
                    bridge = _sdk_library_bridge(app.core)
                    await bridge.update(identity, "Synthetic fact changed during answer.")
                    assert (await bridge.get_sdk_memory(identity)).content.endswith(
                        "during answer."
                    )
                changed.append(identity)
                return model_reply(identity)

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            reply = await asyncio.wait_for(
                ask(web, admin, event["scope_id"], path=path), timeout=30
            )
            expected = "memory_answer_generation_not_authorized"
            if path == STREAM:
                assert sse_events(reply) == [{"type": "error", "code": expected}]
            else:
                assert reply.status_code == 503 and reply.json() == {"detail": expected}
            assert len(changed) == 1

    asyncio.run(scenario())


def test_stream_emits_nothing_until_the_model_answer_has_been_validated(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, _, _, event, _ = await produce(app, web, config, monkeypatch)
            activate_model(app)
            started, release = asyncio.Event(), asyncio.Event()
            bodies = []

            async def handler(request):
                identity = model_input(request)["memories"][0]["memory_id"]
                started.set()
                await release.wait()
                return model_reply(identity)

            async def observed(scope, receive, send):
                async def capture(message):
                    if message["type"] == "http.response.body" and message.get("body"):
                        bodies.append(message["body"])
                    await send(message)

                await app(scope, receive, capture)

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(observed), base_url=config.public_origin
            ) as client:
                task = asyncio.create_task(
                    ask(
                        client,
                        {"Authorization": "Bearer " + config.admin_token},
                        event["scope_id"],
                        path=STREAM,
                    )
                )
                try:
                    await asyncio.wait_for(started.wait(), timeout=15)
                    assert not bodies and not task.done()
                finally:
                    release.set()
                    reply = await asyncio.wait_for(task, timeout=15)
                events = sse_events(reply)
                assert [item["type"] for item in events] == ["recall", "delta", "final"]
                assert events[1]["text"] == events[2]["answer"]
                assert events[0]["memories"] == events[2]["memories"]

    asyncio.run(scenario())


def test_stream_has_no_later_answer_chunks_after_a_completed_forget(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            jobs, _, _, _, event, _ = await produce(app, web, config, monkeypatch)
            activate_model(app)
            admin = {"Authorization": "Bearer " + config.admin_token}
            scope_id, original = event["scope_id"], "cmhe:" + jobs[0]
            view = await preview(web, admin, scope_id, [original])
            sent, later, forgotten = [], [], []

            def handler(request):
                return model_reply(model_input(request)["memories"][0]["memory_id"])

            async def observed(scope, receive, send):
                async def capture(message):
                    body = message.get("body")
                    if message["type"] != "http.response.body" or not body:
                        return await send(message)
                    sent.append(body)
                    if forgotten:
                        later.append(body)
                    await send(message)
                    if len(sent) == 1:
                        reply = await web.post(
                            EXECUTE,
                            headers=admin,
                            json={
                                "scope_id": scope_id,
                                "action": "forget",
                                "record_ids": [original],
                                "expected_view": view["view_digest"],
                                "operation_id": str(uuid4()),
                            },
                        )
                        assert reply.status_code == 200, reply.text
                        assert reply.json()["state"] == "completed"
                        forgotten.append(reply.json()["state"])

                await app(scope, receive, capture)

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(observed), base_url=config.public_origin
            ) as client:
                reply = await asyncio.wait_for(
                    ask(client, admin, scope_id, path=STREAM), timeout=30
                )
            assert forgotten == ["completed"]
            assert [item["type"] for item in sse_events(reply)] == ["recall", "delta", "final"]
            assert not later, "a completed forget must not be followed by old answer chunks"
            after = await ask(web, admin, scope_id)
            assert after.status_code == 200 and after.json()["mode"] == "empty"

    asyncio.run(scenario())


def test_openai_compatible_without_json_schema_answers_and_handles_empty_greeting(
    tmp_path, monkeypatch
):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, results, _, event, _ = await produce(app, web, config, monkeypatch)
            _, credential = activate_model(
                app,
                provider_kind=ProviderKind.OPENAI_COMPATIBLE,
                structured_output=False,
            )
            admin = {"Authorization": "Bearer " + config.admin_token}
            expected_id = results[0]["memory_ids"][0]

            def handler(request):
                assert request.url.path == "/v1/chat/completions"
                assert request.headers["authorization"] == f"Bearer {credential}"
                payload = json.loads(request.content)
                assert "response_format" not in payload
                system_prompt = payload["messages"][0]["content"]
                assert "JSON" in system_prompt and "citations" in system_prompt
                user_body = json.loads(payload["messages"][1]["content"])
                if user_body["question"] == "你好":
                    text = '```json\n{"answer":"现有记忆不足以回答这个问题。","citations":[]}\n```'
                else:
                    text = (
                        "```json\n"
                        + json.dumps(
                            {
                                "answer": "合成回答：来自 OpenAI 兼容模型。",
                                "citations": [expected_id],
                            },
                            ensure_ascii=False,
                        )
                        + "\n```"
                    )
                return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

            app.core.state.cmh_questions.transport = httpx.MockTransport(handler)
            answered = await ask(web, admin, event["scope_id"], path=STREAM)
            events = sse_events(answered)
            assert [item["type"] for item in events] == ["recall", "delta", "final"]
            assert events[-1]["mode"] == "generated"
            assert "OpenAI 兼容模型" in events[-1]["answer"]
            assert [m["memory_id"] for m in events[-1]["memories"]] == [expected_id]

            greeting = await ask(web, admin, event["scope_id"], path=STREAM, question="你好")
            greeting_events = sse_events(greeting)
            assert greeting_events[-1]["type"] == "final"
            assert greeting_events[-1]["mode"] == "empty"
            assert greeting_events[-1]["memories"] == []

    asyncio.run(scenario())


def test_console_qa_skips_legacy_blank_memory_hit_instead_of_read_unavailable(
    tmp_path, monkeypatch
):
    from types import SimpleNamespace

    from one_memory.hy_memory_bridge import HyMemoryBridgeError

    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, results, _, event, _ = await produce(app, web, config, monkeypatch)
            admin = {"Authorization": "Bearer " + config.admin_token}
            valid_id = results[0]["memory_ids"][0]
            blank_id = str(uuid4())
            real_bridge = app.core.state.cmh_reads.bridge

            class _BridgeWithBlankHit:
                def __init__(self, inner, hits):
                    self._inner = inner
                    self._hits = hits

                async def search_memories(self, query, *, user_id, agent_id, limit):
                    return tuple(
                        SimpleNamespace(memory_id=mid, member_ids=()) for mid in self._hits
                    )

                async def get_sdk_memory(self, memory_id):
                    if memory_id == blank_id:
                        raise HyMemoryBridgeError("hy_memory_record_shape_unknown")
                    return await self._inner.get_sdk_memory(memory_id)

                async def enrich_memory(self, record):
                    return await self._inner.enrich_memory(record)

            # Blank hit ahead of a valid hit: extractive QA succeeds with the valid hit.
            app.core.state.cmh_reads.bridge = lambda: _BridgeWithBlankHit(
                real_bridge(), (blank_id, valid_id)
            )
            mixed = await ask(web, admin, event["scope_id"], path=STREAM, question="你好")
            mixed_events = sse_events(mixed)
            assert [item["type"] for item in mixed_events] == ["recall", "delta", "final"]
            assert mixed_events[-1]["mode"] == "extractive"
            assert [m["memory_id"] for m in mixed_events[-1]["memories"]] == [valid_id]

            # Blank-only hit: returns empty mode cleanly instead of 503 read_unavailable.
            app.core.state.cmh_reads.bridge = lambda: _BridgeWithBlankHit(
                real_bridge(), (blank_id,)
            )
            blank_only = await ask(web, admin, event["scope_id"], path=STREAM, question="你好")
            blank_events = sse_events(blank_only)
            assert [item["type"] for item in blank_events] == ["recall", "delta", "final"]
            assert blank_events[-1]["mode"] == "empty"
            assert blank_events[-1]["memories"] == []

    asyncio.run(scenario())


def _audit_rows_for_ask(app):
    report = app.core.state.model_request_audit_store.report(limit=50)
    return [row for row in report["requests"] if row["prompt_stage"] == "ask_memory"]


def test_ask_memory_audits_completion_missing_usage_retry_and_cancel_without_body(
    tmp_path, monkeypatch
):
    from cloud_memory_hub.cost_report import build_cost_report

    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            _, _, _, _, event, _ = await produce(app, web, config, monkeypatch)
            activate_model(app)
            admin = {"Authorization": "Bearer " + config.admin_token}
            question_marker = "UNIQUE_SYNTHETIC_QUESTION_MARKER_98123"
            answer_marker = "UNIQUE_SYNTHETIC_ANSWER_MARKER_77451"

            def ok_with_usage(request):
                identity = model_input(request)["memories"][0]["memory_id"]
                return httpx.Response(
                    200,
                    json={
                        "id": "msg_ask_ok_1",
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(
                                    {"answer": answer_marker, "citations": [identity]}
                                ),
                            }
                        ],
                        "stop_reason": "end_turn",
                        "usage": {"input_tokens": 120, "output_tokens": 30},
                    },
                )

            # 1) Normal /ask and /ask-stream completion (2 distinct audited rows, zero text stored).
            app.core.state.cmh_questions.transport = httpx.MockTransport(ok_with_usage)
            r1 = await ask(web, admin, event["scope_id"], path=ASK, question=question_marker)
            assert r1.status_code == 200 and r1.json()["mode"] == "generated"
            r2 = await ask(web, admin, event["scope_id"], path=STREAM, question=question_marker)
            assert sse_events(r2)[-1]["mode"] == "generated"

            rows = _audit_rows_for_ask(app)
            assert len(rows) == 2
            assert all(row["outcome"] == "succeeded" for row in rows)
            assert all(
                row["prompt_tokens"] == 120 and row["completion_tokens"] == 30 for row in rows
            )
            assert all(row["total_tokens"] == 150 for row in rows)
            assert all(row["request_id"].startswith("cmh:ask:") for row in rows)
            serialized = json.dumps(rows, ensure_ascii=False)
            assert question_marker not in serialized and answer_marker not in serialized

            # 2) Missing usage payload: succeeded with None token fields.
            def ok_missing_usage(request):
                identity = model_input(request)["memories"][0]["memory_id"]
                return httpx.Response(
                    200,
                    json={
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(
                                    {"answer": "无用量合成回答", "citations": [identity]}
                                ),
                            }
                        ],
                        "stop_reason": "end_turn",
                    },
                )

            app.core.state.cmh_questions.transport = httpx.MockTransport(ok_missing_usage)
            r3 = await ask(web, admin, event["scope_id"], path=ASK)
            # Anthropic's upstream parser rejects missing usage with 503 invalid_model_output,
            # while the audit still truthfully records the HTTP 200 call with None token usage.
            assert r3.status_code == 503
            assert r3.json() == {"detail": "memory_answer_invalid_model_output"}

            # 3) Retry across 2 physical HTTP calls (first fails 500, second succeeds).
            attempts = {"count": 0}

            def fail_then_ok(request):
                attempts["count"] += 1
                if attempts["count"] == 1:
                    return httpx.Response(500, json={"error": {"message": "temporary"}})
                return ok_with_usage(request)

            app.core.state.cmh_questions.transport = httpx.MockTransport(fail_then_ok)
            r_fail = await ask(web, admin, event["scope_id"], path=ASK)
            assert r_fail.status_code == 503
            r_retry = await ask(web, admin, event["scope_id"], path=ASK)
            assert r_retry.status_code == 200 and attempts["count"] == 2

            # 4) In-flight task cancellation records outcome=failed, error_type=cancelled once.
            started = asyncio.Event()

            async def hang(request):
                started.set()
                await asyncio.sleep(30)
                return ok_with_usage(request)

            from cloud_memory_hub.console_qa import AskRequest

            app.core.state.cmh_questions.transport = httpx.MockTransport(hang)
            task = asyncio.create_task(
                app.core.state.cmh_questions.answer(
                    AskRequest(scope_id=event["scope_id"], question=question_marker),
                    "",
                )
            )
            await asyncio.wait_for(started.wait(), timeout=15)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

            final_rows = _audit_rows_for_ask(app)
            assert len(final_rows) == 6
            assert len({row["audit_id"] for row in final_rows}) == 6
            outcomes = sorted((row["outcome"], row["error_type"]) for row in final_rows)
            assert outcomes == [
                ("failed", "cancelled"),
                ("failed", "http_500"),
                ("succeeded", None),
                ("succeeded", None),
                ("succeeded", None),
                ("succeeded", None),
            ]
            # Confirm DB file itself never contains question or answer text.
            db_bytes = app.core.state.model_request_audit_store.database.read_bytes()
            assert question_marker.encode() not in db_bytes
            assert answer_marker.encode() not in db_bytes

            cost = build_cost_report(config.data_dir)
            ask_bucket = cost["ask_memory"]
            assert ask_bucket["requests"] == 6
            assert ask_bucket["succeeded"] == 4
            assert ask_bucket["failed"] == 2
            assert ask_bucket["cancelled"] == 1
            assert ask_bucket["missing_usage_requests"] == 1
            assert ask_bucket["prompt_tokens"] == 360
            assert ask_bucket["completion_tokens"] == 90
            assert ask_bucket["total_tokens"] == 450

    asyncio.run(scenario())


def test_audited_ask_transport_handles_openai_and_anthropic_sse_streams(tmp_path):
    from types import SimpleNamespace

    from cloud_memory_hub.console_qa import AuditedAskTransport
    from one_memory.model_request_audit import ModelRequestAuditStore

    store = ModelRequestAuditStore(tmp_path / "one-memory.sqlite3")
    profile = SimpleNamespace(
        profile_id="prof-1",
        revision=2,
        provider_kind="openai_compatible",
        model="gpt-6",
    )

    class _ChunkStream(httpx.AsyncByteStream):
        def __init__(self, chunks, *, fail_after=None):
            self._chunks = chunks
            self._fail_after = fail_after

        async def __aiter__(self):
            for idx, chunk in enumerate(self._chunks):
                if self._fail_after is not None and idx == self._fail_after:
                    raise asyncio.CancelledError()
                yield chunk

    async def scenario():
        # OpenAI SSE with trailing usage chunk (body text must never be persisted).
        openai_usage = {
            "id": "chatcmpl-1",
            "usage": {
                "prompt_tokens": 40,
                "completion_tokens": 15,
                "total_tokens": 55,
                "prompt_tokens_details": {"cached_tokens": 10},
            },
        }
        openai_chunks = [
            b'data: {"id":"chatcmpl-1","choices":[{"delta":{"content":"SECRET_OPENAI"}}]}\n\n',
            f"data: {json.dumps(openai_usage)}\n\n".encode(),
            b"data: [DONE]\n\n",
        ]
        # Anthropic SSE with message_start + message_delta.
        anthropic_start = {
            "type": "message_start",
            "message": {
                "id": "msg_sse_1",
                "usage": {
                    "input_tokens": 80,
                    "cache_read_input_tokens": 20,
                    "cache_creation_input_tokens": 5,
                    "output_tokens": 1,
                },
            },
        }
        anthropic_chunks = [
            f"data: {json.dumps(anthropic_start)}\n\n".encode(),
            b'data: {"type":"content_block_delta","delta":{"text":"SECRET_ANTHROPIC"}}\n\n',
            b'data: {"type":"message_delta","usage":{"output_tokens":25}}\n\n',
        ]
        # Interrupted SSE stream (cancelled midway after first data frame).
        cancelled_chunks = [
            b'data: {"id":"chatcmpl-2","choices":[{"delta":{"content":"PARTIAL"}}]}\n\n',
            b'data: {"id":"chatcmpl-2","choices":[{"delta":{"content":"NEVER_READ"}}]}\n\n',
        ]

        responses = [
            httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkStream(openai_chunks),
            ),
            httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkStream(anthropic_chunks),
            ),
            httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkStream(cancelled_chunks, fail_after=1),
            ),
            httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                stream=_ChunkStream([b"data: [DONE]\n\n"]),
            ),
        ]
        idx = {"n": 0}

        def handler(request):
            resp = responses[idx["n"]]
            idx["n"] += 1
            return resp

        shared_inner = httpx.MockTransport(handler)
        transport = AuditedAskTransport(
            store,
            request_id="cmh:ask:sse-test",
            profile_provider=lambda: profile,
            inner=shared_inner,
        )
        async with httpx.AsyncClient(transport=transport) as client:
            async with client.stream(
                "POST", "https://synthetic.invalid/v1/chat/completions", json={"stream": True}
            ) as r1:
                await r1.aread()
            async with client.stream(
                "POST", "https://synthetic.invalid/v1/messages", json={"stream": True}
            ) as r2:
                await r2.aread()
            with pytest.raises(asyncio.CancelledError):
                async with client.stream(
                    "POST", "https://synthetic.invalid/v1/chat/completions", json={"stream": True}
                ) as r3:
                    await r3.aread()
            async with client.stream(
                "POST", "https://synthetic.invalid/v1/chat/completions", json={"stream": True}
            ) as r4:
                await r4.aread()

        rows = sorted(store.report(limit=20)["requests"], key=lambda r: r["started_at"])
        assert len(rows) == 4
        assert rows[0]["outcome"] == "succeeded"
        assert rows[0]["prompt_tokens"] == 40
        assert rows[0]["completion_tokens"] == 15
        assert rows[0]["cached_prompt_tokens"] == 10
        assert rows[0]["total_tokens"] == 55
        assert rows[1]["outcome"] == "succeeded"
        assert rows[1]["prompt_tokens"] == 105
        assert rows[1]["completion_tokens"] == 25
        assert rows[1]["cached_prompt_tokens"] == 20
        assert rows[1]["total_tokens"] == 130
        assert rows[2]["outcome"] == "failed" and rows[2]["error_type"] == "cancelled"
        assert rows[3]["outcome"] == "succeeded" and rows[3]["total_tokens"] is None
        raw = store.database.read_bytes()
        assert (
            b"SECRET_OPENAI" not in raw and b"SECRET_ANTHROPIC" not in raw and b"PARTIAL" not in raw
        )

    asyncio.run(scenario())
