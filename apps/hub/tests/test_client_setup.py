"""FR-02/03/06/07/12: pairing files, real authorization and retained local queues."""

import asyncio
import json
import os
import runpy
import shlex
import sqlite3
import stat
import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import test_transport
from cloud_memory_hub import client_setup
from cloud_memory_hub.agent_config import AgentSettings
from cloud_memory_hub.client_setup import (
    ClientSetupError,
    PairingBundle,
    client_status,
    import_pairing,
    install_automation,
)
from cloud_memory_hub.transport import TransportError
from test_agent_access import read_grants
from test_read_transport import json_response
from test_transport import bind_live, connection_data, queue_for

live_hub = test_transport.live_hub


@pytest.mark.parametrize("entrypoint", ["setup_cli", "agent_cli", "connector"])
def test_client_entrypoint_starts_without_posix_only_modules(entrypoint, tmp_path):
    script = """\
import sys
from importlib import import_module

sys.modules['fcntl'] = None
sys.modules['pwd'] = None
entrypoint = sys.argv[1]
sys.argv = [entrypoint, '--help']
raise SystemExit(import_module('cloud_memory_hub.' + entrypoint).main())
"""
    completed = subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-c", script, entrypoint],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,
        timeout=15,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "--help" in completed.stdout


def test_automation_help_is_utf8_with_a_legacy_pipe(tmp_path):
    completed = subprocess.run(
        [sys.executable, "-m", "cloud_memory_hub.setup_cli", "automation", "--help"],
        env={**os.environ, "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"},
        cwd=tmp_path,
        capture_output=True,
        timeout=15,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr.decode("utf-8", errors="replace")
    assert "复用已有配对" in completed.stdout.decode("utf-8")


def pairing(tmp_path, **overrides):
    raw = {
        **connection_data(),
        "kind": "cloud-memory-hub-pairing",
        "source_id": str(uuid4()),
        "scope_id": str(uuid4()),
        **overrides,
    }
    path = tmp_path / "pairing.json"
    path.write_text(json.dumps(raw))
    path.chmod(0o644)
    return path, raw


def authorized(raw, *, fail=None):
    def handle(request):
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer " + raw["credential"]
        if fail:
            return httpx.Response(fail)
        if request.url.path.endswith("/session"):
            return json_response(
                {
                    "protocol_version": 1,
                    "instance_id": raw["instance_id"],
                    "features": ["device_identity", "event_upload", "source_preflight"],
                    "device": {
                        "device_id": raw["device_id"],
                        "status": "active",
                        "grants": [
                            {
                                "scope_id": raw["scope_id"],
                                "permissions": ["events:write", "memory:read", "history:read"],
                            }
                        ],
                    },
                }
            )
        return json_response(
            {
                "protocol_version": 1,
                **{key: raw[key] for key in ("instance_id", "device_id", "source_id", "scope_id")},
                "allowed": True,
            }
        )

    return httpx.MockTransport(handle)


def install(tmp_path):
    path, raw = pairing(tmp_path)
    result = asyncio.run(
        import_pairing(path, client_root=tmp_path / "clients", transport=authorized(raw))
    )
    return path, raw, Path(result["config_file"])


def test_import_checks_remote_and_tightens_download_and_configs(tmp_path):
    path, raw, config = install(tmp_path)
    assert path.stat().st_mode & 0o777 == 0o600
    settings = AgentSettings.from_file(config)
    assert settings.scope_id == raw["scope_id"]
    assert settings.open().outbox.status()["queued"] == 0
    assert config.stat().st_mode & 0o777 == 0o600
    assert config.parent.stat().st_mode & 0o777 == 0o700
    assert settings.connection_file.stat().st_mode & 0o777 == 0o600
    assert raw["credential"] not in config.read_text()
    assert str(config.parent) not in path.read_text()
    assert not list(config.parent.parent.glob(".pairing-*"))


def test_import_flushes_the_new_queue_and_closes_its_connections(tmp_path, monkeypatch):
    open_database, flush = sqlite3.connect, os.fsync
    connections = []

    def track_database(*args, **kwargs):
        connection = open_database(*args, **kwargs)
        connections.append(connection)
        return connection

    def flush_writable_file(descriptor):
        if stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.write(descriptor, b"")
        flush(descriptor)

    monkeypatch.setattr(sqlite3, "connect", track_database)
    monkeypatch.setattr(os, "fsync", flush_writable_file)
    _, _, config = install(tmp_path)
    assert config.is_file()
    assert connections
    for connection in connections:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            connection.execute("SELECT 1")


def test_windows_codex_reuses_the_host_shell_and_updates_owned_hooks(monkeypatch):
    monkeypatch.setattr(client_setup, "os", SimpleNamespace(name="nt"))
    argv = [
        r"C:\个人资料\O'Neil\cloud-memory-agent.exe",
        "--config-file",
        r"C:\个人资料\agent.json",
        "codex-hook",
        "--device",
    ]
    fallback = client_setup._hook_invocation(argv)
    fresh = json.loads(client_setup._replace_device_hook(None, "codex", argv, None))["hooks"]
    for event in ("UserPromptSubmit", "Stop"):
        handler = fresh[event][0]["hooks"][0]
        assert handler["command"] == fallback
        assert handler["timeout"] == 55
        assert r"& 'C:\个人资料\O''Neil\cloud-memory-agent.exe'" in handler["commandWindows"]
        assert "ReadToEnd" not in handler["commandWindows"]

    other = {"type": "command", "command": "echo independent", "timeout": 9}
    old = {"type": "command", "command": fallback, "timeout": 12}
    custom = {**old, "commandWindows": "echo custom", "timeout": 17}
    original = json.dumps(
        {"hooks": {"UserPromptSubmit": [{"hooks": [old, other]}], "Stop": [{"hooks": [custom]}]}}
    ).encode()
    assert client_setup._replace_device_hook(original, "codex", argv, None) == original

    upgraded = client_setup._replace_device_hook(original, "codex", argv, argv)
    handlers = json.loads(upgraded)["hooks"]
    assert handlers["UserPromptSubmit"][0]["hooks"] == [
        fresh["UserPromptSubmit"][0]["hooks"][0],
        other,
    ]
    assert handlers["Stop"][0]["hooks"] == [custom]
    assert client_setup._replace_device_hook(upgraded, "codex", argv, argv) == upgraded


def test_repeat_import_keeps_pending_event_and_original_binding(tmp_path):
    path, raw, config = install(tmp_path)
    settings = AgentSettings.from_file(config)
    service = settings.open()
    _, event = queue_for(tmp_path / "synthetic", service.connection)
    event.update(source_id=raw["source_id"], scope_id=raw["scope_id"])
    service.outbox.enqueue(event)
    before = settings.state_dir.joinpath("outbox.sqlite3").read_bytes()
    result = asyncio.run(
        import_pairing(path, client_root=config.parent.parent, transport=authorized(raw))
    )
    assert result["status"] == "already_installed"
    assert settings.state_dir.joinpath("outbox.sqlite3").read_bytes() == before
    assert settings.open().outbox.status()["queued"] == 1
    raw["network_mode"] = "environment"
    path.write_text(json.dumps(raw))
    changed = asyncio.run(
        import_pairing(path, client_root=config.parent.parent, transport=authorized(raw))
    )
    assert changed["connection_updated"] is True
    assert settings.open().connection.network_mode == "environment"
    assert settings.state_dir.joinpath("outbox.sqlite3").read_bytes() == before
    raw["source_id"] = str(uuid4())
    path.write_text(json.dumps(raw))
    with pytest.raises(ClientSetupError, match="existing_client_binding_conflict"):
        asyncio.run(
            import_pairing(path, client_root=config.parent.parent, transport=authorized(raw))
        )
    assert settings.state_dir.joinpath("outbox.sqlite3").read_bytes() == before


@pytest.mark.parametrize(
    "agent, relative", [("claude", ".claude/settings.local.json"), ("codex", ".codex/hooks.json")]
)
def test_automation_merges_only_the_bound_project_and_keeps_the_queue(
    tmp_path, monkeypatch, agent, relative
):
    import cloud_memory_hub.client_setup as setup

    _, raw, config = install(tmp_path)
    workspace = tmp_path / "project with spaces"
    target = workspace / relative
    target.parent.mkdir(parents=True)
    foreign = {"hooks": [{"type": "command", "command": "printf synthetic"}]}
    target.write_text(json.dumps({"hooks": {"Stop": [foreign]}}))
    executable = tmp_path / "cloud-memory-agent"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    service = AgentSettings.from_file(config).open()
    _, event = queue_for(tmp_path / "synthetic", service.connection)
    event.update(source_id=raw["source_id"], scope_id=raw["scope_id"])
    service.outbox.enqueue(event)
    calls = []
    monkeypatch.setattr(setup.sys, "platform", "darwin")
    monkeypatch.setattr(setup, "service_install", lambda config, **_: calls.append(config))
    monkeypatch.setattr(
        setup,
        "service_start",
        lambda *_args, **_: {"loaded": True, "running": True, "state": "running"},
    )
    kwargs = {"agent": agent, "workspace": workspace, "home": tmp_path, "executable": executable}
    assert install_automation(config, **kwargs) == {
        "status": "configured",
        "background_delivery": "running",
    }
    first = target.read_text()
    assert raw["credential"] not in first
    hooks = json.loads(first)["hooks"]
    assert hooks["Stop"][0] == foreign
    for event in ("UserPromptSubmit", "Stop"):
        assert shlex.split(hooks[event][-1]["hooks"][0]["command"]) == [
            str(executable),
            "--config-file",
            str(config),
            f"{agent}-hook",
            "--workspace",
            str(workspace),
        ]
    assert install_automation(config, **kwargs)["status"] == "configured"
    assert target.read_text() == first
    assert calls == [config, config]
    assert service.outbox.status()["queued"] == 1

    other = tmp_path / "other project"
    other.mkdir()
    with pytest.raises(ClientSetupError, match="automation_configuration_conflict"):
        install_automation(config, **{**kwargs, "workspace": other})
    assert not (other / relative).exists()
    concurrent = '{"hooks":{"Stop":[]},"other":true}'
    target.write_text(concurrent)
    with pytest.raises(ClientSetupError, match="managed_configuration_conflict"):
        install_automation(config, **kwargs)
    assert target.read_text() == concurrent


def test_dsh_automation_records_an_exact_workspace_binding(tmp_path, monkeypatch):
    import cloud_memory_hub.client_setup as setup

    _, raw, config = install(tmp_path)
    workspace = tmp_path / "dsh project"
    workspace.mkdir()
    executable = tmp_path / "cloud-memory-agent"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setattr(setup.sys, "platform", "linux")
    kwargs = {"agent": "dsh", "workspace": workspace, "home": tmp_path, "executable": executable}
    assert install_automation(config, **kwargs)["status"] == "configured"
    target = tmp_path / setup.DSH_BINDINGS
    first = target.read_text()
    assert raw["credential"] not in first
    assert json.loads(first) == {
        "schema_version": 1,
        "bindings": [
            {
                "workspace": str(workspace),
                "command": [
                    str(executable),
                    "--config-file",
                    str(config),
                    "dsh-hook",
                    "--workspace",
                    str(workspace),
                ],
            }
        ],
    }
    assert install_automation(config, **kwargs)["status"] == "configured"
    assert target.read_text() == first
    assert not (workspace / ".claude").exists() and not (workspace / ".codex").exists()


def test_opencode_installs_an_exact_project_plugin_and_preserves_other_files(tmp_path, monkeypatch):
    import cloud_memory_hub.client_setup as setup

    _, raw, config = install(tmp_path)
    workspace = tmp_path / "OpenCode project"
    target = workspace / ".opencode/plugins/cloud-memory-hub.js"
    target.parent.mkdir(parents=True)
    other_plugin = target.with_name("editor.js")
    other_plugin.write_text("export default { id: 'synthetic-editor' };\n")
    executable = tmp_path / "cloud-memory-agent"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setattr(setup.sys, "platform", "linux")
    kwargs = {
        "agent": "opencode",
        "workspace": workspace,
        "home": tmp_path,
        "executable": executable,
    }
    original = "export default { id: 'synthetic-conflict' };\n"
    target.write_text(original)
    with pytest.raises(ClientSetupError, match="automation_configuration_conflict"):
        install_automation(config, **kwargs)
    assert target.read_text() == original

    target.unlink()
    assert install_automation(config, **kwargs)["status"] == "configured"
    plugin = target.read_text()
    assert raw["credential"] not in plugin
    assert str(workspace) in plugin and '"opencode-hook"' in plugin
    assert install_automation(config, **kwargs)["status"] == "configured"
    assert target.read_text() == plugin
    assert "synthetic-editor" in other_plugin.read_text()


def test_hermes_installs_opt_in_hooks_and_forwards_only_bound_cli_turns(tmp_path, monkeypatch):
    import cloud_memory_hub.client_setup as setup

    _, raw, config = install(tmp_path)
    workspace = tmp_path / "Hermes project"
    workspace.mkdir()
    profile = tmp_path / "hermes-profile"
    profile.mkdir()
    preferences = profile / "config.yaml"
    preferences.write_text("memory:\n  provider: synthetic\n")
    executable = tmp_path / "cloud-memory-agent"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setenv("HERMES_HOME", str(profile))
    monkeypatch.setattr(setup.sys, "platform", "linux")
    kwargs = {"agent": "hermes", "workspace": workspace, "home": tmp_path, "executable": executable}
    plugin = profile / "plugins/cloud-memory-hub"
    assert (
        install_automation(config, **kwargs)["enable_command"]
        == "hermes plugins enable cloud-memory-hub"
    )
    bindings = plugin / "bindings.json"
    saved = bindings.read_bytes()
    assert not bindings.stat().st_mode & 0o077
    assert raw["credential"].encode() not in saved
    assert install_automation(config, **kwargs)["status"] == "configured"
    assert bindings.read_bytes() == saved
    assert preferences.read_text() == "memory:\n  provider: synthetic\n"

    callbacks = {}
    active = {
        "surface": "cli",
        "cwd": str(workspace),
        "delegated_child": False,
        "fork_origin": "",
        "turn_origin": None,
    }
    context = SimpleNamespace(
        register_hook=callbacks.__setitem__,
        session_surface=lambda: active["surface"],
        session_cwd=lambda: active["cwd"],
        in_delegated_child=lambda *, include_subprocesses: active["delegated_child"],
        fork_origin=lambda: active["fork_origin"],
        turn_origin=lambda: active["turn_origin"],
    )
    captured = []
    monkeypatch.setenv("PYTHONPATH", str(profile / "host-site-packages"))
    monkeypatch.setenv("PYTHONHOME", str(profile / "host-python"))
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.test")

    def runner(argv, *, input, cwd, **_options):
        assert argv == json.loads(saved)["bindings"][0]["command"]
        assert cwd == workspace
        environment = _options.get("env", os.environ)
        assert environment.get("PYTHONPATH") is None
        assert environment.get("PYTHONHOME") is None
        assert environment["HTTPS_PROXY"] == "http://proxy.example.test"
        captured.append(json.loads(input))
        return SimpleNamespace(
            returncode=0,
            stdout=b'{"hookSpecificOutput":{"additionalContext":"Synthetic context"}}',
        )

    monkeypatch.setattr(subprocess, "run", runner)
    runpy.run_path(plugin / "__init__.py")["register"](context)
    event = {
        "session_id": "synthetic-hermes-session",
        "turn_id": "synthetic-hermes-turn",
        "user_message": "Current visible question",
        "assistant_response": "Final visible answer",
        "conversation_history": ["Prior unrelated text"],
    }
    assert callbacks["pre_llm_call"](**event) == {"context": "Synthetic context"}
    callbacks["post_llm_call"](**event)
    assert [row["hook_event_name"] for row in captured] == ["UserPromptSubmit", "Stop"]
    assert captured[0]["prompt"] == event["user_message"]
    assert captured[1]["last_assistant_message"] == event["assistant_response"]
    assert "Prior unrelated text" not in json.dumps(captured)
    # A child or detached fork can report exactly the same CLI surface and cwd.
    for key, blocked in (
        ("delegated_child", True),
        ("fork_origin", "background_review"),
        ("turn_origin", "delegation_result"),
    ):
        previous = active[key]
        active[key] = blocked
        assert callbacks["pre_llm_call"](**event) is None
        assert callbacks["post_llm_call"](**event) is None
        active[key] = previous
    active["surface"] = "telegram"
    assert callbacks["pre_llm_call"](**event) is None
    active.update(surface="cli", cwd=str(tmp_path))
    assert callbacks["post_llm_call"](**event) is None
    assert len(captured) == 2


def test_hermes_retries_preserve_other_projects_in_the_same_profile(tmp_path, monkeypatch):
    import cloud_memory_hub.client_setup as setup

    profile = tmp_path / "hermes-profile"
    plugin = profile / "plugins/cloud-memory-hub"
    executable = tmp_path / "cloud-memory-agent"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setenv("HERMES_HOME", str(profile))
    monkeypatch.setattr(setup.sys, "platform", "linux")

    projects = [tmp_path / name for name in ("first", "second")]
    configurations = []
    for project in projects:
        project.mkdir()
        _, _, config = install(project)
        configurations.append(config)

    def configure(config, project):
        return install_automation(
            config, agent="hermes", workspace=project, home=tmp_path, executable=executable
        )

    assert configure(configurations[0], projects[0])["status"] == "configured"
    assert configure(configurations[1], projects[1])["status"] == "configured"
    registry = plugin / "bindings.json"
    original = registry.read_bytes()
    assert {row["workspace"]: row["command"][2] for row in json.loads(original)["bindings"]} == {
        str(project): str(config) for config, project in zip(configurations, projects, strict=True)
    }

    assert configure(configurations[0], projects[0])["status"] == "configured"
    with pytest.raises(ClientSetupError, match="automation_configuration_conflict"):
        configure(configurations[0], projects[1])
    assert registry.read_bytes() == original

    with setup.exclusive_lock(plugin):
        with pytest.raises(ClientSetupError, match="installation_busy"):
            configure(configurations[1], projects[1])
    assert registry.read_bytes() == original


@pytest.mark.parametrize("agent_name", ["antigravity", "t3-code"])
def test_antigravity_automation_merges_hooks_json_preserving_other_hooks(
    tmp_path, monkeypatch, agent_name
):
    import cloud_memory_hub.client_setup as setup

    _, raw, config = install(tmp_path)
    workspace = tmp_path / "t3 project"
    target = workspace / ".agents/hooks.json"
    target.parent.mkdir(parents=True)
    foreign = {
        "lint-checker": {"PostToolUse": [{"matcher": "run_command", "hooks": [{"command": "ls"}]}]}
    }
    target.write_text(json.dumps(foreign))
    executable = tmp_path / "cloud-memory-agent"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setattr(setup.sys, "platform", "linux")
    kwargs = {
        "agent": agent_name,
        "workspace": workspace,
        "home": tmp_path,
        "executable": executable,
    }
    assert install_automation(config, **kwargs) == {
        "status": "configured",
        "background_delivery": "unavailable",
    }
    first = target.read_text()
    assert raw["credential"] not in first
    document = json.loads(first)
    assert document["lint-checker"] == foreign["lint-checker"]
    cmh_hook = document["cloud-memory-hub"]
    for event in ("PreInvocation", "Stop"):
        assert len(cmh_hook[event]) == 1
        assert cmh_hook[event][0]["type"] == "command"
        assert shlex.split(cmh_hook[event][0]["command"]) == [
            str(executable),
            "--config-file",
            str(config),
            "antigravity-hook",
            "--workspace",
            str(workspace),
        ]
    assert install_automation(config, **kwargs)["status"] == "configured"
    assert target.read_text() == first

    other = tmp_path / "other t3 project"
    other.mkdir()
    with pytest.raises(ClientSetupError, match="automation_configuration_conflict"):
        install_automation(config, **{**kwargs, "workspace": other})
    assert not (other / ".agents/hooks.json").exists()


@pytest.mark.parametrize(
    "status,code,retryable",
    [
        (401, "device_authentication_required", False),
        (503, "remote_temporarily_unavailable", True),
        (302, "remote_protocol_invalid", False),
    ],
)
def test_failed_authorization_leaves_no_installed_configuration(tmp_path, status, code, retryable):
    path, raw = pairing(tmp_path)
    with pytest.raises(TransportError, match=code) as raised:
        asyncio.run(
            import_pairing(
                path, client_root=tmp_path / "clients", transport=authorized(raw, fail=status)
            )
        )
    assert raised.value.retryable is retryable
    assert not (tmp_path / "clients").exists()


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", True),
        ("schema_version", 2),
        ("kind", "foreign"),
        ("origin", "http://public.example.test"),
        ("scope_id", "wrong"),
        ("source_id", "wrong"),
        ("connection_file", "/tmp/foreign"),
        ("credential", "malformed-synthetic-device-value"),
    ],
)
def test_download_contract_rejects_unsafe_fields_without_echo(tmp_path, field, value):
    path, raw = pairing(tmp_path, **{field: value})
    with pytest.raises(ClientSetupError, match="pairing_file_invalid") as raised:
        PairingBundle.from_download(path)
    assert raw["credential"] not in str(raised.value)


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "fifo", "large"])
def test_download_rejects_unsafe_files(tmp_path, kind):
    source, _ = pairing(tmp_path)
    path = tmp_path / "unsafe"
    if kind == "symlink":
        path.symlink_to(source)
    elif kind == "hardlink":
        os.link(source, path)
    elif kind == "fifo":
        os.mkfifo(path)
    else:
        path.write_bytes(b" " * 4097)
    with pytest.raises(ClientSetupError, match="pairing_file_invalid"):
        PairingBundle.from_download(path)


def test_local_failure_publishes_no_partial_client(tmp_path, monkeypatch):
    import cloud_memory_hub.client_setup as setup

    path, raw = pairing(tmp_path)
    root = tmp_path / "clients"

    def failed(*args, **kwargs):
        raise OSError("synthetic disk full")

    monkeypatch.setattr(setup.LocalOutbox, "initialize", failed)
    with pytest.raises(OSError):
        asyncio.run(import_pairing(path, client_root=root, transport=authorized(raw)))
    assert not list(root.iterdir())


def test_empty_queue_status_performs_explicit_remote_check(tmp_path):
    _, raw, config = install(tmp_path)
    local = asyncio.run(client_status(config))
    assert local["queue"]["queued"] == 0
    assert local["remote"]["status"] == "not_checked"
    remote = asyncio.run(
        client_status(config, check_remote=True, transport=authorized(raw, fail=401))
    )
    assert remote["remote"] == {
        "status": "unavailable",
        "error": "device_authentication_required",
        "retryable": False,
    }
    assert raw["credential"] not in json.dumps(remote)


@pytest.mark.parametrize("change", ["instance", "read_grant", "source", "scope"])
def test_probe_rejects_mismatched_authority_before_install(tmp_path, change):
    path, raw = pairing(tmp_path)
    original = authorized(raw)

    def handle(request):
        response = original.handler(request)
        body = json.loads(response.stream.data)
        if change == "instance":
            body["instance_id"] = str(uuid4())
        elif change == "read_grant" and "device" in body:
            body["device"]["grants"][0]["permissions"] = ["events:write"]
        elif change in {"source", "scope"} and "allowed" in body:
            body[change + "_id"] = str(uuid4())
        return json_response(body)

    with pytest.raises(TransportError):
        asyncio.run(
            import_pairing(
                path, client_root=tmp_path / "clients", transport=httpx.MockTransport(handle)
            )
        )
    assert not (tmp_path / "clients").exists()


@pytest.mark.parametrize("format_name", ["json", "codex", "antigravity"])
def test_cli_mcp_configuration_contains_paths_without_credentials(
    tmp_path, monkeypatch, capsys, format_name
):
    import cloud_memory_hub.setup_cli as cli

    _, raw, config = install(tmp_path)
    commands = tmp_path / "installed/bin"
    commands.mkdir(parents=True)
    executable = commands / "cloud-memory-mcp"
    executable.write_text("#!/bin/sh\nexit 0\n")
    executable.chmod(0o700)
    monkeypatch.setattr(cli.sys, "executable", str(commands / "python"))
    monkeypatch.setattr(
        cli.sys,
        "argv",
        ["cloud-memory-setup", "mcp-config", "--config-file", str(config), "--format", format_name],
    )
    previous_umask = os.umask(0o077)
    try:
        assert cli.main() == 0
    finally:
        os.umask(previous_umask)
    output = capsys.readouterr()
    parsed = tomllib.loads(output.out) if format_name == "codex" else json.loads(output.out)
    server = parsed["mcp_servers" if format_name == "codex" else "mcpServers"]["cloud-memory-hub"]
    assert server == {"command": str(executable), "args": ["--config-file", str(config)]}
    assert raw["credential"] not in output.out + output.err


def test_cli_repository_key_emits_register_url_without_credentials(tmp_path, monkeypatch, capsys):
    import cloud_memory_hub.setup_cli as cli

    _, raw, config = install(tmp_path)
    expected_key = "a" * 64
    monkeypatch.setattr(cli, "workspace_fingerprint", lambda _workspace: expected_key)
    monkeypatch.setattr(
        cli.sys,
        "argv",
        [
            "cloud-memory-setup",
            "repository-key",
            "--workspace",
            str(tmp_path),
            "--config-file",
            str(config),
        ],
    )
    previous_umask = os.umask(0o077)
    try:
        assert cli.main() == 0
    finally:
        os.umask(previous_umask)
    output = capsys.readouterr()
    parsed = json.loads(output.out)
    assert parsed["repository_key"] == expected_key
    assert parsed["register_url"] == (
        f"{raw['origin'].rstrip('/')}/hub?view=devices&repository_key={expected_key}"
    )
    assert raw["credential"] not in output.out + output.err


def test_live_pairing_accepts_granted_project_and_observes_revocation(live_hub, tmp_path):
    config, _, _ = live_hub

    async def scenario():
        connection, admin, _, event = await bind_live(config)
        async with httpx.AsyncClient(base_url=config.public_origin, trust_env=False) as client:
            await read_grants(client, admin, connection.device_id, event["scope_id"])
            path, raw = pairing(
                tmp_path,
                **connection.model_dump(mode="json"),
                source_id=event["source_id"],
                scope_id=event["scope_id"],
            )
            raw["credential"] = connection.credential.get_secret_value()
            path.write_text(json.dumps(raw))
            installed = await import_pairing(path, client_root=tmp_path / "clients")
            location = Path(installed["config_file"])
            assert (await client_status(location, check_remote=True))["remote"][
                "status"
            ] == "authorized"
            revoked = await client.post(
                f"/hub/v1/devices/{connection.device_id}/revoke",
                headers=admin,
                json={"expected_revision": 3},
            )
            assert revoked.status_code == 200
            assert (await client_status(location, check_remote=True))["remote"][
                "error"
            ] == "device_authentication_required"
            with pytest.raises(TransportError, match="device_authentication_required"):
                await import_pairing(path, client_root=tmp_path / "second")

    asyncio.run(scenario())
