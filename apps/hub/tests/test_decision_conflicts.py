"""FR-09/10/11/12: console review, audited adjudication, recall, replay, and purge."""

import asyncio
from dataclasses import replace
from uuid import uuid4

from cloud_memory_hub.app import create_hub
from cloud_memory_hub.decision_conflicts import DecisionConflictStore
from cloud_memory_hub.events import EventEnvelope
from cloud_memory_hub.governance_authority import activate_authority
from cloud_memory_hub.governance_purge import Purger
from cloud_memory_hub.privacy import CredentialFilter
from httpx import ASGITransport, AsyncClient
from test_admin_credentials import OLD, configuration, login


def _hub(tmp_path):
    config = replace(configuration(tmp_path), governance_dir=tmp_path / "governance")
    activate_authority(config.config_dir, config.governance_dir, config.encryption_key, new=True)
    return config, create_hub(config)


def _send_turn(
    ingest,
    token,
    *,
    device_id,
    source_id,
    scope_id,
    text,
    answer=None,
    event_id=None,
    record_id=None,
    conversation_id=None,
):
    messages = [{"role": "user", "text": text}]
    if answer:
        messages.append({"role": "assistant", "text": answer})
    event = EventEnvelope(
        event_id=event_id or str(uuid4()),
        instance_id=ingest.access.instance_id,
        device_id=device_id,
        source_id=source_id,
        scope_id=scope_id,
        conversation_id=conversation_id or str(uuid4()),
        record_id=record_id or str(uuid4()),
        revision=1,
        kind="conversation_turn",
        content={"messages": messages},
    )
    receipt = ingest.accept(token, event)
    return "cmhe:" + receipt["receipt_id"], event


def _setup_two_devices(app):
    access = app.core.state.cmh_governance.access
    ingest = app.core.state.cmh_ingest
    from cloud_memory_hub.remote_access import GrantRequest, NamedResource
    from cloud_memory_hub.remote_ingest import SourceRegistration

    project = access.create_project(NamedResource(display_name="Conflict Project"))["project_id"]
    foreign = access.create_project(NamedResource(display_name="Other Project"))["project_id"]

    devices = []
    for name, adapter in (("MacBook Dev", "claude-code"), ("Ubuntu VM", "codex")):
        issued = access.create_device(NamedResource(display_name=name))
        dev_id = issued.device["device_id"]
        access.replace_grants(
            dev_id,
            GrantRequest(
                expected_revision=1,
                grants=[
                    {
                        "scope_id": scope,
                        "permissions": ["events:write", "memory:read", "history:read"],
                    }
                    for scope in (project, foreign)
                ],
            ),
        )
        src = ingest.create_source(
            SourceRegistration(
                display_name=f"{name} {adapter}",
                adapter_id=adapter,
                device_id=dev_id,
                scope_id=project,
            )
        )["source_id"]
        foreign_src = ingest.create_source(
            SourceRegistration(
                display_name=f"{name} foreign",
                adapter_id=adapter,
                device_id=dev_id,
                scope_id=foreign,
            )
        )["source_id"]
        devices.append(
            {
                "device_id": dev_id,
                "token": issued.credential.get_secret_value(),
                "source_id": src,
                "foreign_source_id": foreign_src,
            }
        )
    return project, foreign, devices[0], devices[1]


def test_conflict_auth_list_adopt_recall_concurrency_replay_and_reopen(tmp_path):
    config, app = _hub(tmp_path)
    project, foreign, dev_a, dev_b = _setup_two_devices(app)
    ingest = app.core.state.cmh_ingest
    originals = app.core.state.cmh_reads.originals

    headers = {"Origin": config.public_origin}

    async def scenario():
        async with app.core.router.lifespan_context(app.core):
            conv_a = str(uuid4())
            conv_b = str(uuid4())
            rec_a, ev_a = _send_turn(
                ingest,
                dev_a["token"],
                device_id=dev_a["device_id"],
                source_id=dev_a["source_id"],
                scope_id=project,
                text="决定:存储引擎=SQLite",
                answer="先按 SQLite 草案评估。",
                conversation_id=conv_a,
            )
            rec_b, ev_b = _send_turn(
                ingest,
                dev_b["token"],
                device_id=dev_b["device_id"],
                source_id=dev_b["source_id"],
                scope_id=project,
                text="决定:存储引擎=Postgres",
                answer="已补充 Postgres 评估。",
                conversation_id=conv_b,
            )
            # Foreign project conflict must never bleed into this project.
            _send_turn(
                ingest,
                dev_a["token"],
                device_id=dev_a["device_id"],
                source_id=dev_a["foreign_source_id"],
                scope_id=foreign,
                text="决定:语言=Rust",
            )
            _send_turn(
                ingest,
                dev_b["token"],
                device_id=dev_b["device_id"],
                source_id=dev_b["foreign_source_id"],
                scope_id=foreign,
                text="决定:语言=Go",
            )
            async with (
                AsyncClient(transport=ASGITransport(app), base_url=config.public_origin) as anon,
                AsyncClient(transport=ASGITransport(app), base_url=config.public_origin) as admin,
            ):
                # 1. Auth & origin enforcement
                assert (
                    await anon.post(
                        "/hub/v1/console/decision-conflicts",
                        json={"scope_id": project},
                        headers=headers,
                    )
                ).status_code == 403
                assert (
                    await anon.post(
                        "/hub/v1/console/decision-conflicts",
                        json={"scope_id": project},
                        headers={**headers, "Authorization": "Bearer " + dev_a["token"]},
                    )
                ).status_code == 403

                await login(admin, config, OLD)
                # Cookie POST without Origin header must fail closed.
                assert (
                    await admin.post(
                        "/hub/v1/console/decision-conflicts",
                        json={"scope_id": project},
                    )
                ).status_code == 403

                boot = await admin.get("/hub/v1/console/bootstrap")
                assert boot.status_code == 200
                assert "decision_conflicts" in boot.json()["features"]

                # 2. Unresolved conflict stays disputed in both console and recall
                listed = await admin.post(
                    "/hub/v1/console/decision-conflicts",
                    json={"scope_id": project},
                    headers=headers,
                )
                assert listed.status_code == 200
                payload = listed.json()
                assert payload["pending_count"] == 1
                assert payload["resolved_count"] == 0
                conflict = payload["conflicts"][0]
                assert conflict["topic"] == "存储引擎"
                assert conflict["status"] == "pending"
                assert conflict["revision"] == 0
                assert {c["record_id"] for c in conflict["candidates"]} == {rec_a, rec_b}
                assert {c["device_display_name"] for c in conflict["candidates"]} == {
                    "MacBook Dev",
                    "Ubuntu VM",
                }
                assert "语言" not in str(payload)

                before_recall = await originals.session_briefs(
                    project,
                    limit=3,
                    query="项目进展",
                    exclude_conversation_id=None,
                    privacy=CredentialFilter(),
                )
                assert any(
                    "决定冲突" in item["summary"] and "待确认" in item["summary"]
                    for item in before_recall
                )

                # 3. Privacy check rejects credentials in rationale
                bad_secret = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "存储引擎",
                        "action": "adopt",
                        "expected_revision": 0,
                        "expected_fingerprint": conflict["evidence_fingerprint"],
                        "selected_record_id": rec_b,
                        "rationale": f"使用管理员密钥 {OLD}",
                    },
                    headers=headers,
                )
                assert bad_secret.status_code == 422

                # 4. Adopt candidate B with rationale
                adopted = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "存储引擎",
                        "action": "adopt",
                        "expected_revision": 0,
                        "expected_fingerprint": conflict["evidence_fingerprint"],
                        "selected_record_id": rec_b,
                        "rationale": "团队评审同意采用 Postgres。",
                    },
                    headers=headers,
                )
                assert adopted.status_code == 200
                res_body = adopted.json()
                assert res_body["revision"] == 1
                assert res_body["action"] == "adopt"
                assert res_body["resolved_value"] == "Postgres"

                # 5. Concurrent / stale revision write is rejected with 409
                stale = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "存储引擎",
                        "action": "ignore",
                        "expected_revision": 0,
                        "expected_fingerprint": conflict["evidence_fingerprint"],
                        "rationale": "并发旧窗口提交",
                    },
                    headers=headers,
                )
                assert stale.status_code == 409
                assert stale.json()["detail"] == "conflict_state_changed"

                # 6. Recall immediately reflects adopted conclusion (including from conv_b itself)
                status_after = await originals.session_briefs(
                    project,
                    limit=3,
                    query="项目进展",
                    exclude_conversation_id=None,
                    privacy=CredentialFilter(),
                )
                assert [item["session_ref"] for item in status_after] == [rec_b]
                assert "管理员已确认决定" in status_after[0]["summary"]
                assert "存储引擎=Postgres" in status_after[0]["summary"]
                assert "决定冲突" not in status_after[0]["summary"]

                # Follow-up in conv_b must not regress to rejected SQLite from conv_a
                from_conv_b = await originals.session_briefs(
                    project,
                    limit=3,
                    query="项目进展",
                    exclude_conversation_id=conv_b,
                    privacy=CredentialFilter(),
                )
                assert from_conv_b == []

                # Original transcript A remains intact and explicitly readable
                md_a = await originals.session_markdown(
                    project, session_ref=rec_a, cursor=None, privacy=CredentialFilter()
                )
                assert "决定:存储引擎=SQLite" in md_a["markdown"]

                # 7. Idempotent replay of existing event keeps resolution active
                ingest.accept(dev_a["token"], ev_a)
                ingest.accept(dev_b["token"], ev_b)
                after_replay = await admin.post(
                    "/hub/v1/console/decision-conflicts",
                    json={"scope_id": project},
                    headers=headers,
                )
                assert after_replay.json()["pending_count"] == 0
                assert after_replay.json()["resolved_count"] == 1
                assert len(after_replay.json()["resolved"][0]["history"]) == 1

                # 8. Re-adjudicate as explicit correction and verify topic search hits new value
                corrected = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "存储引擎",
                        "action": "correct",
                        "expected_revision": 1,
                        "expected_fingerprint": conflict["evidence_fingerprint"],
                        "resolved_value": "DuckDB",
                        "rationale": "补充单机分析需求后更正为 DuckDB。",
                    },
                    headers=headers,
                )
                assert corrected.status_code == 200
                assert corrected.json()["revision"] == 2
                duck_recall = await originals.session_briefs(
                    project,
                    limit=3,
                    query="DuckDB",
                    exclude_conversation_id=None,
                    privacy=CredentialFilter(),
                )
                assert len(duck_recall) == 1
                assert "管理员已更正确认:存储引擎=DuckDB" in duck_recall[0]["summary"]

                # 9. Ignore suppresses conflict warning without confirming a value
                ignored = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "存储引擎",
                        "action": "ignore",
                        "expected_revision": 2,
                        "expected_fingerprint": conflict["evidence_fingerprint"],
                        "rationale": "不同子模块各自独立选型，不构成冲突。",
                    },
                    headers=headers,
                )
                assert ignored.status_code == 200
                assert ignored.json()["revision"] == 3
                ignored_recall = await originals.session_briefs(
                    project,
                    limit=3,
                    query="项目进展",
                    exclude_conversation_id=None,
                    privacy=CredentialFilter(),
                )
                assert len(ignored_recall) == 2
                assert all("决定冲突" not in item["summary"] for item in ignored_recall)

                # 10. New competing evidence changes fingerprint and reopens conflict
                _send_turn(
                    ingest,
                    dev_a["token"],
                    device_id=dev_a["device_id"],
                    source_id=dev_a["source_id"],
                    scope_id=project,
                    text="决定:存储引擎=MySQL",
                )
                reopened = await admin.post(
                    "/hub/v1/console/decision-conflicts",
                    json={"scope_id": project},
                    headers=headers,
                )
                re_data = reopened.json()
                assert re_data["pending_count"] == 1
                assert re_data["resolved_count"] == 0
                item = re_data["conflicts"][0]
                assert item["status"] == "reopened"
                assert item["revision"] == 3
                assert len(item["history"]) == 3
                # Stale fingerprint rejected
                stale_fp = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "存储引擎",
                        "action": "ignore",
                        "expected_revision": 3,
                        "expected_fingerprint": conflict["evidence_fingerprint"],
                    },
                    headers=headers,
                )
                assert stale_fp.status_code == 409
                # Recall reopens as pending conflict
                reopened_recall = await originals.session_briefs(
                    project,
                    limit=3,
                    query="项目进展",
                    exclude_conversation_id=None,
                    privacy=CredentialFilter(),
                )
                assert any(
                    "决定冲突" in r["summary"] and "待确认" in r["summary"] for r in reopened_recall
                )

    asyncio.run(scenario())


def test_forgotten_and_purged_evidence_is_hidden_and_physically_removed(tmp_path):
    config, app = _hub(tmp_path)
    project, _, dev_a, dev_b = _setup_two_devices(app)
    ingest = app.core.state.cmh_ingest

    headers = {"Origin": config.public_origin}

    async def scenario():
        async with app.core.router.lifespan_context(app.core):
            rec_a, _ = _send_turn(
                ingest,
                dev_a["token"],
                device_id=dev_a["device_id"],
                source_id=dev_a["source_id"],
                scope_id=project,
                text="决定:框架=FastAPI",
            )
            rec_b, _ = _send_turn(
                ingest,
                dev_b["token"],
                device_id=dev_b["device_id"],
                source_id=dev_b["source_id"],
                scope_id=project,
                text="决定:框架=Flask",
            )
            rec_c, _ = _send_turn(
                ingest,
                dev_a["token"],
                device_id=dev_a["device_id"],
                source_id=dev_a["source_id"],
                scope_id=project,
                text="决定:框架=Django",
            )
            async with AsyncClient(
                transport=ASGITransport(app), base_url=config.public_origin
            ) as admin:
                await login(admin, config, OLD)
                first = (
                    await admin.post(
                        "/hub/v1/console/decision-conflicts",
                        json={"scope_id": project},
                        headers=headers,
                    )
                ).json()["conflicts"][0]
                adopted = await admin.post(
                    "/hub/v1/console/decision-conflicts/resolve",
                    json={
                        "scope_id": project,
                        "topic": "框架",
                        "action": "adopt",
                        "expected_revision": 0,
                        "expected_fingerprint": first["evidence_fingerprint"],
                        "selected_record_id": rec_a,
                        "rationale": "优先使用异步框架。",
                    },
                    headers=headers,
                )
                assert adopted.status_code == 200

                # Forget rec_a: candidate hidden, history redacts rec_a & FastAPI, conflict reopens
                ingest.suppressed = lambda _: {rec_a: "raw"}
                after_forget = (
                    await admin.post(
                        "/hub/v1/console/decision-conflicts",
                        json={"scope_id": project},
                        headers=headers,
                    )
                ).json()
                assert after_forget["pending_count"] == 1
                reopened = after_forget["conflicts"][0]
                assert reopened["status"] == "reopened"
                assert {c["record_id"] for c in reopened["candidates"]} == {rec_b, rec_c}
                assert "FastAPI" not in str(after_forget)
                assert reopened["history"][0]["evidence_redacted"] is True
                assert reopened["history"][0]["selected_record_id"] is None
                assert reopened["history"][0]["resolved_value"] is None

                # Purge rec_a: resolution and history rows referencing rec_a are physically removed
                raw_uuid = rec_a.removeprefix("cmhe:")
                purger = Purger(ingest, lambda: None, config.data_dir)
                purger._hub_rows({raw_uuid}, set())
                with ingest._database() as db:
                    assert not DecisionConflictStore.receipts_present(db, {raw_uuid})
                    assert (
                        db.execute("SELECT COUNT(*) FROM cmh_decision_resolutions").fetchone()[0]
                        == 0
                    )
                    assert (
                        db.execute(
                            "SELECT COUNT(*) FROM cmh_decision_resolution_history"
                        ).fetchone()[0]
                        == 0
                    )

    asyncio.run(scenario())
