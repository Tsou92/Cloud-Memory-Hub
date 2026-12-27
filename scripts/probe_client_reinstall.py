"""FR-06/FR-09/FR-11: reinstall a verified client twice in a disposable directory.

Run with the Hub Python and a trusted, extracted release. Pass the client
manifest_sha256 from the independently verified release metadata. No daily
client, configuration, launch service or existing outbox is used.
"""

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from client_distribution.install import digest, verify
from probe_agent_access import device_config
from probe_claude_recall import LiveHub


def install(distribution, target):
    subprocess.run(
        [sys.executable, "-I", distribution / "install.py", "--target", target],
        check=True,
        timeout=900,
        stdout=subprocess.DEVNULL,
    )
    if sys.platform == "win32":
        return target / "venv/Scripts/python.exe"
    return target / "venv/bin/python"


def rows(database, query):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        return db.execute(query).fetchall()


def exercise(root, distribution, hub):
    scope = hub.call(
        "/hub/v1/projects",
        method="POST",
        status=201,
        body={"display_name": "Synthetic client recovery"},
    )["project_id"]
    target = root / "client"
    python = install(distribution, target)
    settings = device_config(hub, root / "profile", scope, "Recovered device", python=python)
    outbox = settings.parent / "state/outbox.sqlite3"
    events = "SELECT event_id, payload_digest, status, receipt_id FROM events"
    request = {"text": "Synthetic cobalt tile project", "request_id": str(uuid4())}

    def command(operation):
        result = subprocess.run(
            [
                python,
                "-I",
                "-m",
                "cloud_memory_hub.agent_cli",
                "--config-file",
                settings,
                operation,
            ],
            check=True,
            text=True,
            input=json.dumps(request if operation == "remember" else {}),
            capture_output=True,
            timeout=40,
        )
        return json.loads(result.stdout)

    hub.offline = True
    queued = command("remember")
    assert queued["status"] == "queued" and queued["retryable"] and queued["receipt_id"] is None
    before = command("status")
    assert before["queued"] == 1 and before["accepted"] == 0
    (event,) = rows(outbox, events)
    ((payload,),) = rows(outbox, "SELECT payload FROM events")
    payload_digest = hashlib.sha256(payload.encode()).hexdigest()
    assert event == (queued["event_id"], payload_digest, "queued", None)
    receipts = hub.config.config_dir / "remote-access.sqlite3"
    assert not rows(receipts, "SELECT receipt_id FROM cmh_event_receipts")
    connection = settings.with_name("connection.json")
    original = (digest(connection), digest(settings))
    target.rename(root / "previous-install")
    python = install(distribution, target)
    assert (digest(connection), digest(settings)) == original
    assert command("status") == before and rows(outbox, events) == [event]
    hub.offline = False
    for _ in range(2):
        after = command("sync")
        assert after["delivery"] == "attempted" and after["queued"] == 0 and after["accepted"] == 1
    accepted = command("remember")
    assert accepted["status"] == "accepted" and accepted["event_id"] == queued["event_id"]
    receipt = accepted["receipt_id"]
    assert receipt and rows(outbox, events) == [(*event[:2], "accepted", receipt)]
    assert rows(
        receipts,
        "SELECT event_id, payload_digest, receipt_id FROM cmh_event_receipts",
    ) == [(*event[:2], receipt)]
    assert rows(
        hub.config.data_dir / "one-memory.sqlite3", "SELECT job_id FROM memory_write_jobs"
    ) == [(receipt,)]
    (item,) = command("recent")["items"]
    assert request["text"] in item["content"]


def probe(distribution, expected_digest):
    if not __debug__:
        raise RuntimeError("probe_requires_assertions")
    if digest(distribution / "manifest.json") != expected_digest:
        raise ValueError("client_manifest_digest_mismatch")
    manifest = verify(distribution)
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="cmh-reinstall-") as private:
        root = Path(private).resolve()
        with closing(LiveHub(root)) as hub:
            exercise(root, distribution, hub)
    return {
        "status": "passed",
        "release": manifest["release"],
        "platform": manifest["platform"],
        "architecture": manifest["architecture"],
        "restored_events": 1,
        "receipts": 1,
        "jobs": 1,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(probe(args.distribution.resolve(), args.manifest_sha256)))
