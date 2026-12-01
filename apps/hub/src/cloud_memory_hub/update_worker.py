"""Recoverable cutover driven by the independent Compose updater."""

import fcntl
import http.client
import os
import time
from contextlib import suppress
from pathlib import Path

from cloud_memory_hub import update_state as state
from cloud_memory_hub.update_docker import Deployment, UpdateError, require
from cloud_memory_hub.update_release import fetch_latest

JOURNAL_LIMIT = 192 * 1024


class Worker:
    def __init__(self, deployment, root, work):
        self.deployment = deployment
        self.root = root
        self.journal = work / "transaction.json"
        self.status = root / "status.json"
        self.gate = root / "maintenance"

    def report(self, job):
        state.write_json(
            self.status,
            {"protocol": state.PROTOCOL, "updated": int(time.time()), "job": job},
            mode=0o644,
        )

    def finish(self, request, phase, error=None):
        self.report({**request, "phase": phase, "error": error})
        path = state.request_file(self.root)
        if state.read_request(self.root) == request:
            state.remove(path)
        state.remove(self.journal)

    def recover(self, transaction):
        request = transaction["request"]
        if transaction["committed"]:
            state.remove(self.gate)
            self.finish(request, "updated")
            return
        original = transaction["original"]
        # A failed copy can exhaust disk space. The existing transaction is
        # enough to restore service without writing fresh progress first.
        with suppress(OSError):
            self.report({**request, "phase": "restoring", "error": transaction.get("error")})
        self.deployment.restore(original)
        state.remove(self.gate)
        self.deployment.write_env(original, original)
        self.finish(request, "rolled_back", transaction.get("error"))

    def perform(self, request):
        self.report({**request, "phase": "preparing"})
        target = request["target"]
        transaction = None
        try:
            original = self.deployment.source()
            require(
                state.version_tuple(target) > state.version_tuple(original["tag"]),
                "update_target_changed",
            )
            try:
                latest = fetch_latest()
            except (OSError, ValueError, http.client.HTTPException):
                raise UpdateError("release_check_failed") from None
            require(latest == target, "update_target_changed")
            image = self.deployment.prepare_image(target)
            self.deployment.probe_image(image)
            self.deployment.check_space(original)
            # Recheck the exact source configuration after potentially slow I/O.
            require(self.deployment.source() == original, "deployment_changed")
            candidate = self.deployment.candidate(original, target, image, request["id"])
            transaction = {
                "request": request,
                "original": original,
                "candidate": candidate,
                "committed": False,
            }
            state.write_json(self.journal, transaction, limit=JOURNAL_LIMIT - 256)
            state.write_bytes(self.gate, b"maintenance\n", mode=0o644)
            self.report({**request, "phase": "switching"})
            self.deployment.stop()
            self.deployment.copy(original, candidate)
            self.deployment.start(candidate, original)
            self.report({**request, "phase": "checking"})
            self.deployment.wait(candidate)
            state.write_json(self.journal, {**transaction, "committed": True})
        except Exception as error:
            reason = str(error) if isinstance(error, UpdateError) else "update_preparation_failed"
            durable = state.read_json(self.journal, limit=JOURNAL_LIMIT) if transaction else None
            if durable is None:
                self.finish(request, "failed", reason)
                return
            durable["error"] = reason
            with suppress(OSError):
                state.write_json(self.journal, durable)
            self.recover(durable)
            return
        self.recover({**transaction, "committed": True})

    def tick(self):
        transaction = state.read_json(self.journal, limit=JOURNAL_LIMIT)
        if transaction is not None:
            self.recover(transaction)
            return
        previous = state.read_json(self.status) or {}
        job = previous.get("job")
        request = state.read_request(self.root)
        if request is not None:
            if (
                job
                and job["id"] == request["id"]
                and job["phase"] in {"updated", "rolled_back", "failed"}
            ):
                state.remove(state.request_file(self.root))
            else:
                self.perform(request)
                return
        self.report(job)


def run_worker():
    os.umask(0o077)
    root = Path("/updates")
    work = Path("/update-state")
    root.mkdir(exist_ok=True, mode=0o755)
    work.mkdir(exist_ok=True, mode=0o700)
    require(not root.is_symlink() and not work.is_symlink() and not root.stat().st_mode & 0o022)
    require(root.stat().st_uid == 0 and work.stat().st_uid == 0 and not work.stat().st_mode & 0o022)
    root.chmod(0o755)
    work.chmod(0o700)
    lock = work / "worker.lock"
    descriptor = os.open(lock, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        requests = root / "requests"
        requests.mkdir(exist_ok=True, mode=0o700)
        require(not requests.is_symlink())
        os.chown(requests, 1000, 1000)
        requests.chmod(0o700)
        deployment = Deployment(os.environ["CMH_UPDATE_PROJECT"], Path("/deployment"), work)
        worker = Worker(deployment, root, work)
        while True:
            try:
                worker.tick()
            except Exception:
                # A recoverable Docker or disk failure must not discard the
                # journal, or let the provisional Hub accept requests.
                time.sleep(10)
            else:
                time.sleep(3)
