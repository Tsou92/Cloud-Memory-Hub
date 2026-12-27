"""FR-02/FR-08/ENG-01: Cursor, Windsurf, Linux systemd --user, and Intel Mac boundary (ADR-0094)."""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
import subprocess
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from cloud_memory_hub import agent_hook, client_service, client_setup
from cloud_memory_hub.client_service import ClientServiceError
from cloud_memory_hub.client_setup import PairingBundle, import_bundle
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.onboarding import connect
from cloud_memory_hub.source_capture import SourceConfiguration, collect_source, initialize_capture
from httpx import ASGITransport
from test_governance_execution import EXECUTE, PREVIEW, read
from test_original_archive import config_for
from test_output_lineage import fixture
from test_remote_ingest import provision
from test_remote_read import grant_reads


def _synthetic_token() -> str:
    return "ghp_" + "CursorSynthetic" + "0123456789abcdef"


def _create_source(web, admin, device_id, scope_id, adapter_id, name):
    async def run():
        reply = await web.post(
            "/hub/v1/sources",
            headers=admin,
            json={
                "display_name": name,
                "adapter_id": adapter_id,
                "device_id": device_id,
                "scope_id": scope_id,
            },
        )
        assert reply.status_code == 201, reply.text
        return reply.json()["source_id"]

    return run()


def _write_agent_config(tmp_path: Path, event: dict, token: str) -> Path:
    client_dir = tmp_path / "client"
    client_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn_file = client_dir / "connection.json"
    conn_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "origin": "https://memory.example.test",
                "instance_id": event["instance_id"],
                "device_id": event["device_id"],
                "credential": token,
            }
        ),
        encoding="utf-8",
    )
    conn_file.chmod(0o600)
    LocalOutbox.initialize(
        client_dir / "outbox.sqlite3",
        instance_id=event["instance_id"],
        device_id=event["device_id"],
    )
    config_file = client_dir / "agent.json"
    config_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "state_dir": str(client_dir),
                "connection_file": str(conn_file),
                "scope_id": event["scope_id"],
                "source_id": event["source_id"],
            }
        ),
        encoding="utf-8",
    )
    config_file.chmod(0o600)
    return config_file


def test_cursor_and_windsurf_visible_hooks_and_claude_cursor_dedupe(tmp_path):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    cursor_prompt = {
        "hook_event_name": "beforeSubmitPrompt",
        "conversation_id": "conv-cursor-1",
        "generation_id": "gen-1",
        "cursor_version": "3.29.9",
        "workspace_roots": [str(workspace)],
        "prompt": "Cursor turn question alpha",
    }
    cursor_reply = {
        "hook_event_name": "afterAgentResponse",
        "conversation_id": "conv-cursor-1",
        "generation_id": "gen-1",
        "cursor_version": "3.29.9",
        "workspace_roots": [str(workspace)],
        "text": "Cursor visible answer beta",
    }
    windsurf_prompt = {
        "agent_action_name": "pre_user_prompt",
        "trajectory_id": "traj-ws-1",
        "execution_id": "exec-1",
        "workspace_roots": [str(workspace)],
        "tool_info": {"user_prompt": "Windsurf question gamma"},
    }
    windsurf_reply = {
        "agent_action_name": "post_cascade_response",
        "trajectory_id": "traj-ws-1",
        "execution_id": "exec-1",
        "workspace_roots": [str(workspace)],
        "tool_info": {"response": "Windsurf answer delta"},
    }

    with patch.object(Path, "cwd", return_value=workspace):
        msg_cu = agent_hook.visible_message(cursor_prompt, workspace, adapter="cursor")
        assert msg_cu == (
            "beforeSubmitPrompt",
            "user",
            "Cursor turn question alpha",
            "conv-cursor-1",
            "gen-1",
        )
        msg_ca = agent_hook.visible_message(cursor_reply, workspace, adapter="cursor")
        assert msg_ca == (
            "afterAgentResponse",
            "assistant",
            "Cursor visible answer beta",
            "conv-cursor-1",
            "gen-1",
        )
        # Non-cursor hook MUST ignore payloads carrying cursor_version.
        assert (
            agent_hook.visible_message(
                {**cursor_prompt, "hook_event_name": "UserPromptSubmit"},
                workspace,
                adapter="claude-code",
            )
            is None
        )
        msg_wu = agent_hook.visible_message(windsurf_prompt, workspace, adapter="windsurf")
        assert msg_wu == (
            "pre_user_prompt",
            "user",
            "Windsurf question gamma",
            "traj-ws-1",
            "exec-1",
        )
        msg_wa = agent_hook.visible_message(windsurf_reply, workspace, adapter="windsurf")
        assert msg_wa == (
            "post_cascade_response",
            "assistant",
            "Windsurf answer delta",
            "traj-ws-1",
            "exec-1",
        )

    assert agent_hook._cursor_context_output("CTX") == {
        "continue": True,
        "additional_context": "CTX",
    }
    out, status = agent_hook._cursor_failure_output("transport_unavailable")
    assert out == {"continue": True}
    assert status["state"] == "unavailable"


def test_cursor_and_windsurf_hook_install_upgrade_disable_preserve_user_hooks(tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    project = tmp_path / "project"
    project.mkdir(mode=0o700)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(mode=0o700)
    exe = fake_bin / "cloud-memory-agent"
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(0o755)
    old_exe = fake_bin / "old" / "cloud-memory-agent"
    old_exe.parent.mkdir(mode=0o700)
    old_exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    old_exe.chmod(0o755)

    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            admin = {"Authorization": "Bearer " + config.admin_token}
            invitation = await web.post(
                "/hub/v1/automatic/pairings",
                headers=admin,
                json={"display_name": "Cursor/Windsurf Mac"},
            )
            assert invitation.status_code == 201, invitation.text
            data = invitation.json()
            claimant = secrets.token_urlsafe(32)
            claimed = await web.post(
                "/hub/v1/pairings/claim",
                json={
                    "pairing_id": data["pairing_id"],
                    "invitation_secret": data["invitation_secret"],
                    "claimant_secret": claimant,
                },
            )
            assert claimed.status_code == 200, claimed.text
            pair = claimed.json()
            bundle = PairingBundle.model_validate(
                {**pair, "credential": f"cmhdev_v1_{pair['device_id']}_{claimant}"}
            )
            transport = ASGITransport(app)
            cfg_file = Path(
                (
                    await import_bundle(
                        bundle, client_root=tmp_path / "clients", transport=transport
                    )
                )["config_file"]
            )
            # Seed pre-existing user hooks in both files.
            cursor_hooks = home / ".cursor" / "hooks.json"
            cursor_hooks.parent.mkdir(parents=True, exist_ok=True)
            cursor_hooks.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "hooks": {"beforeSubmitPrompt": [{"command": "echo keep-cursor-user"}]},
                    }
                ),
                encoding="utf-8",
            )
            ws_hooks = home / ".codeium" / "windsurf" / "hooks.json"
            ws_hooks.parent.mkdir(parents=True, exist_ok=True)
            ws_hooks.write_text(
                json.dumps(
                    {"hooks": {"pre_user_prompt": [{"command": "echo keep-windsurf-user"}]}}
                ),
                encoding="utf-8",
            )
            for agent, target, events, extra_key in (
                (
                    "cursor",
                    cursor_hooks,
                    ("beforeSubmitPrompt", "afterAgentResponse"),
                    "timeout",
                ),
                (
                    "windsurf",
                    ws_hooks,
                    ("pre_user_prompt", "post_cascade_response"),
                    "show_output",
                ),
            ):
                res1 = await client_setup.install_device_automation(
                    cfg_file,
                    agent=agent,
                    home=home,
                    executable=old_exe,
                    transport=transport,
                    background=False,
                )
                assert res1["status"] == "configured"
                # Upgrade to new executable.
                res2 = await client_setup.install_device_automation(
                    cfg_file,
                    agent=agent,
                    home=home,
                    executable=exe,
                    transport=transport,
                    background=False,
                )
                assert res2["status"] == "configured"
                doc = json.loads(target.read_text(encoding="utf-8"))
                for ev in events:
                    cmds = [entry["command"] for entry in doc["hooks"][ev]]
                    assert any(str(exe) in c for c in cmds)
                    assert not any(str(old_exe) in c for c in cmds)
                    assert any(
                        extra_key in entry
                        for entry in doc["hooks"][ev]
                        if str(exe) in entry["command"]
                    )
                # Disable removes only our entries and keeps user hooks untouched.
                dis = await client_setup.disable_device_automation(cfg_file, agent=agent, home=home)
                assert dis["status"] == "disabled"
                after = json.loads(target.read_text(encoding="utf-8"))
                if agent == "cursor":
                    assert after["hooks"]["beforeSubmitPrompt"] == [
                        {"command": "echo keep-cursor-user"}
                    ]
                    assert "afterAgentResponse" not in after["hooks"]
                else:
                    assert after["hooks"]["pre_user_prompt"] == [
                        {"command": "echo keep-windsurf-user"}
                    ]
                    assert "post_cascade_response" not in after["hooks"]

            # End-to-end hook processing: Cursor writes turn 1 + gets additional_context on turn 2;
            # Windsurf writes silently without injecting additional_context.
            # Re-install Cursor/Windsurf routes cleanly for live _run_message check.
            await client_setup.install_device_automation(
                cfg_file,
                agent="cursor",
                home=home,
                executable=exe,
                transport=transport,
                background=False,
            )
            await client_setup.install_device_automation(
                cfg_file,
                agent="windsurf",
                home=home,
                executable=exe,
                transport=transport,
                background=False,
            )
            peer_marker = "PeerCursorContinuityToken42"
            c_raw_1 = {
                "hook_event_name": "beforeSubmitPrompt",
                "conversation_id": "conv-live-1",
                "generation_id": "gen-live-1",
                "cursor_version": "3.29.9",
                "workspace_roots": [str(project)],
                "prompt": f"Remember decision {peer_marker}",
            }
            c_raw_2 = {
                "hook_event_name": "afterAgentResponse",
                "conversation_id": "conv-live-1",
                "generation_id": "gen-live-1",
                "cursor_version": "3.29.9",
                "workspace_roots": [str(project)],
                "text": f"Saved decision {peer_marker}.",
            }
            c_raw_3 = {
                "hook_event_name": "beforeSubmitPrompt",
                "conversation_id": "conv-live-2",
                "generation_id": "gen-live-2",
                "cursor_version": "3.29.9",
                "workspace_roots": [str(project)],
                "prompt": f"Continue {peer_marker}",
            }
            ws_raw = {
                "agent_action_name": "pre_user_prompt",
                "trajectory_id": "traj-live-1",
                "execution_id": "exec-live-1",
                "workspace_roots": [str(project)],
                "tool_info": {"user_prompt": "Windsurf silent capture marker 99"},
            }
            with patch(
                "cloud_memory_hub.transport.create_async_client",
                side_effect=lambda **kw: __import__("httpx").AsyncClient(
                    transport=transport, **{k: v for k, v in kw.items() if k != "transport"}
                ),
            ):
                for raw in (c_raw_1, c_raw_2):
                    msg = agent_hook.visible_message(raw, project, adapter="cursor", automatic=True)
                    out, status = await agent_hook._run_message(
                        cfg_file,
                        raw,
                        msg,
                        "cursor",
                        automatic=True,
                        recall_event="beforeSubmitPrompt",
                        silent_output=agent_hook.CURSOR_SILENT,
                    )
                    assert out["continue"] is True
                msg3 = agent_hook.visible_message(
                    c_raw_3, project, adapter="cursor", automatic=True
                )
                out3, status3 = await agent_hook._run_message(
                    cfg_file,
                    c_raw_3,
                    msg3,
                    "cursor",
                    automatic=True,
                    recall_event="beforeSubmitPrompt",
                    silent_output=agent_hook.CURSOR_SILENT,
                )
                assert out3["continue"] is True
                assert "additional_context" in out3
                assert peer_marker in out3["additional_context"]
                assert status3["recall"] == "retrieved"

                ws_msg = agent_hook.visible_message(
                    ws_raw, project, adapter="windsurf", automatic=True
                )
                ws_out, ws_status = await agent_hook._run_message(
                    cfg_file,
                    ws_raw,
                    ws_msg,
                    "windsurf",
                    automatic=True,
                    recall_event=None,
                    silent_output=agent_hook.WINDSURF_SILENT,
                )
                assert ws_out == {}
                assert ws_status["recall"] == "not_requested"
                assert ws_status["capture"] == "accepted"

    asyncio.run(scenario())


def test_cursor_and_windsurf_history_incremental_redaction_and_anti_resurrection(tmp_path):
    config = config_for(tmp_path)
    workspace = str(tmp_path / "proj-alpha")
    foreign_workspace = str(tmp_path / "proj-other")
    secret = _synthetic_token()

    # Prepare synthetic Cursor directory: transcript JSONL (with trailing thinking) + state.vscdb.
    cursor_root = tmp_path / "cursor-data"
    slug = workspace.lstrip("/").replace("/", "-")
    foreign_slug = foreign_workspace.lstrip("/").replace("/", "-")
    t_dir = cursor_root / "projects" / slug / "agent-transcripts"
    f_dir = cursor_root / "projects" / foreign_slug / "agent-transcripts"
    t_dir.mkdir(parents=True)
    f_dir.mkdir(parents=True)
    cursor_jsonl = t_dir / "conv-1.jsonl"
    cursor_jsonl.write_text(
        json.dumps(
            {
                "role": "user",
                "id": "cu-1",
                "message": {
                    "content": [{"type": "text", "text": f"Cursor history marker 1 {secret}"}]
                },
            }
        )
        + "\n"
        + json.dumps(
            {
                "role": "assistant",
                "id": "ca-1",
                "message": {
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Visible Cursor answer alpha.\n\n"
                                "Let's think privately about secrets."
                            ),
                        }
                    ]
                },
            }
        )
        + "\n"
        + json.dumps(
            {
                "role": "user",
                "id": "cu-media",
                "message": {
                    "content": [
                        {"type": "text", "text": "Has unsupported image"},
                        {"type": "image", "source": {"type": "base64", "data": "AAAA"}},
                    ]
                },
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (f_dir / "conv-foreign.jsonl").write_text(
        json.dumps(
            {
                "role": "user",
                "id": "cu-foreign",
                "message": {"content": [{"type": "text", "text": "Foreign project leak"}]},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    # Legacy state.vscdb with workspace.json + WAL update later.
    ws_storage = cursor_root / "workspaceStorage" / "abc123"
    ws_storage.mkdir(parents=True)
    (ws_storage / "workspace.json").write_text(
        json.dumps({"folder": f"file://{workspace}"}), encoding="utf-8"
    )
    vscdb = ws_storage / "state.vscdb"
    with sqlite3.connect(vscdb) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE cursorDiskKV (key TEXT PRIMARY KEY, value TEXT)")
        db.execute(
            "INSERT INTO cursorDiskKV(key, value) VALUES (?, ?)",
            (
                "bubbleId:c1:1",
                json.dumps({"type": 1, "text": "Legacy Cursor vscdb fact"}),
            ),
        )
        db.commit()

    # Prepare synthetic Windsurf directory: Cascade JSONL + proprietary .pb binary (must skip).
    ws_root = tmp_path / "windsurf-data"
    ws_root.mkdir(parents=True)
    ws_jsonl = ws_root / "traj-1.jsonl"
    ws_jsonl.write_text(
        json.dumps(
            {
                "type": "user_input",
                "trajectory_id": "traj-1",
                "execution_id": "ex-1",
                "workspace": workspace,
                "user_input": {"user_response": f"Windsurf history marker 1 {secret}"},
            }
        )
        + "\n"
        + json.dumps(
            {
                "type": "planner_response",
                "trajectory_id": "traj-1",
                "execution_id": "ex-2",
                "workspace": workspace,
                "planner_response": {"response": "Windsurf visible answer one."},
            }
        )
        + "\n"
        + json.dumps(
            {
                "type": "thinking",
                "trajectory_id": "traj-1",
                "execution_id": "ex-think",
                "workspace": workspace,
                "text": "Hidden Windsurf thought",
            }
        )
        + "\n"
        + json.dumps(
            {
                "type": "user_input",
                "trajectory_id": "traj-foreign",
                "execution_id": "ex-f",
                "workspace": foreign_workspace,
                "user_input": {"user_response": "Windsurf foreign leak"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (ws_root / "opaque-cascade.pb").write_bytes(b"\x00\x01\x02BINARY_PROPRIETARY_PB")

    async def scenario():
        async with fixture(config) as (app, web):
            admin, headers, token, event = await provision(web, config)
            await grant_reads(
                web,
                admin,
                event,
                permissions=("events:write", "memory:read", "history:read"),
            )
            scope = event["scope_id"]
            dev_id = event["device_id"]
            c_source = await _create_source(web, admin, dev_id, scope, "cursor", "Cursor Src")
            w_source = await _create_source(web, admin, dev_id, scope, "windsurf", "Windsurf Src")

            outbox = LocalOutbox.initialize(
                tmp_path / "outbox.sqlite3", instance_id=event["instance_id"], device_id=dev_id
            )
            c_cfg = SourceConfiguration(
                adapter_id="cursor",
                source_id=c_source,
                scope_id=scope,
                source_root=str(cursor_root),
                workspace=workspace,
            )
            w_cfg = SourceConfiguration(
                adapter_id="windsurf",
                source_id=w_source,
                scope_id=scope,
                source_root=str(ws_root),
                workspace=workspace,
            )
            initialize_capture(outbox, c_cfg)
            initialize_capture(outbox, w_cfg)

            c_res = await collect_source(outbox, c_cfg, capture_kind="history_import")
            assert c_res["queued"] >= 2, c_res
            assert c_res["skipped"].get("source_media_not_supported") == 1

            w_res = await collect_source(outbox, w_cfg, capture_kind="history_import")
            assert w_res["queued"] == 2, w_res

            # Verify redaction, thinking stripping, foreign exclusion, and .pb exclusion.
            with sqlite3.connect(outbox.path) as db:
                payloads = "\n".join(r[0] for r in db.execute("SELECT payload FROM events"))
            assert secret not in payloads
            assert "<redacted-secret>" in payloads
            assert "Let's think privately" not in payloads
            assert "Hidden Windsurf thought" not in payloads
            assert "Foreign project leak" not in payloads
            assert "Windsurf foreign leak" not in payloads
            assert "BINARY_PROPRIETARY_PB" not in payloads
            assert "Visible Cursor answer alpha." in payloads
            assert "Windsurf visible answer one." in payloads

            # Incremental appends on both JSONL files.
            with cursor_jsonl.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "role": "user",
                            "id": "cu-2",
                            "message": {
                                "content": [{"type": "text", "text": "Cursor incremental turn 2"}]
                            },
                        }
                    )
                    + "\n"
                )
            with ws_jsonl.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "role": "user",
                            "trajectory_id": "traj-1",
                            "execution_id": "ex-3",
                            "workspace": workspace,
                            "content": "Windsurf incremental turn 2",
                        }
                    )
                    + "\n"
                )
            c_inc = await collect_source(outbox, c_cfg, capture_kind="incremental_capture")
            w_inc = await collect_source(outbox, w_cfg, capture_kind="incremental_capture")
            assert c_inc["queued"] == 1 and w_inc["queued"] == 1

            # Deliver all events and verify forget/purge anti-resurrection on Cursor item.
            from cloud_memory_hub.transport import RemoteConnection, send_pending

            conn = RemoteConnection(
                origin=config.public_origin,
                instance_id=event["instance_id"],
                device_id=dev_id,
                credential=token,
            )
            sent = await send_pending(conn, outbox, transport=ASGITransport(app))
            assert sent >= 6
            listed = await web.post(
                "/hub/v1/history/list",
                headers=headers,
                json={"scope_id": scope, "limit": 10, "offset": 0},
            )
            assert listed.status_code == 200
            target_item = next(
                i for i in listed.json()["items"] if "Cursor incremental turn 2" in i["content"]
            )
            preview = await web.post(
                PREVIEW,
                headers=admin,
                json={
                    "scope_id": scope,
                    "action": "purge",
                    "record_ids": [target_item["record_id"]],
                },
            )
            assert preview.status_code == 200
            purged = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": scope,
                    "action": "purge",
                    "record_ids": [target_item["record_id"]],
                    "expected_view": preview.json()["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert purged.status_code == 200
            assert (
                await read(web, headers, scope, "history", target_item["record_id"])
            ).status_code == 404

    asyncio.run(scenario())


def test_linux_systemd_user_service_and_intel_mac_boundary(tmp_path):
    home = tmp_path / "linux-home"
    home.mkdir(mode=0o700)
    event = {
        "instance_id": str(uuid4()),
        "device_id": str(uuid4()),
        "scope_id": str(uuid4()),
        "source_id": str(uuid4()),
    }
    cfg_file = _write_agent_config(
        tmp_path, event, "cmhdev_v1_" + event["device_id"] + "_" + "a" * 43
    )
    connector = tmp_path / "cloud-memory-connector"
    connector.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    connector.chmod(0o755)

    state = {"active": False, "installed_unit": None}

    def fake_run(cmd, **_kwargs):
        args = cmd[2:]
        if args == ["show-environment"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if args[0] == "show":
            if state["installed_unit"] is None:
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="LoadState=not-found\n", stderr=""
                )
            active = "active" if state["active"] else "inactive"
            sub = "running" if state["active"] else "dead"
            pid = "4242" if state["active"] else "0"
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=(
                    "LoadState=loaded\n"
                    f"ActiveState={active}\n"
                    f"SubState={sub}\n"
                    f"FragmentPath={state['installed_unit']}\n"
                    f"ExecStart={{ path={connector} ; argv[]={connector} watch }}\n"
                    f"MainPID={pid}\n"
                    "ExecMainStatus=0\n"
                ),
                stderr="",
            )
        if args[0] == "daemon-reload":
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if args[0] == "enable":
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if args[0] == "start":
            state["active"] = True
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if args[0] == "stop":
            state["active"] = False
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        if args[0] == "disable":
            state["installed_unit"] = None
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
        raise AssertionError(args)

    with (
        patch.object(client_service.sys, "platform", "linux"),
        patch.object(client_service, "_connector_path", return_value=connector),
        patch.object(client_service.subprocess, "run", side_effect=fake_run),
    ):
        installed = client_service.service_install(cfg_file, home=home)
        unit = Path(installed["plist_path"])
        assert unit.is_file() and (unit.stat().st_mode & 0o777) == 0o600
        assert "[Service]" in unit.read_text(encoding="utf-8")
        state["installed_unit"] = str(unit)
        started = client_service.service_start(cfg_file, home=home)
        assert started["running"] is True and started["pid"] == 4242
        stopped = client_service.service_stop(cfg_file, home=home)
        assert stopped["running"] is False
        removed = client_service.service_uninstall(cfg_file, home=home)
        assert removed["installed"] is False and not unit.exists()

    # Without user bus, raises service_session_unavailable cleanly.
    with (
        patch.object(client_service.sys, "platform", "linux"),
        patch.object(client_service, "_connector_path", return_value=connector),
        patch.object(
            client_service.subprocess,
            "run",
            return_value=subprocess.CompletedProcess([], 1, stdout="", stderr=""),
        ),
    ):
        with pytest.raises(ClientServiceError, match="service_session_unavailable"):
            client_service.service_status(cfg_file, home=home)

    # Intel Mac stays fail-closed for binary client while stdlib MCP paths work.
    with (
        patch.object(connect.sys, "platform", "darwin"),
        patch.object(connect.platform, "machine", return_value="x86_64"),
    ):
        assert connect.client_platform() is None
        assert connect.paths_for("cursor", home, {}) == (
            home / ".cursor/mcp.json",
            home / ".cursor/skills",
        )
        assert connect.paths_for("windsurf", home, {}) == (
            home / ".codeium/windsurf/mcp_config.json",
            home / ".codeium/windsurf/skills",
        )
    # Linux client platforms map x86_64/aarch64 accurately.
    with (
        patch.object(connect.sys, "platform", "linux"),
        patch.object(connect.platform, "machine", return_value="x86_64"),
    ):
        assert connect.client_platform() == ("linux", "amd64", "cloud-memory-hub-linux-client")
    with (
        patch.object(connect.sys, "platform", "linux"),
        patch.object(connect.platform, "machine", return_value="aarch64"),
    ):
        assert connect.client_platform() == ("linux", "arm64", "cloud-memory-hub-linux-client")
