"""FR-01/05/10/12: project overview reads one visible, accepted handoff."""

import asyncio
import json
from uuid import uuid4

import pytest
from cloud_memory_hub.agent_access import HANDOFF_METADATA
from cloud_memory_hub.events import prepare_event
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.remote_access import AccessError
from test_original_archive import config_for
from test_output_lineage import accepted, fixture
from test_remote_ingest import provision

PATH = "/hub/v1/console/latest-handoff"


def handoff_event(base, goal):
    document = {
        "goal": goal,
        "state": "已在测试环境启动",
        "decisions": ["复用已有接入"],
        "blockers": ["等待实机验收"],
        "next_steps": ["跑一轮完整接续"],
    }
    raw = {
        **base,
        "event_id": str(uuid4()),
        "record_id": str(uuid4()),
        "kind": "operation",
        "content": {
            "text": json.dumps(document, ensure_ascii=False, separators=(",", ":")),
            "metadata": HANDOFF_METADATA,
        },
    }
    return prepare_event(raw, CredentialFilter()).model_dump(mode="json"), document


def test_latest_handoff_uses_project_archive_and_visibility(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            admin, device, _, base = await provision(web, config)
            scope_id = base["scope_id"]

            async def fetch(scope=scope_id, headers=admin):
                return await web.post(PATH, headers=headers, json={"scope_id": scope})

            assert (await fetch(headers=device)).status_code == 403
            assert (
                await fetch(headers={**admin, "Origin": "https://foreign.invalid"})
            ).status_code == 403
            assert (await fetch("global")).status_code == 404
            assert (await fetch(str(uuid4()))).status_code == 404
            assert (await fetch()).json()["handoff"] is None

            older, older_document = handoff_event(base, "早先交接")
            older_id = await accepted(web, device, older)
            latest, document = handoff_event(base, "最新交接")
            latest["occurred_at"] = "2020-01-01T00:00:00Z"
            latest_id = await accepted(web, device, latest)

            # Even a full activity page of newer conversations must not mask the handoff.
            for _ in range(11):
                await accepted(
                    web, device, {**base, "event_id": str(uuid4()), "record_id": str(uuid4())}
                )
            _, foreign_device, _, foreign = await provision(web, config)
            other, _ = handoff_event(foreign, "另一个项目")
            await accepted(web, foreign_device, other)
            malformed, _ = handoff_event(base, "无法解析的交接")
            malformed["content"]["text"] = "not a handoff"
            await accepted(web, device, malformed)
            reply = await fetch()
            assert reply.status_code == 200, reply.text
            assert reply.headers["cache-control"] == "no-store"
            value = reply.json()
            assert value["scope_id"] == scope_id and value["instance_id"] == base["instance_id"]
            assert value["content_trust"] == "untrusted_history"
            assert value["handoff"]["record_id"] == f"cmhe:{latest_id}"
            assert value["handoff"]["accepted_at"] > 1_577_836_800
            assert value["handoff"]["document"] == document

            ingest = app.core.state.cmh_console.ingest
            hidden = {f"cmhe:{latest_id}": "forgotten"}
            monkeypatch.setattr(ingest, "suppressed", lambda scope: hidden)
            result = (await fetch()).json()["handoff"]
            assert result["record_id"] == f"cmhe:{older_id}"
            assert result["document"] == older_document

            suppression = iter([{}, hidden])
            monkeypatch.setattr(ingest, "suppressed", lambda scope: next(suppression, hidden))
            with pytest.raises(AccessError, match="session_changed"):
                await app.core.state.cmh_console.reads.originals.latest_handoff(
                    scope_id, CredentialFilter()
                )

    asyncio.run(scenario())
