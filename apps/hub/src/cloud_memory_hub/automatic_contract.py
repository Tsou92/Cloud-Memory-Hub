"""Device route fields shared by the workstation and the Hub."""

from typing import Literal

MAX_REPOSITORY_ROUTES = 128
AUTOMATIC_SOURCE_PREFIX = "cloud-memory-hub.auto."
REPOSITORY_FIELD = "automatic_repository_fingerprint"
REPOSITORY_HEADER = "X-CMH-Repository-Key"
REPOSITORY_GUARD = "automatic_repository_guard"
REPOSITORY_ROUTE_CHANGED = "automatic_repository_route_changed"
AutomaticAdapter = Literal[
    "claude-code",
    "codex",
    "deepseek-harness",
    "opencode",
    "hermes",
    "workbuddy",
    "antigravity",
    "cursor",
    "windsurf",
]
