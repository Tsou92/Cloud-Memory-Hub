"""ADR-0082: exercise installed device hooks through the actual HTTP and queue path."""

import asyncio
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
import test_agent_access
import test_transport
from cloud_memory_hub import client_setup
from cloud_memory_hub.agent_config import AgentSettings
from cloud_memory_hub.automatic_contract import (
    REPOSITORY_FIELD,
    REPOSITORY_HEADER,
    REPOSITORY_ROUTE_CHANGED,
)
from cloud_memory_hub.client_routing import managed_project_hook, report_activity
from cloud_memory_hub.client_setup import (
    PairingBundle,
    disable_device_automation,
    import_bundle,
    install_automation,
    install_device_automation,
)
from cloud_memory_hub.onboarding.connect import ConnectError
from cloud_memory_hub.repository_identity import workspace_fingerprint
from test_repository_identity import git

live_hub = test_transport.live_hub
preserve_pytest_log_handlers = test_agent_access.preserve_pytest_log_handlers


async def enroll(client, admin, name, root):
    invitation = await client.post(
        "/hub/v1/automatic/pairings", headers=admin, json={"display_name": name}
    )
    assert invitation.status_code == 201
    data = invitation.json()
    claimant = secrets.token_urlsafe(32)
    claimed = await client.post(
        "/hub/v1/pairings/claim",
        json={
            "pairing_id": data["pairing_id"],
            "invitation_secret": data["invitation_secret"],
            "claimant_secret": claimant,
        },
    )
    assert claimed.status_code == 200
    pair = claimed.json()
    bundle = PairingBundle.model_validate(
        {**pair, "credential": f"cmhdev_v1_{pair['device_id']}_{claimant}"}
    )
    return Path((await import_bundle(bundle, client_root=root))["config_file"]), bundle


def invoke(agent, config, working, *, cwd, session, turn, role, text):
    event = "UserPromptSubmit" if role == "user" else "Stop"
    raw = {
        "hook_event_name": event,
        "session_id": session,
        "turn_id" if agent == "codex" else "prompt_id": turn,
        "prompt" if role == "user" else "last_assistant_message": text,
    }
    if cwd is not None:
        raw["cwd"] = str(cwd)
    command = [
        sys.executable,
        "-m",
        "cloud_memory_hub.agent_cli",
        "--config-file",
        str(config),
        f"{agent}-hook",
        "--device",
    ]
    result = subprocess.run(
        command,
        input=json.dumps(raw),
        text=True,
        capture_output=True,
        timeout=15,
        cwd=working,
        check=True,
    )
    return json.loads(result.stdout), json.loads(result.stderr) if result.stderr else {}


def new_repository(directory, name):
    directory.mkdir()
    git(directory, "init", "-b", "main")
    git(directory, "remote", "add", "origin", f"git@github.com:syntheticorg/{name}.git")
    git(
        directory,
        "-c",
        "user.name=Synthetic",
        "-c",
        "user.email=synthetic@example.test",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-m",
        "synthetic",
    )
    return workspace_fingerprint(directory)


@pytest.mark.skipif(not shutil.which("git"), reason="real Git worktree test")
def test_all_sessions_capture_and_recall_across_agents_on_two_device_credentials(
    live_hub, tmp_path
):
    config, app, uploaded = live_hub
    base = tmp_path.resolve()
    home = base / "fixture-home"
    home.mkdir()
    main, worktree, denied = (base / name for name in ("main", "worktree", "denied"))
    repo = new_repository(main, "shared")
    blocked_repo = new_repository(denied, "blocked")
    git(main, "worktree", "add", "-b", "other", str(worktree))
    cli = Path(sys.executable).absolute().with_name("cloud-memory-agent")
    project_marker = "CMH_TEST_" + secrets.token_hex(9)
    personal_marker = "CMH_TEST_" + secrets.token_hex(9)

    async def scenario():
        admin = {"Authorization": "Bearer " + config.admin_token}
        async with httpx.AsyncClient(base_url=config.public_origin, trust_env=False) as client:

            async def register(key, name):
                project = await client.post(
                    "/hub/v1/projects", headers=admin, json={"display_name": name}
                )
                scope = project.json()["project_id"]
                assigned = await client.post(
                    "/hub/v1/automatic/projects",
                    headers=admin,
                    json={"repository_key": key, "scope_id": scope},
                )
                assert assigned.status_code == 201
                return scope

            project_scope = await register(repo, "Synthetic shared repository")
            a, first = await enroll(client, admin, "First synthetic computer", base / "clients-a")
            b, second = await enroll(client, admin, "Second synthetic computer", base / "clients-b")
            assert first.scope_id == second.scope_id and first.device_id != second.device_id
            await register(blocked_repo, "Repository registered after both invites")
            assert (
                await install_device_automation(
                    a, agent="codex", home=home, executable=cli, background=False
                )
            )["status"] == "configured"
            assert (
                await install_device_automation(
                    b, agent="claude", home=home, executable=cli, background=False
                )
            )["status"] == "configured"
            codex_hooks = json.loads((home / ".codex/hooks.json").read_text())
            claude_hooks = json.loads((home / ".claude/settings.json").read_text())
            for hooks in (codex_hooks, claude_hooks):
                assert set(hooks["hooks"]) == {"UserPromptSubmit", "Stop"}
                assert "--device" in hooks["hooks"]["Stop"][0]["hooks"][0]["command"]
            assert not (main / ".codex").exists() and not (main / ".claude").exists()

            def codex(cwd, session, turn, role, text):
                return invoke(
                    "codex", a, base, cwd=cwd, session=session, turn=turn, role=role, text=text
                )

            def claude(cwd, session, turn):
                output, status = invoke(
                    "claude",
                    b,
                    base,
                    cwd=cwd,
                    session=session,
                    turn=turn,
                    role="user",
                    text="Recall the synthetic project status and lookup value.",
                )
                return output["hookSpecificOutput"]["additionalContext"], status

            assert (
                codex(
                    main,
                    "project-a",
                    "one",
                    "user",
                    "The project lookup value is " + project_marker,
                )[1]["capture"]
                == "queued"
            )
            # Stop can report another cwd. The answer follows the scope from the first event.
            reply = "The lookup value is " + project_marker
            assert codex(None, "project-a", "one", "assistant", reply)[1]["capture"] == "accepted"
            first_saved = len(uploaded)
            assert first_saved == 2
            assert all(json.loads(item)["scope_id"] == project_scope for item in uploaded)
            codex(worktree, "project-a", "one", "assistant", reply)
            assert len(uploaded) == first_saved
            started = time.monotonic()
            context, status = claude(worktree, "project-b", "first")
            assert project_marker in context and status["recall"] == "retrieved"
            assert time.monotonic() - started < 60

            denied_output, denied_status = codex(
                denied, "blocked", "one", "user", "Do not capture."
            )
            assert denied_status["error"] == "source_permission_required"
            assert project_marker not in str(denied_output)
            app.core.state.transport_test_offline = True
            codex(base, "personal", "one", "user", "My lookup value is " + personal_marker)
            assert (
                codex(None, "personal", "one", "assistant", "Saved " + personal_marker)[1][
                    "capture"
                ]
                == "queued"
            )
            assert len(uploaded) == first_saved
            app.core.state.transport_test_offline = False
            assert AgentSettings.from_file(a).open().outbox.status()["queued"] == 2
            assert (await AgentSettings.from_file(a).open().status(sync=True))["queued"] == 0
            context, status = claude(None, "personal-b", "first")
            assert personal_marker in context and status["recall"] == "retrieved"
            assert project_marker not in context
            context, _ = claude(main, "project-b", "second")
            assert project_marker in context and personal_marker not in context
            assert len(uploaded) == first_saved + 2

            app.core.state.transport_test_offline = True
            codex(main, "project-blocked", "one", "user", "Keep project pending.")
            codex(main, "project-blocked", "one", "assistant", "Project still pending.")
            codex(None, "private-ready", "one", "user", "Allow unrelated queued content.")
            codex(None, "private-ready", "one", "assistant", "Personal queued content.")
            app.core.state.transport_test_offline = False
            source = json.loads(uploaded[0])["source_id"]
            assert (
                await client.post(
                    f"/hub/v1/sources/{source}/revoke", headers=admin, json={"expected_revision": 1}
                )
            ).status_code == 200
            assert (await AgentSettings.from_file(a).open().status(sync=True))["queued"] == 2
            assert len(uploaded) == first_saved + 4
            assert all(json.loads(item)["scope_id"] == first.scope_id for item in uploaded[-2:])

            legacy = main / ".codex/hooks.json"
            legacy.parent.mkdir()
            legacy_command = shlex.join(
                [str(cli), "--config-file", str(a), "codex-hook", "--workspace", str(main)]
            )
            legacy.write_text(
                json.dumps(
                    {
                        "hooks": {
                            "UserPromptSubmit": [
                                {"hooks": [{"type": "command", "command": legacy_command}]}
                            ]
                        }
                    }
                )
            )
            _, status = codex(main, "old", "one", "user", "The project hook owns this.")
            assert not status
            if os.name != "nt":
                alias = base / "project-alias"
                alias.symlink_to(main, target_is_directory=True)
                _, status = codex(alias, "old-alias", "one", "user", "Same legacy project.")
                assert not status
                install_automation(a, agent="opencode", workspace=main, home=home, executable=cli)
                assert (
                    await install_device_automation(
                        a, agent="opencode", home=home, executable=cli, background=False
                    )
                )["status"] == "configured"
                plugin = main / ".opencode/plugins/cloud-memory-hub.js"
                assert 'id: "cloud-memory-hub.automation"' in plugin.read_text()
                device_plugin = home / ".config/opencode/plugins/cloud-memory-hub.js"
                assert 'id: "cloud-memory-hub.device-automation"' in device_plugin.read_text()
                assert managed_project_hook(
                    alias, "opencode", "UserPromptSubmit", first.instance_id
                )

            local = home / ".codex/hooks.json"
            codex_hooks["user_setting"] = "preserve synthetic user edit"
            local.write_text(json.dumps(codex_hooks))
            new_bin = base / "new-release"
            new_bin.mkdir()
            upgraded_cli = shutil.copy2(cli, new_bin / cli.name)
            await install_device_automation(
                a, agent="codex", home=home, executable=upgraded_cli, background=False
            )
            updated = json.loads(local.read_text())
            assert updated["user_setting"] == codex_hooks["user_setting"]
            for event in ("Stop", "UserPromptSubmit"):
                assert len(updated["hooks"][event]) == 1
                assert str(new_bin) in updated["hooks"][event][0]["hooks"][0]["command"]
            assert (await disable_device_automation(a, agent="codex", home=home))[
                "status"
            ] == "disabled"
            assert json.loads(local.read_text())["user_setting"] == codex_hooks["user_setting"]
            assert not any(json.loads(local.read_text())["hooks"].values())
            assert legacy_command in legacy.read_text()
            _, status = codex(base, "personal", "later", "user", "Disabled hook.")
            assert not status
            dashboard = (await client.get("/hub/v1/automatic/status", headers=admin)).json()
            activity = {
                item["adapter"]: item
                for device in dashboard["devices"]
                for item in device["agents"]
            }
            assert activity["codex"]["installed"] is False
            assert activity["codex"]["last_receipt_at"]
            assert activity["claude-code"]["last_recall"] == "retrieved"
            assert personal_marker not in json.dumps(dashboard)

    asyncio.run(scenario())


@pytest.mark.skipif(not shutil.which("git"), reason="real Git repository test")
def test_offline_turn_is_held_if_the_repository_became_a_protected_project(live_hub, tmp_path):
    config, app, _ = live_hub
    base = tmp_path.resolve()
    repository = base / "repository"
    key = new_repository(repository, "assigned-after-site-offline")
    home = base / "fixture-home"
    home.mkdir()
    cli = Path(sys.executable).absolute().with_name("cloud-memory-agent")
    marker = "CMH_PROTECTED_" + secrets.token_hex(9)

    async def scenario():
        admin = {"Authorization": "Bearer " + config.admin_token}
        async with httpx.AsyncClient(base_url=config.public_origin, trust_env=False) as client:
            agent, bundle = await enroll(client, admin, "Synthetic offline device", base / "client")
            peer_config, peer = await enroll(client, admin, "Unchanged peer", base / "peer")
            await install_device_automation(
                agent, agent="codex", home=home, executable=cli, background=False
            )
            project = await client.post(
                "/hub/v1/projects", headers=admin, json={"display_name": "Other project"}
            )
            scope = project.json()["project_id"]
            app.core.state.transport_test_offline = True
            try:
                registration = await client.post(
                    "/hub/v1/automatic/projects",
                    headers=admin,
                    json={"repository_key": key, "scope_id": scope},
                )
                assert registration.status_code == 201
                for role in ("user", "assistant"):
                    result, status = invoke(
                        "codex",
                        agent,
                        base,
                        cwd=repository if role == "user" else None,
                        session="offline-repository",
                        turn="one",
                        role=role,
                        text=marker,
                    )
                    assert status["capture"] == "queued" and marker not in json.dumps(result)
            finally:
                app.core.state.transport_test_offline = False
            service = AgentSettings.from_file(agent).open()
            pending = service.outbox.pending()
            assert len(pending) == 2
            assert all(
                json.loads(item.payload)["content"]["metadata"][REPOSITORY_FIELD] == key
                for item in pending
            )
            denied = await client.post(
                "/hub/v1/sessions/recent",
                headers={
                    "Authorization": "Bearer " + bundle.credential.get_secret_value(),
                    REPOSITORY_HEADER: key,
                },
                json={"scope_id": bundle.scope_id, "query": marker},
            )
            assert denied.status_code == 403 and denied.json()["detail"] == REPOSITORY_ROUTE_CHANGED
            assert (await service._deliver()).code == REPOSITORY_ROUTE_CHANGED
            assert service.outbox.pending() == pending

            for role in ("user", "assistant"):
                _, state = invoke(
                    "codex",
                    agent,
                    base,
                    cwd=None,
                    session="ordinary",
                    turn="one",
                    role=role,
                    text="Separate ordinary session.",
                )
            assert state["capture"] == "accepted" and service.outbox.pending() == pending
            denied = await client.post(
                "/hub/v1/sessions/recent",
                headers={"Authorization": "Bearer " + bundle.credential.get_secret_value()},
                json={"scope_id": bundle.scope_id, "query": ""},
            )
            denied.raise_for_status()
            assert marker not in denied.text
            _, next_turn = invoke(
                "codex",
                agent,
                base,
                cwd=repository,
                session="offline-repository",
                turn="two",
                role="user",
                text="New turn after reconnect.",
            )
            assert next_turn["error"] == "source_permission_required"

            # Grant just this project with the original device credential still in use.
            inventory = await client.get("/hub/v1/devices", headers=admin)
            device = next(
                d for d in inventory.json()["devices"] if d["device_id"] == bundle.device_id
            )
            assert not any(grant["scope_id"] == scope for grant in device["grants"])
            grant = {
                "scope_id": scope,
                "permissions": ["events:write", "memory:read", "history:read"],
            }
            path = f"/hub/v1/devices/{bundle.device_id}/grants"
            change = {
                "expected_revision": device["revision"],
                "grants": [*device["grants"], grant],
            }
            updated = await client.put(path, headers=admin, json=change)
            updated.raise_for_status()
            assert updated.json()["device_id"] == bundle.device_id
            assert updated.json()["revision"] == device["revision"] + 1
            assert all(g in updated.json()["grants"] for g in device["grants"])
            stale = await client.put(path, headers=admin, json=change)
            assert stale.status_code == 409 and stale.json()["detail"] == "revision_conflict"

            # Immediately retry with the cached denial, original configuration and session.
            fresh = "CMH_GRANTED_" + secrets.token_hex(9)
            for role in ("user", "assistant"):
                _, status = invoke(
                    "codex",
                    agent,
                    base,
                    cwd=repository if role == "user" else None,
                    session="offline-repository",
                    turn="three",
                    role=role,
                    text=fresh,
                )
                assert "error" not in status
            assert status["capture"] == "accepted"
            assert service.outbox.pending() == pending
            recent = await client.post(
                "/hub/v1/sessions/recent",
                headers={
                    "Authorization": "Bearer " + bundle.credential.get_secret_value(),
                    REPOSITORY_HEADER: key,
                },
                json={"scope_id": scope, "query": ""},
            )
            recent.raise_for_status()
            assert fresh in recent.text and marker not in recent.text

            # A per-device grant cannot expand the other pre-existing pairing.
            blocked = await client.post(
                "/hub/v1/sessions/recent",
                headers={
                    "Authorization": "Bearer " + peer.credential.get_secret_value(),
                    REPOSITORY_HEADER: key,
                },
                json={"scope_id": scope, "query": "继续"},
            )
            assert blocked.status_code == 403 and fresh not in blocked.text
            peer_home = base / "peer-home"
            peer_home.mkdir()
            await install_device_automation(
                peer_config, agent="codex", home=peer_home, executable=cli, background=False
            )
            output, status = invoke(
                "codex",
                peer_config,
                base,
                cwd=repository,
                session="isolated-peer",
                turn="one",
                role="user",
                text="继续",
            )
            assert status["error"] == "source_permission_required" and fresh not in str(output)
            assert not AgentSettings.from_file(peer_config).open().outbox.pending()

    asyncio.run(scenario())


def test_slow_install_and_disable_requests_still_update_device_diagnostics(live_hub, tmp_path):
    config, _, _ = live_hub

    class SlowStatusRequest(httpx.AsyncHTTPTransport):
        async def handle_async_request(self, request):
            await asyncio.sleep(0.65)
            return await super().handle_async_request(request)

    async def scenario():
        admin = {"Authorization": "Bearer " + config.admin_token}
        async with httpx.AsyncClient(base_url=config.public_origin, trust_env=False) as client:
            agent_file, bundle = await enroll(client, admin, "Synthetic setup", tmp_path / "a")
            service = AgentSettings.from_file(agent_file).open()
            for action, expected in (("installed", True), ("disabled", False)):
                service.transport = SlowStatusRequest()
                await report_activity(service, "codex", action=action)
                response = await client.get("/hub/v1/automatic/status", headers=admin)
                response.raise_for_status()
                (device,) = response.json()["devices"]
                assert device["device_id"] == bundle.device_id
                (activity,) = device["agents"]
                assert activity["adapter"] == "codex" and activity["installed"] is expected

    asyncio.run(scenario())


def test_dsh_package_is_retryable_and_keeps_mcp_credentials_out_of_profile(
    live_hub,
    tmp_path,
    monkeypatch,
):
    config, _, _ = live_hub
    local = tmp_path.resolve()
    device_home = local / "device home"
    device_home.mkdir()
    agent_binary = Path(sys.executable).with_name("cloud-memory-agent")
    attempts = []

    def register(package, path, env):
        assert path == device_home
        assert env["DSH_HOME"] == str(device_home / ".dsh")
        attempts.append(package)
        if len(attempts) == 1:
            raise ConnectError("dsh_profile_action_required")

    monkeypatch.setattr(client_setup, "register_dsh_plugin", register)

    async def scenario():
        admin = {"Authorization": "Bearer " + config.admin_token}
        async with httpx.AsyncClient(base_url=config.public_origin, trust_env=False) as client:
            binding, pair = await enroll(client, admin, "Synthetic DSH", local / "client")
            options = dict(
                agent="dsh",
                home=device_home,
                executable=agent_binary,
                background=False,
                register_host=True,
            )
            assert await install_device_automation(binding, **options) == {
                "status": "dsh_profile_action_required"
            }
            pending = (await client.get("/hub/v1/automatic/status", headers=admin)).json()
            assert not any(agent["installed"] for agent in pending["devices"][0]["agents"])
            assert (await install_device_automation(binding, **options))["status"] == "configured"
            first, repeated = attempts
            assert first == repeated
            manifest = json.loads((first / "package.json").read_text())
            assert manifest["name"] == "@cloud-memory-hub/dsh-capture"
            raw = (first / "cordis.patch.yml").read_text()
            assert pair.credential.get_secret_value() not in raw
            capture, mcp = json.loads(raw)[0]["insert"]
            assert capture["name"] == manifest["name"]
            assert Path(mcp["config"]["command"]).name == "cloud-memory-mcp"
            assert mcp["config"]["args"] == ["--config-file", str(binding)]
            assert (first / "lib/index.js").is_file()
            finished = (await client.get("/hub/v1/automatic/status", headers=admin)).json()
            (agent,) = finished["devices"][0]["agents"]
            assert agent["adapter"] == "deepseek-harness" and agent["installed"]

    asyncio.run(scenario())


@pytest.mark.parametrize("foreground", [False, True], ids=["watcher", "another-agent-hook"])
def test_delivery_reports_receipts_for_each_agent_in_the_batch(live_hub, tmp_path, foreground):
    config, app, uploaded = live_hub
    base = tmp_path.resolve()
    home = base / "fixture-home"
    home.mkdir()
    cli = Path(sys.executable).absolute().with_name("cloud-memory-agent")
    marker = "CMH_BACKGROUND_" + secrets.token_hex(9)

    async def scenario():
        admin = {"Authorization": "Bearer " + config.admin_token}
        async with httpx.AsyncClient(base_url=config.public_origin, trust_env=False) as client:
            binding, _ = await enroll(
                client, admin, "Synthetic background delivery", base / "client"
            )
            for agent in ("codex", "claude"):
                result = await install_device_automation(
                    binding, agent=agent, home=home, executable=cli, background=False
                )
                assert result["status"] == "configured"

            async def activity():
                response = await client.get("/hub/v1/automatic/status", headers=admin)
                response.raise_for_status()
                return {
                    entry["adapter"]: entry for entry in response.json()["devices"][0]["agents"]
                }

            app.core.state.transport_test_offline = True
            try:
                for role in ("user", "assistant"):
                    invoke(
                        "codex",
                        binding,
                        base,
                        cwd=None,
                        session="background-delivery",
                        turn="first",
                        role=role,
                        text=f"Synthetic {role} {marker}",
                    )
                assert not uploaded
                assert (await disable_device_automation(binding, agent="codex", home=home))[
                    "status"
                ] == "disabled"
                before = (await activity())["codex"]
                assert before["queued"] == 2 and before["last_receipt_at"] is None
                assert before["last_hook_at"] and before["installed"] is False
            finally:
                app.core.state.transport_test_offline = False

            settings = AgentSettings.from_file(binding)

            def assert_delivered(status):
                assert len(uploaded) == (4 if foreground else 2)
                assert settings.open().outbox.status()["queued"] == 0
                assert status["codex"]["queued"] == status["claude-code"]["queued"] == 0
                assert status["codex"]["last_receipt_at"] is not None
                assert (status["claude-code"]["last_receipt_at"] is not None) is foreground
                assert status["codex"]["last_hook_at"] == before["last_hook_at"]
                assert status["codex"]["last_recall"] == before["last_recall"]
                assert status["codex"]["installed"] is False
                assert marker not in json.dumps(status)

            if foreground:
                for role in ("user", "assistant"):
                    invoke(
                        "claude",
                        binding,
                        base,
                        cwd=base,
                        session="foreground-delivery",
                        turn="other-agent",
                        role=role,
                        text=f"Synthetic {role} from another agent",
                    )
                assert_delivered(await activity())
                return

            with subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "cloud_memory_hub.connector",
                    "watch",
                    "--connection-file",
                    str(settings.connection_file),
                    "--state-dir",
                    str(settings.state_dir),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ) as watcher:
                try:
                    for _ in range(100):
                        status = await activity()
                        if status["codex"]["last_receipt_at"] is not None:
                            break
                        assert watcher.poll() is None
                        await asyncio.sleep(0.1)
                    else:
                        pytest.fail("background delivery did not update automatic diagnostics")
                    assert_delivered(status)
                finally:
                    if watcher.poll() is None:
                        watcher.terminate()

    asyncio.run(scenario())
