"""Device route fields shared by the workstation and the Hub."""

from typing import Literal

MAX_REPOSITORY_ROUTES = 128
AutomaticAdapter = Literal[
    "claude-code", "codex", "deepseek-harness", "opencode", "hermes", "workbuddy", "antigravity"
]
