"""FR-02/03/07/12: import a downloaded pairing into a private, independent client."""

import base64
import hashlib
import json
import os
import shlex
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from cloud_memory_hub.agent_config import AgentSettings
from cloud_memory_hub.client_files import read_private_client_file
from cloud_memory_hub.client_processing import read_processing_sample
from cloud_memory_hub.client_routing import report_activity, request_routes, route_file, save_routes
from cloud_memory_hub.client_service import ClientServiceError, service_install, service_start
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.local_outbox import LocalOutbox
from cloud_memory_hub.onboarding.connect import (
    DSH_BUNDLE,
    DSH_SERVER,
    ConnectError,
    Installation,
    agent_environment,
    atomic_write,
    automation_workspace,
    checked_path,
    ensure_dir,
    exclusive_lock,
    json_bytes,
    json_config,
    paths_for,
    read_file,
    register_dsh_plugin,
    secure,
    stable_automation_python,
)
from cloud_memory_hub.privacy import CredentialFilter, PrivacyError, parse_json
from cloud_memory_hub.remote_access import ScopeGrant
from cloud_memory_hub.transport import RemoteConnection, TransportError, verify_connection
from cloud_memory_hub.workbuddy_plugin import apply_plugin as apply_workbuddy_plugin
from cloud_memory_hub.workbuddy_plugin import hook_target as workbuddy_hook_target


class ClientSetupError(ValueError):
    """Fixed, safe error codes for local installation failures."""


class PairingBundle(RemoteConnection):
    schema_version: Literal[1]
    kind: Literal["cloud-memory-hub-pairing"]
    source_id: str = Field(strict=True)
    scope_id: str = Field(strict=True)
    automation_mode: Literal["device"] | None = None

    @model_validator(mode="after")
    def binding(self):
        canonical_uuid(self.source_id)
        ScopeGrant.valid_scope(self.scope_id)
        return self

    def connection(self):
        return RemoteConnection.model_validate(
            self.model_dump(exclude={"kind", "source_id", "scope_id", "automation_mode"})
        )

    @classmethod
    def from_download(cls, path):
        try:
            if os.name == "nt":
                path = checked_path(path)
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 4096:
                    raise ValueError
                secure(path)
                return cls.model_validate(parse_json(read_private_client_file(path)))
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()
                    or info.st_nlink != 1
                    or info.st_size > 4096
                ):
                    raise ValueError
                # Browser downloads may start at 0644; tighten this verified inode only.
                os.fchmod(stream.fileno(), 0o600)
                raw = stream.read(4097)
            if len(raw) > 4096:
                raise ValueError
            return cls.model_validate(parse_json(raw))
        except (OSError, ValueError, TypeError, PrivacyError, ConnectError):
            raise ClientSetupError("pairing_file_invalid") from None


def default_client_root():
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CloudMemoryHub" / "clients"
    if os.name == "nt":
        return (
            Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
            / "CloudMemoryHub/clients"
        )
    return Path.home() / ".local" / "share" / "cloud-memory-hub" / "clients"


def _private_directory(path):
    if os.name == "nt":
        try:
            ensure_dir(path, private=True)
        except ConnectError:
            raise ClientSetupError("client_directory_unsafe") from None
        return
    # Reject redirection through existing symlinks, including an optional caller root.
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ClientSetupError("client_directory_unsafe")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ClientSetupError("client_directory_unsafe")


def _write_json(path, value):
    if os.name == "nt":
        if path.exists():
            raise ClientSetupError("existing_client_binding_conflict")
        atomic_write(path, json_bytes(value))
        return
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _sync_directory(path):
    if os.name == "nt":
        return
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _existing_client(target, bundle):
    _private_directory(target)
    settings = AgentSettings.from_file(target / "agent.json")
    if (
        settings.connection_file != target / "connection.json"
        or settings.state_dir != target / "state"
        or settings.scope_id != bundle.scope_id
        or settings.source_id != bundle.source_id
    ):
        raise ClientSetupError("existing_client_binding_conflict")
    existing = RemoteConnection.from_file(settings.connection_file)
    connection = bundle.connection()
    if existing.model_copy(update={"network_mode": connection.network_mode}) != connection:
        raise ClientSetupError("existing_client_binding_conflict")
    settings.open()  # Validate the retained queue; never reinitialize it.
    if (
        "network_mode" not in bundle.model_fields_set
        or existing.network_mode == connection.network_mode
    ):
        return False
    try:
        with exclusive_lock(target.parent):
            raw = read_file(settings.connection_file, private=True)
            if raw is None or RemoteConnection.model_validate(parse_json(raw)) != existing:
                raise ClientSetupError("existing_client_binding_conflict")
            updated = parse_json(raw)
            updated["network_mode"] = connection.network_mode
            if read_file(settings.connection_file, private=True) != raw:
                raise ClientSetupError("existing_client_binding_conflict")
            atomic_write(settings.connection_file, json_bytes(updated))
    except ConnectError as error:
        raise ClientSetupError(str(error)) from None
    return True


async def import_pairing(path, *, client_root=None, transport=None):
    bundle = PairingBundle.from_download(path)
    return await import_bundle(bundle, client_root=client_root, transport=transport)


async def import_bundle(bundle, *, client_root=None, transport=None):
    connection = bundle.connection()
    root = (client_root or default_client_root()).absolute()
    target = root / f"{bundle.instance_id}-{bundle.device_id}"
    await verify_connection(
        connection, scope_id=bundle.scope_id, source_id=bundle.source_id, transport=transport
    )
    _private_directory(root)
    if target.exists() or target.is_symlink():
        changed = _existing_client(target, bundle)
        result = {"status": "already_installed", "config_file": str(target / "agent.json")}
        if changed:
            result["connection_updated"] = True
        return result
    stage = Path(tempfile.mkdtemp(prefix=".pairing-", dir=root))
    try:
        if os.name == "nt":
            secure(stage)
        raw_connection = connection.model_dump(mode="json")
        raw_connection["credential"] = connection.credential.get_secret_value()
        _write_json(stage / "connection.json", raw_connection)
        _write_json(
            stage / "agent.json",
            {
                "schema_version": 1,
                "connection_file": str(target / "connection.json"),
                "state_dir": str(target / "state"),
                "scope_id": bundle.scope_id,
                "source_id": bundle.source_id,
            },
        )
        LocalOutbox.initialize(
            stage / "state" / "outbox.sqlite3",
            instance_id=bundle.instance_id,
            device_id=bundle.device_id,
            privacy=CredentialFilter((connection.credential.get_secret_value(),)),
        )
        with (stage / "state" / "outbox.sqlite3").open("r+b") as stream:
            os.fsync(stream.fileno())
        _sync_directory(stage / "state")
        _sync_directory(stage)
        # No replacement of an existing installation, including a concurrent import.
        if target.exists() or target.is_symlink():
            raise ClientSetupError("existing_client_binding_conflict")
        stage.rename(target)
        _sync_directory(root)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return {"status": "installed", "config_file": str(target / "agent.json")}


_HOOK_TARGETS = {
    "claude": ".claude/settings.local.json",
    "codex": ".codex/hooks.json",
    "antigravity": ".agents/hooks.json",
    "opencode": ".opencode/plugins/cloud-memory-hub.js",
    "cursor": ".cursor/hooks.json",
    "windsurf": ".windsurf/hooks.json",
}
_AGENT_ALIASES = {"t3-code": "antigravity"}
_ANTIGRAVITY_DEVICE_GROUP = "cloud-memory-hub-device"
DEVICE_AGENTS = {
    "claude": "claude-code",
    "codex": "codex",
    "opencode": "opencode",
    "hermes": "hermes",
    "workbuddy": "workbuddy",
    "antigravity": "antigravity",
    "dsh": "deepseek-harness",
    "cursor": "cursor",
    "windsurf": "windsurf",
}
# DeepSeek Harness has no shell hooks. packages/dsh-plugin reads this home-relative
# binding list and forwards its turn events to the same `dsh-hook` command.
DSH_BINDINGS = ".cloud-memory-hub/dsh-capture.json"
HERMES_PLUGIN = "cloud-memory-hub"
HERMES_MANIFEST = b"""name: cloud-memory-hub
version: '1.0'
description: Share visible turns in explicitly bound Cloud Memory Hub projects.
provides_hooks:
  - pre_llm_call
  - post_llm_call
"""
# SHA-256 of the owned v0.1.22 plugin, used to preserve unrelated edits on upgrade.
_PRIOR_HERMES_PLUGIN = (
    "6eb48fb3cb751bd08baf412d2d45e8b73d64acb48ad723674be34a5045542cee"  # pragma: allowlist secret
)
_WINDOWS_HOOK_MARKER = "# Cloud Memory Hub user hook\r\n"
_POWERSHELL_HOOK = "powershell.exe -NoProfile -NonInteractive -EncodedCommand "
_WINDOWS_UTF8_ENV = "$env:PYTHONUTF8 = '1'; $env:PYTHONIOENCODING = 'utf-8'; "
_DEFAULT_HOOK_TIMEOUT = 12
_WINDOWS_CODEX_HOOK_TIMEOUT = 55


def _managed_hook_command(value):
    if type(value) is not str:
        return False
    if value.startswith(_POWERSHELL_HOOK) and len(value) <= 32768:
        try:
            encoded = value.removeprefix(_POWERSHELL_HOOK)
            return (
                base64.b64decode(encoded, validate=True)
                .decode("utf-16-le")
                .startswith(_WINDOWS_HOOK_MARKER)
            )
        except (ValueError, UnicodeError):
            return False
    try:
        parts = shlex.split(value)
    except ValueError:
        return False
    return bool(
        parts
        and Path(parts[0]).name == "cloud-memory-agent"
        and "--config-file" in parts
        and {
            "claude-hook",
            "codex-hook",
            "antigravity-hook",
            "workbuddy-hook",
            "cursor-hook",
            "windsurf-hook",
        }.intersection(parts)
    )


def _opencode_plugin(raw, project, argv):
    binding = json.dumps(
        {"workspace": str(project) if project is not None else None, "argv": argv},
        ensure_ascii=True,
    )
    plugin = Path(__file__).with_name("opencode_plugin.js").read_bytes()
    if project is None:
        plugin = plugin.replace(
            b'id: "cloud-memory-hub.automation",', b'id: "cloud-memory-hub.device-automation",', 1
        )
    proposed = f"const binding = {binding};\n".encode() + plugin
    if raw is not None and raw != proposed:
        raise ClientSetupError("automation_configuration_conflict")
    return proposed


def _merge_antigravity_hooks(raw, command, *, group_name="cloud-memory-hub"):
    document = json_config(raw)
    for hook_name, spec in document.items():
        if not isinstance(spec, dict):
            raise ClientSetupError("automation_configuration_conflict")
        for event in ("SessionStart", "PreInvocation", "PostInvocation", "Stop"):
            handlers = spec.get(event)
            if handlers is None:
                continue
            if not isinstance(handlers, list):
                raise ClientSetupError("automation_configuration_conflict")
            for handler in handlers:
                if not isinstance(handler, dict):
                    raise ClientSetupError("automation_configuration_conflict")
                value = handler.get("command")
                if _managed_hook_command(value) and (
                    hook_name != group_name
                    or event not in {"PreInvocation", "Stop"}
                    or value != command
                    or handler.get("type", "command") != "command"
                ):
                    raise ClientSetupError("automation_configuration_conflict")
    entry = document.get(group_name)
    if entry is None:
        entry = {}
        document[group_name] = entry
    changed = False
    for event in ("PreInvocation", "Stop"):
        handlers = entry.setdefault(event, [])
        if not isinstance(handlers, list):
            raise ClientSetupError("automation_configuration_conflict")
        matching = sum(
            1
            for handler in handlers
            if isinstance(handler, dict)
            and handler.get("command") == command
            and handler.get("type", "command") == "command"
        )
        if matching > 1:
            raise ClientSetupError("automation_configuration_conflict")
        if not matching:
            handlers.append({"type": "command", "command": command, "timeout": 12})
            changed = True
    return json_bytes(document) if changed else raw


def _merge_flat_hooks(raw, command, *, events, entry_extra, version=None):
    document = json_config(raw)
    if version is not None:
        if "version" in document and document["version"] != version:
            raise ClientSetupError("automation_configuration_conflict")
        document["version"] = version
    hooks = document.setdefault("hooks", {})
    if type(hooks) is not dict:
        raise ClientSetupError("automation_configuration_conflict")
    changed = False
    for event in events:
        entries = hooks.setdefault(event, [])
        if type(entries) is not list:
            raise ClientSetupError("automation_configuration_conflict")
        matching = 0
        for entry in entries:
            if not isinstance(entry, dict):
                raise ClientSetupError("automation_configuration_conflict")
            value = entry.get("command")
            if value == command:
                matching += 1
            elif _managed_hook_command(value):
                raise ClientSetupError("automation_configuration_conflict")
        if matching > 1:
            raise ClientSetupError("automation_configuration_conflict")
        if not matching:
            entries.append({"command": command, **entry_extra})
            changed = True
    return json_bytes(document) if changed else raw


def _remove_flat_hooks(raw, command, *, events):
    if raw is None:
        return raw
    document = json_config(raw)
    hooks = document.get("hooks")
    if not isinstance(hooks, dict):
        return raw
    changed = False
    for event in events:
        entries = hooks.get(event)
        if not isinstance(entries, list):
            continue
        retained = [
            entry
            for entry in entries
            if not (isinstance(entry, dict) and entry.get("command") == command)
        ]
        if len(retained) != len(entries):
            changed = True
            if retained:
                hooks[event] = retained
            else:
                hooks.pop(event)
    return json_bytes(document) if changed else raw


def _merge_automation_hooks(raw, command, *, windows_command=None, upgrade_owned_windows=False):
    document = json_config(raw)
    hooks = document.setdefault("hooks", {})
    if type(hooks) is not dict:
        raise ClientSetupError("automation_configuration_conflict")
    handler = {"type": "command", "command": command, "timeout": _DEFAULT_HOOK_TIMEOUT}
    if windows_command is not None:
        handler.update(commandWindows=windows_command, timeout=_WINDOWS_CODEX_HOOK_TIMEOUT)
    changed = False
    for event in ("UserPromptSubmit", "Stop"):
        entries = hooks.setdefault(event, [])
        if type(entries) is not list:
            raise ClientSetupError("automation_configuration_conflict")
        matching = 0
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
                raise ClientSetupError("automation_configuration_conflict")
            for hook in entry["hooks"]:
                value = hook.get("command") if isinstance(hook, dict) else None
                if value == command and hook.get("type") == "command":
                    matching += 1
                    if upgrade_owned_windows and "commandWindows" not in hook:
                        hook["commandWindows"] = windows_command
                        if hook.get("timeout") == _DEFAULT_HOOK_TIMEOUT:
                            hook["timeout"] = _WINDOWS_CODEX_HOOK_TIMEOUT
                        changed = True
                elif _managed_hook_command(value):
                    raise ClientSetupError("automation_configuration_conflict")
        if matching > 1:
            raise ClientSetupError("automation_configuration_conflict")
        if not matching:
            entries.append({"hooks": [handler.copy()]})
            changed = True
    return json_bytes(document) if changed else raw


def _merge_capture_binding(raw, workspace, command):
    document = json_config(raw) or {"schema_version": 1, "bindings": []}
    bindings = document.get("bindings")
    if document.get("schema_version") != 1 or type(bindings) is not list:
        raise ClientSetupError("automation_configuration_conflict")
    entry = {"workspace": str(workspace), "command": command}
    for item in bindings:
        if type(item) is not dict:
            raise ClientSetupError("automation_configuration_conflict")
        if item.get("workspace") == entry["workspace"]:
            if item == entry:
                return raw
            raise ClientSetupError("automation_configuration_conflict")
    bindings.append(entry)
    return json_bytes(document)


def _install_hermes_binding(directory, project, argv, installation):
    directory = ensure_dir(directory, private=True)
    # This registry belongs to the Hermes profile, not to any one Hub connection.
    with exclusive_lock(directory):
        changes = _hermes_plugin_files(directory)
        registry = directory / "bindings.json"
        original = read_file(registry, private=True)
        changes.append((registry, _merge_capture_binding(original, project, argv), original))

        # Save the per-connection workspace before writing live files. The shared
        # registry is published last and recomputed from its current entries on retry.
        if not installation.path.exists():
            installation.save()
        for path, proposed, original in changes:
            if read_file(path, private=True) != original:
                raise ClientSetupError("automation_configuration_conflict")
            if proposed != original:
                atomic_write(path, proposed)


def _hermes_plugin_files(directory):
    files = (
        (directory / "plugin.yaml", HERMES_MANIFEST),
        (directory / "__init__.py", Path(__file__).with_name("hermes_plugin.py").read_bytes()),
    )
    changes = []
    for path, data in files:
        original = read_file(path, private=True)
        if (
            original is not None
            and original != data
            and not (
                path.name == "__init__.py"
                and hashlib.sha256(original).hexdigest() == _PRIOR_HERMES_PLUGIN
            )
        ):
            raise ClientSetupError("automation_configuration_conflict")
        changes.append((path, data, original))
    return changes


def _device_binding_registry(raw, argv, *, disable=False):
    if disable and raw is None:
        return raw
    document = json_config(raw) or {"schema_version": 1, "bindings": []}
    if document.get("schema_version") != 1 or not isinstance(document.get("bindings"), list):
        raise ClientSetupError("automation_configuration_conflict")
    previous = document.get("device_command")
    if disable:
        if previous != argv:
            return raw
        document.pop("device_command")
    else:
        if previous == argv:
            return raw
        if previous is not None:
            raise ClientSetupError("automation_configuration_conflict")
        document["device_command"] = argv
    return json_bytes(document)


def _automation_agent_executable():
    if os.name == "nt":
        command = Path(sys.executable).absolute().with_name("cloud-memory-agent.exe")
        stable_automation_python()
        if (
            command.parent.name != "Scripts"
            or command.parent.parent.name != "venv"
            or read_file(command.parents[2] / "installation.json", private=True) is None
        ):
            raise ClientSetupError("automation_runtime_unavailable")
        return command
    command = Path(sys.executable).absolute().with_name("cloud-memory-agent")
    release = command.parent.parent.parent
    stable_automation_python()
    temporary = (Path(tempfile.gettempdir()).resolve(), Path("/tmp").resolve())
    if (
        command.parent != release / "venv/bin"
        or any(release.resolve().is_relative_to(root) for root in temporary)
        or read_file(release / "installation.json", private=True) is None
    ):
        raise ClientSetupError("automation_runtime_unavailable")
    return command


def _validated_agent_command(executable):
    command = checked_path(executable or _automation_agent_executable())
    info = command.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or (os.name != "nt" and (info.st_uid not in {os.getuid(), 0} or info.st_mode & 0o022))
        or not os.access(command, os.X_OK)
    ):
        raise ClientSetupError("automation_runtime_unavailable")
    return command


def _device_target(agent, home):
    env = agent_environment(home)
    base = Path(home or Path.home()).absolute()
    if agent == "claude":
        return checked_path(env.get("CLAUDE_CONFIG_DIR") or base / ".claude") / "settings.json"
    if agent == "dsh":
        return base / DSH_BINDINGS
    if agent == "workbuddy":
        return workbuddy_hook_target(base)
    native, _ = paths_for(agent, base, env)
    if agent in {"codex", "antigravity", "cursor", "windsurf"}:
        return checked_path(native.parent) / "hooks.json"
    if agent == "hermes":
        return checked_path(native.parent) / "plugins" / HERMES_PLUGIN / "bindings.json"
    return checked_path(native.parent) / "plugins" / "cloud-memory-hub.js"


def _device_command(config_file, agent, executable):
    command = _validated_agent_command(executable)
    if any(ord(char) < 32 or ord(char) == 127 for char in str(command) + str(config_file)):
        raise ClientSetupError("automation_runtime_unavailable")
    return [str(command), "--config-file", str(config_file), f"{agent}-hook", "--device"]


def _powershell_agent_invocation(argv):
    command = " ".join("'" + arg.replace("'", "''") + "'" for arg in argv)
    return f"& {command}; exit $LASTEXITCODE"


def _hook_invocation(argv):
    if os.name != "nt":
        return shlex.join(argv)
    script = (
        _WINDOWS_HOOK_MARKER
        + "$utf8 = [System.Text.UTF8Encoding]::new($false); "
        + "[Console]::InputEncoding = $utf8; [Console]::OutputEncoding = $utf8; "
        + "$OutputEncoding = $utf8; "
        + _WINDOWS_UTF8_ENV
        + "[Console]::In.ReadToEnd() | "
        + _powershell_agent_invocation(argv)
    )
    return _POWERSHELL_HOOK + base64.b64encode(script.encode("utf-16-le")).decode()


def _installed_device_command(record, target, config_file, agent):
    argv = record.get("argv") if isinstance(record, dict) else None
    if (
        not isinstance(argv, list)
        or len(argv) != 5
        or any(type(part) is not str for part in argv)
        or record.get("target") != str(target)
        or not Path(argv[0]).is_absolute()
        or Path(argv[0]).name not in {"cloud-memory-agent", "cloud-memory-agent.exe"}
        or argv[1:] != ["--config-file", str(config_file), f"{agent}-hook", "--device"]
    ):
        raise ClientSetupError("automation_configuration_conflict")
    return argv


def _replace_device_hook(raw, agent, argv, previous):
    current = raw
    if previous is not None and argv != previous:
        if agent == "opencode":
            if raw == _opencode_plugin(None, None, previous):
                current = None
        elif agent in {"dsh", "hermes"}:
            current = _device_binding_registry(raw, previous, disable=True)
        else:
            if agent == "antigravity":
                remove = _remove_antigravity_device_hooks
            elif agent == "cursor":
                remove = lambda doc, cmd: _remove_flat_hooks(  # noqa: E731
                    doc, cmd, events=("beforeSubmitPrompt", "afterAgentResponse")
                )
            elif agent == "windsurf":
                remove = lambda doc, cmd: _remove_flat_hooks(  # noqa: E731
                    doc, cmd, events=("pre_user_prompt", "post_cascade_response")
                )
            else:
                remove = _remove_device_hooks
            current = remove(raw, _hook_invocation(previous))
    if agent == "opencode":
        return _opencode_plugin(current, None, argv)
    if agent in {"dsh", "hermes"}:
        return _device_binding_registry(current, argv)
    invocation = _hook_invocation(argv)
    if agent == "antigravity":
        return _merge_antigravity_hooks(current, invocation, group_name=_ANTIGRAVITY_DEVICE_GROUP)
    if agent == "cursor":
        return _merge_flat_hooks(
            current,
            invocation,
            events=("beforeSubmitPrompt", "afterAgentResponse"),
            entry_extra={"timeout": _DEFAULT_HOOK_TIMEOUT},
            version=1,
        )
    if agent == "windsurf":
        return _merge_flat_hooks(
            current,
            invocation,
            events=("pre_user_prompt", "post_cascade_response"),
            entry_extra={"show_output": False},
        )
    if os.name == "nt" and agent == "codex":
        return _merge_automation_hooks(
            current,
            invocation,
            windows_command=_WINDOWS_UTF8_ENV + _powershell_agent_invocation(argv),
            upgrade_owned_windows=previous == argv,
        )
    return _merge_automation_hooks(current, invocation)


def _stage_dsh_package(directory, config_file, agent_command):
    source = Path(__file__).with_name("dsh_bundle")
    if not source.is_dir():
        # Editable installs use the same files directly from the source tree.
        source = Path(__file__).resolve().parents[4] / "packages/dsh-plugin"
    files = {
        relative: read_file(source / relative) for relative in ("package.json", "lib/index.js")
    }
    if any(data is None for data in files.values()):
        raise ClientSetupError("automation_runtime_unavailable")
    mcp = _validated_agent_command(
        Path(agent_command).with_name(
            "cloud-memory-mcp.exe" if os.name == "nt" else "cloud-memory-mcp"
        )
    )
    files["cordis.patch.yml"] = json_bytes(
        [
            {
                "insert": [
                    {"id": "cloud-memory-hub-capture", "name": DSH_BUNDLE},
                    {
                        "id": "cloud-memory-hub-mcp",
                        "name": "@deepseek-ai/dsh-mcp-client",
                        "config": {
                            "serverName": DSH_SERVER,
                            "transport": "stdio",
                            "command": str(mcp),
                            "args": ["--config-file", str(config_file)],
                        },
                    },
                ]
            }
        ]
    )
    identity = hashlib.sha256(b"\x00".join(files.values())).hexdigest()[:16]
    package = ensure_dir(directory / f"dsh-bundle-{identity}", private=True)
    for relative, data in files.items():
        target = package / relative
        ensure_dir(target.parent, private=True)
        previous = read_file(target, private=True)
        if previous is None:
            atomic_write(target, data)
        elif previous != data:
            raise ClientSetupError("automation_configuration_conflict")
    return package


async def install_device_automation(
    config_file,
    *,
    agent,
    home=None,
    executable=None,
    transport=None,
    background=True,
    register_host=False,
):
    if agent not in DEVICE_AGENTS or (register_host and agent != "dsh"):
        raise ClientSetupError("automation_agent_unsupported")
    try:
        config_file = checked_path(config_file)
        _private_directory(config_file.parent)
        service = AgentSettings.from_file(config_file).open()
        target = _device_target(agent, home)
        argv = _device_command(config_file, agent, executable)
        adapter = DEVICE_AGENTS[agent]
        routes = await request_routes(service.connection, adapter, transport=transport)
        if routes.personal is None and not any(row.binding for row in routes.repositories):
            raise ClientSetupError("automatic_memory_permission_required")
        directory = ensure_dir(route_file(config_file, adapter).parent, private=True)
        ensure_dir(target.parent, private=agent in {"dsh", "hermes"})
        with exclusive_lock(directory), exclusive_lock(target.parent):
            marker = directory / f"{adapter}-install.json"
            identity = {"target": str(target), "argv": argv}
            existing = read_file(marker, private=True)
            previous = (
                _installed_device_command(parse_json(existing), target, config_file, agent)
                if existing is not None
                else None
            )
            raw = read_file(target)
            proposed = _replace_device_hook(raw, agent, argv, previous)
            if agent == "hermes":
                for path, data, original in _hermes_plugin_files(target.parent):
                    if original != data:
                        if read_file(path, private=True) != original:
                            raise ClientSetupError("automation_configuration_conflict")
                        atomic_write(path, data)
            if raw != proposed:
                if read_file(target) != raw:
                    raise ClientSetupError("automation_configuration_conflict")
                atomic_write(target, proposed)
            if previous != argv:
                atomic_write(marker, json_bytes(identity))
            save_routes(config_file, routes)
            if agent == "workbuddy":
                apply_workbuddy_plugin(home, target)
            if register_host:
                package = _stage_dsh_package(directory, config_file, argv[0])
        if register_host:
            try:
                register_dsh_plugin(
                    package,
                    Path(home or Path.home()).absolute(),
                    agent_environment(home),
                )
            except ConnectError as error:
                if str(error) != "dsh_profile_action_required":
                    raise
                return {"status": "dsh_profile_action_required"}
    except ConnectError as error:
        raise ClientSetupError(str(error)) from None
    await report_activity(service, adapter, action="installed")
    delivery = _start_automation_delivery(config_file, home) if background else "unavailable"
    result = {"status": "configured", "mode": "device", "background_delivery": delivery}
    if agent == "hermes":
        result["enable_command"] = "hermes plugins enable cloud-memory-hub"
    return result


def _remove_device_hooks(raw, command):
    if raw is None:
        return raw
    document = json_config(raw)
    hooks = document.get("hooks")
    if not isinstance(hooks, dict):
        return raw
    changed = False
    for event in ("UserPromptSubmit", "Stop"):
        entries = hooks.get(event)
        if not isinstance(entries, list):
            continue
        for entry in entries[:]:
            handlers = entry.get("hooks") if isinstance(entry, dict) else None
            if not isinstance(handlers, list):
                continue
            retained = [
                hook
                for hook in handlers
                if not (isinstance(hook, dict) and hook.get("command") == command)
            ]
            if len(retained) != len(handlers):
                changed = True
                if retained:
                    entry["hooks"] = retained
                else:
                    entries.remove(entry)
    return json_bytes(document) if changed else raw


def _remove_antigravity_device_hooks(raw, command):
    if raw is None:
        return raw
    document = json_config(raw)
    group = document.get(_ANTIGRAVITY_DEVICE_GROUP)
    if not isinstance(group, dict):
        return raw
    changed = False
    for event in ("PreInvocation", "Stop"):
        handlers = group.get(event)
        if not isinstance(handlers, list):
            continue
        retained = [
            handler
            for handler in handlers
            if not (isinstance(handler, dict) and handler.get("command") == command)
        ]
        if len(retained) != len(handlers):
            changed = True
            if retained:
                group[event] = retained
            else:
                group.pop(event)
    if not group:
        document.pop(_ANTIGRAVITY_DEVICE_GROUP)
    return json_bytes(document) if changed else raw


async def disable_device_automation(config_file, *, agent, home=None):
    if agent not in DEVICE_AGENTS:
        raise ClientSetupError("automation_agent_unsupported")
    try:
        config_file = checked_path(config_file)
        adapter = DEVICE_AGENTS[agent]
        routes = route_file(config_file, adapter)
        target = _device_target(agent, home)
        directory = ensure_dir(routes.parent, private=True)
        ensure_dir(target.parent, private=agent in {"dsh", "hermes"})
        with exclusive_lock(directory), exclusive_lock(target.parent):
            marker = directory / f"{adapter}-install.json"
            existing = read_file(marker, private=True)
            if existing is None:
                return {"status": "disabled"}
            argv = _installed_device_command(parse_json(existing), target, config_file, agent)
            routes.unlink(missing_ok=True)
            if agent == "workbuddy":
                apply_workbuddy_plugin(home, target, disable=True)
            raw = read_file(target)
            if agent == "opencode":
                if raw is not None and raw == _opencode_plugin(None, None, argv):
                    target.unlink()
            else:
                if agent in {"dsh", "hermes"}:
                    proposed = _device_binding_registry(raw, argv, disable=True)
                else:
                    if agent == "antigravity":
                        remove = _remove_antigravity_device_hooks
                    elif agent == "cursor":
                        remove = lambda doc, cmd: _remove_flat_hooks(  # noqa: E731
                            doc, cmd, events=("beforeSubmitPrompt", "afterAgentResponse")
                        )
                    elif agent == "windsurf":
                        remove = lambda doc, cmd: _remove_flat_hooks(  # noqa: E731
                            doc, cmd, events=("pre_user_prompt", "post_cascade_response")
                        )
                    else:
                        remove = _remove_device_hooks
                    proposed = remove(raw, _hook_invocation(argv))
                if raw != proposed:
                    if read_file(target) != raw:
                        raise ClientSetupError("automation_configuration_conflict")
                    atomic_write(target, proposed)
            marker.unlink()
    except ConnectError as error:
        raise ClientSetupError(str(error)) from None
    service = AgentSettings.from_file(config_file).open()
    await report_activity(service, adapter, action="disabled")
    return {"status": "disabled"}


def _start_automation_delivery(config_file, home):
    if os.name == "nt":
        from cloud_memory_hub.windows_delivery import start_delivery_task

        return start_delivery_task(config_file)
    if sys.platform in {"darwin", "linux"}:
        try:
            service_install(config_file, home=home)
            status = service_start(config_file, home=home)
            if status["loaded"] and status["state"] != "needs_attention":
                return "running" if status["running"] else "waiting"
        except ClientServiceError:
            pass
    return "unavailable"


def install_automation(config_file, *, agent, workspace, home=None, executable=None):
    """Install the selected project's native hooks using its existing local queue."""
    agent = _AGENT_ALIASES.get(agent, agent)
    if agent not in _HOOK_TARGETS and agent not in {"dsh", "hermes"}:
        raise ClientSetupError("automation_agent_unsupported")
    home = Path(home or Path.home()).absolute()
    try:
        project = automation_workspace(workspace, home)
        config_file = checked_path(config_file)
        _private_directory(config_file.parent)
        AgentSettings.from_file(config_file).open()
        command = _validated_agent_command(executable)
        if any(ord(char) < 32 or ord(char) == 127 for char in str(command) + str(config_file)):
            raise ClientSetupError("automation_runtime_unavailable")
        argv = [
            str(command),
            "--config-file",
            str(config_file),
            f"{agent}-hook",
            "--workspace",
            str(project),
        ]
        invocation = shlex.join(argv)
        if agent == "hermes":
            profile = checked_path(os.environ.get("HERMES_HOME") or home / ".hermes")
            plugin = profile / "plugins" / HERMES_PLUGIN
        elif agent == "dsh":
            target = home / DSH_BINDINGS
        else:
            target = project / _HOOK_TARGETS[agent]
        directory = ensure_dir(config_file.parent / "automation", private=True)
        binding = {
            "schema_version": 1,
            "workspace": str(project),
            "agent": agent,
            "command": invocation,
        }
        if agent == "hermes":
            binding["hermes_profile"] = str(profile)
        with exclusive_lock(config_file.parent.parent):
            saved = read_file(directory / "pending.json", private=True)
            state = parse_json(saved) if saved is not None else {**binding, "plans": {}}
            if (
                type(state) is not dict
                or any(state.get(key) != value for key, value in binding.items())
                or type(state.get("plans")) is not dict
            ):
                raise ClientSetupError("automation_configuration_conflict")
            installation = Installation(directory, state)
            if agent == "hermes":
                _install_hermes_binding(plugin, project, argv, installation)
            else:
                if agent not in state["plans"]:
                    original = read_file(target)
                    proposed = (
                        _merge_capture_binding(original, project, argv)
                        if agent == "dsh"
                        else _merge_antigravity_hooks(original, invocation)
                        if agent == "antigravity"
                        else _merge_flat_hooks(
                            original,
                            invocation,
                            events=("beforeSubmitPrompt", "afterAgentResponse"),
                            entry_extra={"timeout": _DEFAULT_HOOK_TIMEOUT},
                            version=1,
                        )
                        if agent == "cursor"
                        else _merge_flat_hooks(
                            original,
                            invocation,
                            events=("pre_user_prompt", "post_cascade_response"),
                            entry_extra={"show_output": False},
                        )
                        if agent == "windsurf"
                        else _opencode_plugin(original, project, argv)
                        if agent == "opencode"
                        else _merge_automation_hooks(original, invocation)
                    )
                    installation.plan(agent, [(target, proposed, original)])
                installation.apply(agent, {target})
    except ConnectError as error:
        raise ClientSetupError(str(error)) from None

    background = _start_automation_delivery(config_file, home)
    result = {"status": "configured", "background_delivery": background}
    if agent == "hermes":
        result["enable_command"] = "hermes plugins enable cloud-memory-hub"
    return result


async def client_status(config_file, *, check_remote=False, transport=None):
    settings = AgentSettings.from_file(config_file)
    service = settings.open()
    result = {
        "queue": service.outbox.status(),
        "remote": {"status": "not_checked"},
        "processing": {"status": "not_checked"},
        "governance_sync": (
            service.cache.sync_status()
            if service.cache is not None
            else {"last_synced_at": None, "stale": False, "stale_days": 7}
        ),
        "scope_id": settings.scope_id,
        "source_id": settings.source_id,
    }
    if check_remote:
        events = service.outbox.recent_metadata(
            scope_id=settings.scope_id, source_id=settings.source_id
        )
        try:
            result["remote"] = await verify_connection(
                service.connection,
                scope_id=settings.scope_id,
                source_id=settings.source_id,
                transport=transport,
            )
            result["processing"] = await read_processing_sample(
                service.connection, events, transport=transport
            )
        except TransportError as error:
            result["remote"] = {
                "status": "unavailable",
                "error": error.code,
                "retryable": error.retryable,
            }
    return result


def mcp_configuration(config_file):
    AgentSettings.from_file(config_file).open()
    command = Path(sys.executable).with_name("cloud-memory-mcp")
    if not command.is_file() or not os.access(command, os.X_OK):
        raise ClientSetupError("client_executable_unavailable")
    return {
        "mcpServers": {
            "cloud-memory-hub": {
                "command": str(command),
                "args": ["--config-file", str(config_file.absolute())],
            }
        }
    }
