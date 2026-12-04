"""Install the device hook through WorkBuddy's bundled local plugin manager."""

from importlib.metadata import version
from pathlib import Path

from cloud_memory_hub.onboarding.connect import (
    ConnectError,
    agent_environment,
    atomic_write,
    checked_path,
    json_bytes,
    json_config,
    paths_for,
    read_file,
    run_host,
    workbuddy_runtime,
)

# The marketplace manifest and hook paths follow the pinned upstream Host Bridge
# codebuddy-plugin.ts (Apache-2.0). WorkBuddy handles its own shared registries.
_MARKET = "cloud-memory-hub-local"
_PLUGIN = "cloud-memory-hub-device"
_PLUGIN_ID = _PLUGIN + "@" + _MARKET
_MANIFEST = ".codebuddy-plugin"


def hook_target(home):
    return home / ".cloud-memory-hub/workbuddy-marketplace/plugins" / _PLUGIN / "hooks/hooks.json"


def _manifest(path, document):
    proposed = json_bytes(document)
    existing = read_file(path)
    if existing != proposed:
        atomic_write(path, proposed)


def _owned_records(profile):
    raw = read_file(profile / "plugins/installed_plugins.json")
    entries = json_config(raw).get("plugins", {})
    if not isinstance(entries, dict):
        raise ConnectError("workbuddy_plugin_registry_invalid")
    records = entries.get(_PLUGIN_ID, [])
    cache = profile / "plugins/cache" / _MARKET / _PLUGIN
    if not isinstance(records, list) or any(
        not isinstance(item, dict)
        or item.get("scope") != "user"
        or not isinstance(item.get("installPath"), str)
        or checked_path(item["installPath"]).parent != cache
        for item in records
    ):
        raise ConnectError("automation_configuration_conflict")
    return records


def apply_plugin(home, target, *, disable=False):
    base = Path(home or Path.home()).absolute()
    runtime = workbuddy_runtime(base)
    if runtime is None:
        raise ConnectError("workbuddy_runtime_unavailable")
    env = agent_environment(base if home is not None else None)
    profile = checked_path(paths_for("workbuddy", base, env)[0].parent)
    env.update(
        WORKBUDDY_CONFIG_DIR=str(profile),
        CODEBUDDY_CONFIG_DIR=str(profile),
        ELECTRON_RUN_AS_NODE="1",
    )

    def run(*args):
        return run_host([*runtime, "plugin", *args], env, base)

    records = _owned_records(profile)
    if disable:
        if records:
            run("disable", _PLUGIN_ID)
        return

    plugin = target.parents[1]
    market = plugin.parents[1]
    known = json_config(read_file(profile / "plugins/known_marketplaces.json")).get(_MARKET)
    if known is not None and (
        not isinstance(known, dict)
        or not isinstance(known.get("installLocation"), str)
        or checked_path(known["installLocation"]) != market
    ):
        raise ConnectError("automation_configuration_conflict")
    revision = version("cloud-memory-hub")
    metadata = {"name": _PLUGIN, "version": revision, "description": "Cloud Memory Hub 自动记忆"}
    _manifest(plugin / _MANIFEST / "plugin.json", {**metadata, "hooks": "./hooks/hooks.json"})
    _manifest(
        market / _MANIFEST / "marketplace.json",
        {
            "name": _MARKET,
            "description": "Cloud Memory Hub",
            "plugins": [{**metadata, "source": f"./plugins/{_PLUGIN}"}],
        },
    )
    if known is None:
        run("marketplace", "add", str(market))
    match = profile / "plugins/cache" / _MARKET / _PLUGIN / revision / "hooks/hooks.json"
    expected = read_file(target)
    if not records:
        run("install", _PLUGIN_ID)
    elif read_file(match) != expected:
        run("update", _PLUGIN_ID)

    def enabled():
        plugins = json_config(read_file(profile / "settings.json")).get("enabledPlugins", {})
        return isinstance(plugins, dict) and plugins.get(_PLUGIN_ID) is True

    if not enabled():
        run("enable", _PLUGIN_ID)
    if not _owned_records(profile) or not enabled() or read_file(match) != expected:
        raise ConnectError("workbuddy_plugin_install_incomplete")
