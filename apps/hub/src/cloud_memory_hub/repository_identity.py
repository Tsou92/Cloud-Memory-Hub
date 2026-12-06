"""Resolve a Git working directory without sending its path or remote URL to Hub."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

_SCP_REMOTE = re.compile(
    r"(?:(?P<user>[A-Za-z0-9_.-]+)@)?(?P<host>[A-Za-z0-9.-]+):(?P<path>[^\0]+)"
)
_PORTS = {"http": 80, "https": 443, "ssh": 22, "git": 9418}
_HOSTED = {"github.com", "gitlab.com", "bitbucket.org", "gitee.com"}
_GIT_LOOKUP_TIMEOUT = 1.5


class RepositoryIdentityUnavailable(ValueError):
    """A Git workspace may have a registered route, but its identity is unavailable."""


def repository_fingerprint(remote: str) -> str | None:
    """Hash a recognized remote. Local paths and ambiguous names have no shared identity."""
    if not remote or len(remote) > 4096 or any(ord(char) < 32 for char in remote):
        return None
    if "://" in remote:
        try:
            parts = urlsplit(remote)
            scheme, host, path, port = parts.scheme, parts.hostname, parts.path, parts.port
            user = parts.username
            if scheme not in _PORTS or not host or parts.query or parts.fragment:
                return None
            path = unquote(path, errors="strict")
            relative = False
        except ValueError:
            return None
    else:
        match = _SCP_REMOTE.fullmatch(remote)
        if match is None or len(match["host"]) == 1:
            return None
        scheme, host, path, port = "ssh", match["host"].lower(), match["path"], None
        user = match["user"]
        relative = not path.startswith("/")
    if not path or "\\" in path or any(ord(char) < 32 for char in path):
        return None
    port = port if port != _PORTS[scheme] else None
    if host in _HOSTED and port is None:
        path = path.strip("/").removesuffix(".git")
        if "/" not in path or any(part in {"", ".", ".."} for part in path.split("/")):
            return None
        if host == "github.com":
            path = path.lower()
        fields = (host, path)
    else:
        # Different users or relative/absolute shell paths on a generic SSH server
        # can refer to different repositories. An administrator can link aliases.
        fields = (scheme, host, port, user if scheme == "ssh" else None, relative, path)
    identity = json.dumps(["cmh-git-repository-v1", *fields], ensure_ascii=True)
    return hashlib.sha256(identity.encode()).hexdigest()


def _require_resolved_repository(directory):
    try:
        resolved = directory.resolve()
        if not any((parent / ".git").exists() for parent in (resolved, *resolved.parents)):
            return
    except (OSError, RuntimeError):
        pass
    raise RepositoryIdentityUnavailable("repository_identity_unavailable") from None


def workspace_fingerprint(directory: Path | None, *, require_resolved=False) -> str | None:
    if directory is None or not directory.is_absolute():
        return None
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        # --local uses the shared repository config for a linked Git worktree.
        result = subprocess.run(
            [
                "git",
                "-C",
                str(directory),
                "config",
                "--local",
                "--no-includes",
                "--get-all",
                "remote.origin.url",
            ],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=_GIT_LOOKUP_TIMEOUT,
        )
        if result.returncode == 1 and not result.stdout:
            # Git found no remote.origin.url in the repository.
            return None
        if not result.returncode and len(result.stdout) <= 4096:
            keys = {repository_fingerprint(url) for url in result.stdout.decode().splitlines()}
            if len(keys) == 1:
                return keys.pop()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    if require_resolved:
        _require_resolved_repository(directory)
    return None
