"""Bounded, durable messages between the Hub and its Docker updater."""

import fcntl
import json
import os
import re
import secrets
import stat
import tempfile
import time
from pathlib import Path

PROTOCOL = "1"
INSTALL_ID = "io.cloud-memory-hub.install-id"
TAG = re.compile(r"v(?:0|[1-9][0-9]{0,7})(?:\.(?:0|[1-9][0-9]{0,7})){2}")
ID = re.compile(r"[0-9a-f]{32}")
ACTIVE = {"queued", "preparing", "switching", "checking", "restoring"}
PHASES = ACTIVE | {"updated", "rolled_back", "failed"}
STATUS_PATH = "/hub/v1/updates/status"


def root_from_environment():
    value = os.environ.get("CMH_UPDATE_DIR")
    return Path(value) if value else None


def in_maintenance(root):
    return root is not None and os.path.lexists(root / "maintenance")


def version_tuple(tag):
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise ValueError("invalid_update_version")
    return tuple(int(part) for part in tag[1:].split("."))


def read_bytes(path, limit):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise ValueError("invalid_update_state")
        body = stream.read(limit + 1)
    if len(body) > limit:
        raise ValueError("invalid_update_state")
    return body


def read_json(path, *, limit=4096):
    try:
        value = json.loads(read_bytes(path, limit))
    except FileNotFoundError:
        return None
    if not isinstance(value, dict):
        raise ValueError("invalid_update_state")
    return value


def sync_dir(directory):
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_bytes(path, data, *, mode=0o600, identity=None):
    descriptor, name = tempfile.mkstemp(prefix=".cmh-update-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            if identity is not None:
                os.fchown(stream.fileno(), *identity)
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, payload, *, mode=0o600, limit=None):
    body = json.dumps(payload).encode()
    if limit is not None and len(body) > limit:
        raise ValueError("invalid_update_state")
    write_bytes(path, body, mode=mode)


def remove(path):
    path.unlink(missing_ok=True)
    sync_dir(path.parent)


def request_file(root):
    return root / "requests" / "request.json"


def read_request(root):
    request = read_json(request_file(root))
    if request is not None:
        if (
            set(request) != {"id", "target"}
            or not isinstance(request["id"], str)
            or not ID.fullmatch(request["id"])
        ):
            raise ValueError("invalid_update_request")
        version_tuple(request["target"])
    return request


def enqueue(root, target):
    version_tuple(target)
    request = {"id": secrets.token_hex(16), "target": target}
    path = request_file(root)
    flags = os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path.with_name("queue.lock"), flags, 0o600), "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.lexists(path):
            raise FileExistsError(path)
        write_json(path, request)
    return {**request, "phase": "queued"}


def public_status(root):
    if root is None:
        return False, None
    status = read_json(root / "status.json")
    if status is None or status.get("protocol") != PROTOCOL:
        return False, None
    updated = status.get("updated")
    if type(updated) is not int:
        raise ValueError("invalid_update_state")
    job = status.get("job")
    if job is not None and (
        not isinstance(job, dict)
        or not ID.fullmatch(str(job.get("id")))
        or not isinstance(job.get("phase"), str)
        or job.get("phase") not in PHASES
        or not TAG.fullmatch(str(job.get("target")))
    ):
        raise ValueError("invalid_update_state")
    pending = read_request(root)
    if pending is not None and (job is None or pending["id"] != job["id"]):
        job = {**pending, "phase": "queued"}
    return 0 <= time.time() - updated <= 60, job
