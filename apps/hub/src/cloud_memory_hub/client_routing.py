"""Private route snapshots and stable per-turn bindings for automatic hooks."""

import asyncio
import os
import shlex
import time
from pathlib import Path
from typing import Literal

import httpx
from one_memory.http_client import create_async_client
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from cloud_memory_hub.agent_access import AgentAccess, AgentAccessError
from cloud_memory_hub.automatic_contract import MAX_REPOSITORY_ROUTES, AutomaticAdapter
from cloud_memory_hub.client_files import read_private_client_file
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.local_outbox import OutboxError
from cloud_memory_hub.onboarding.connect import (
    atomic_write,
    ensure_dir,
    exclusive_lock,
    json_bytes,
    read_file,
)
from cloud_memory_hub.privacy import PrivacyError, parse_json
from cloud_memory_hub.repository_identity import (
    RepositoryIdentityUnavailable,
    workspace_fingerprint,
)
from cloud_memory_hub.transport import RemoteConnection, TransportError, _request

ROUTES_REFRESH_SECONDS = 30.0
ROUTES_REFRESH_DEADLINE = 1.25
_LEGACY_SETTINGS = {
    "claude-code": (".claude/settings.local.json", ".claude/settings.json"),
    "codex": (".codex/hooks.json",),
    "antigravity": (".agents/hooks.json",),
    "opencode": (".opencode/plugins/cloud-memory-hub.js",),
    "cursor": (".cursor/hooks.json",),
    "windsurf": (".windsurf/hooks.json",),
}
_LEGACY_COMMANDS = {
    "claude-code": "claude-hook",
    "codex": "codex-hook",
    "antigravity": "antigravity-hook",
    "opencode": "opencode-hook",
    "cursor": "cursor-hook",
    "windsurf": "windsurf-hook",
}


class _RouteModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)


class RouteBinding(_RouteModel):
    scope_id: str
    source_id: str

    @field_validator("scope_id", "source_id")
    @classmethod
    def check_uuid(cls, value):
        return canonical_uuid(value)


class RepositoryRoute(_RouteModel):
    repository_key: str = Field(pattern=r"^[a-f0-9]{64}$", min_length=64, max_length=64)
    binding: RouteBinding | None


class DeviceRoutes(_RouteModel):
    schema_version: Literal[1]
    instance_id: str
    device_id: str
    device_revision: int = Field(ge=1)
    adapter: AutomaticAdapter
    personal: RouteBinding | None
    repositories: list[RepositoryRoute] = Field(max_length=MAX_REPOSITORY_ROUTES)
    global_memory_read: bool

    @model_validator(mode="after")
    def unique_keys(self):
        canonical_uuid(self.instance_id)
        canonical_uuid(self.device_id)
        if len({item.repository_key for item in self.repositories}) != len(self.repositories):
            raise ValueError("duplicate_repository_route")
        return self

    def binding_for(self, repository_key):
        for route in self.repositories:
            if route.repository_key == repository_key:
                return route.binding
        return self.personal

    def allows(self, binding):
        return binding == self.personal or any(
            binding == item.binding for item in self.repositories
        )


def route_file(config_file, adapter):
    return config_file.parent / "automatic" / f"{adapter}-routes.json"


def _validated_routes(value, connection, adapter):
    try:
        if type(value) is not dict or type(value.get("schema_version")) is not int:
            raise ValueError
        routes = DeviceRoutes.model_validate(value)
        if (routes.instance_id, routes.device_id, routes.adapter) != (
            connection.instance_id,
            connection.device_id,
            adapter,
        ):
            raise ValueError
        return routes
    except (TypeError, ValueError):
        raise TransportError("automatic_routes_invalid") from None


async def request_routes(connection, adapter, *, transport=None):
    async with create_async_client(
        trust_env=connection.trust_proxy_environment,
        follow_redirects=False,
        timeout=httpx.Timeout(5, connect=2),
        transport=transport,
    ) as client:
        reply = await _request(
            client,
            connection,
            "/hub/v1/automatic/routes",
            payload=json_bytes({"adapter": adapter}).decode(),
        )
    return _validated_routes(reply, connection, adapter)


async def report_activity(service, adapter, *, action, recall=None, receipt_event_id=None):
    connection = service.connection
    # Installation runs outside the host's response path.
    deadline = 3.0 if action in {"installed", "disabled"} else 0.4
    try:
        report = {
            "adapter": adapter,
            "action": action,
            "queued": service.outbox.status()["queued"],
            "recall": recall if recall != "not_requested" else None,
            "receipt_event_id": receipt_event_id,
        }
        async with (
            asyncio.timeout(deadline),
            create_async_client(
                trust_env=connection.trust_proxy_environment,
                follow_redirects=False,
                timeout=httpx.Timeout(deadline),
                transport=service.transport,
            ) as client,
        ):
            await _request(
                client, connection, "/hub/v1/automatic/status", payload=json_bytes(report).decode()
            )
    except (
        TimeoutError,
        TransportError,
        OutboxError,
        PrivacyError,
        httpx.HTTPError,
        ValueError,
        OSError,
    ):
        # Status is best effort and has no effect on the conversation or durable queue.
        return


def save_routes(config_file, routes):
    path = route_file(config_file, routes.adapter)
    ensure_dir(path.parent, private=True)
    atomic_write(path, json_bytes(routes.model_dump(mode="json")))


def _read_routes_file(path):
    if os.name == "nt":
        return read_private_client_file(path, limit=128 * 1024, missing_ok=True)
    return read_file(path, private=True)


async def _active_routes(service, config_file, adapter, *, refresh, repository_key):
    path = route_file(config_file, adapter)
    raw = _read_routes_file(path)
    if raw is None:
        return None
    routes = _validated_routes(parse_json(raw), service.connection, adapter)
    age = time.time() - path.stat().st_mtime
    # A missing or denied route may have been granted since the previous prompt.
    # Refresh only at turn start; an existing turn keeps its original binding.
    unresolved_repository = repository_key is not None and not any(
        item.repository_key == repository_key and item.binding is not None
        for item in routes.repositories
    )
    if refresh and (unresolved_repository or not 0 <= age < ROUTES_REFRESH_SECONDS):
        try:
            async with asyncio.timeout(ROUTES_REFRESH_DEADLINE):
                newer = await request_routes(
                    service.connection, adapter, transport=service.transport
                )
        except TimeoutError:
            return routes
        except TransportError as error:
            if error.retryable:
                return routes
            raise AgentAccessError(error.code) from None
        with exclusive_lock(path.parent):
            on_disk = _read_routes_file(path)
            if on_disk is None:
                return None
            if on_disk != raw:
                return _validated_routes(parse_json(on_disk), service.connection, adapter)
            if newer.device_revision < routes.device_revision:
                raise AgentAccessError("recall_authority_changed")
            save_routes(config_file, newer)
        return newer
    return routes


async def automatic_service(
    service, config_file, adapter, *, turn_key, cwd, at_prompt, fallback_turn_key=None
):
    try:
        key = workspace_fingerprint(cwd, require_resolved=True) if at_prompt else None
    except RepositoryIdentityUnavailable as error:
        raise AgentAccessError(str(error)) from None
    routes = await _active_routes(
        service, config_file, adapter, refresh=at_prompt, repository_key=key
    )
    if routes is None:
        return None
    candidate = routes.binding_for(key) if at_prompt else None
    proposed = (candidate.scope_id, candidate.source_id, key) if candidate else None
    prior = service.outbox.automatic_binding(turn_key, proposed)
    if prior is None and not at_prompt and fallback_turn_key is not None:
        prior = service.outbox.automatic_binding(fallback_turn_key, None)
    if prior is None and not at_prompt:
        # A hook enabled halfway through a response does not collect that response.
        return None
    bound = RouteBinding(scope_id=prior[0], source_id=prior[1]) if prior else None
    if bound is None or not routes.allows(bound) or (at_prompt and bound != candidate):
        raise AgentAccessError("source_permission_required")
    return (
        AgentAccess(
            service.connection,
            service.outbox,
            scope_id=bound.scope_id,
            source_id=bound.source_id,
            cache=service.cache,
            transport=service.transport,
            automatic=True,
            repository_key=prior[2],
        ),
        routes.global_memory_read,
    )


def reported_directory(value):
    if type(value) is str and 0 < len(value) <= 4096 and "\0" not in value:
        directory = Path(value)
        if directory.is_absolute():
            return directory
    return None


def _project_handlers(document, adapter, event):
    if adapter == "antigravity":
        group = document.get("cloud-memory-hub")
        if not isinstance(group, dict) or group.get("enabled") is False:
            return []
        handlers = group.get(event)
        return handlers if isinstance(handlers, list) else []
    entries = document["hooks"].get(event)
    if not isinstance(entries, list):
        return []
    handlers = []
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("hooks"), list):
            handlers.extend(entry["hooks"])
    return handlers


def _project_argv(raw, cwd, adapter, event):
    if adapter == "opencode":
        line, _, body = raw.partition(b"\n")
        prefix = b"const binding = "
        if not (
            line.startswith(prefix)
            and line.endswith(b";")
            and b'id: "cloud-memory-hub.automation",' in body
        ):
            return
        binding = parse_json(line[len(prefix) : -1])
        argv = binding.get("argv")
        if binding.get("workspace") == str(cwd) and isinstance(argv, list):
            yield argv
        return
    default_type = "command" if adapter == "antigravity" else None
    for hook in _project_handlers(parse_json(raw), adapter, event):
        if not isinstance(hook, dict) or hook.get("type", default_type) != "command":
            continue
        command = hook.get("command")
        if isinstance(command, str):
            try:
                yield shlex.split(command)
            except ValueError:
                continue


def managed_project_hook(cwd, adapter, event, instance_id):
    """Keep an existing exact project binding authoritative where both are configured."""
    if cwd is None or adapter not in _LEGACY_SETTINGS:
        return False
    try:
        cwd = cwd.resolve(strict=True)
    except (OSError, RuntimeError):
        return False
    from cloud_memory_hub.agent_config import AgentSettings
    from cloud_memory_hub.onboarding.connect import ConnectError

    for relative in _LEGACY_SETTINGS[adapter]:
        try:
            raw = read_file(cwd / relative)
            if raw is None:
                continue
            commands = tuple(_project_argv(raw, cwd, adapter, event))
        except (ConnectError, OSError, TypeError, ValueError, AttributeError, KeyError):
            continue
        for argv in commands:
            try:
                if (
                    len(argv) != 6
                    or not all(isinstance(part, str) for part in argv)
                    or Path(argv[0]).name not in {"cloud-memory-agent", "cloud-memory-agent.exe"}
                    or argv[1] != "--config-file"
                    or argv[3] != _LEGACY_COMMANDS[adapter]
                    or argv[4] != "--workspace"
                    or Path(argv[5]).resolve() != cwd
                ):
                    continue
                settings = AgentSettings.from_file(Path(argv[2]))
                connection = RemoteConnection.from_file(settings.connection_file)
                if connection.instance_id == instance_id:
                    return True
            except (OSError, RuntimeError, TransportError, ValueError):
                continue
    return False
