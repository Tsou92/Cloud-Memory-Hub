"""Verify synthetic state in the private Compose project of smoke_managed_updates."""

import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from cloud_memory_hub.events import prepare_event
from cloud_memory_hub.privacy import CredentialFilter

STATE = Path("/config/update-test-device.json")
EVENTS = "/hub/v1/events"


def request(path, credential, body=None, method=None, *, expected_error=None):
    req = Request(
        "http://127.0.0.1:8800" + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Authorization": "Bearer " + credential,
            "Content-Type": "application/json",
            "Host": os.environ["CMH_PUBLIC_ORIGIN"].removeprefix("http://"),
        },
    )
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=30) as response:
            assert expected_error is None, "Suppressed event was accepted"
            return json.load(response)
    except HTTPError as error:
        with error:
            if (
                expected_error
                and error.code == 409
                and json.load(error)["detail"] == expected_error
            ):
                return None
            raise RuntimeError(f"Unexpected fixture HTTP status {error.code}") from None


def seed():
    admin = Path("/config/admin-token").read_text().strip()
    project = request("/hub/v1/projects", admin, {"display_name": "Update smoke"})
    scope = project["project_id"]
    issued = request("/hub/v1/devices", admin, {"display_name": "Disposable peer"})
    device = issued["device"]["device_id"]
    credential = issued["credential"]
    request(
        f"/hub/v1/devices/{device}/grants",
        admin,
        {
            "expected_revision": 1,
            "grants": [{"scope_id": scope, "permissions": ["events:write", "history:read"]}],
        },
        "PUT",
    )
    source = request(
        "/hub/v1/sources",
        admin,
        {
            "scope_id": scope,
            "device_id": device,
            "adapter_id": "synthetic.update",
            "display_name": "Disposable source",
        },
    )
    instance = request("/hub/v1/session", credential)["instance_id"]

    def upload(text):
        raw = {
            "instance_id": instance,
            "device_id": device,
            "source_id": source["source_id"],
            "scope_id": scope,
            **{name: str(uuid4()) for name in ("conversation_id", "record_id", "event_id")},
            "revision": 1,
            "kind": "conversation_turn",
            "content": {"messages": [{"role": "user", "text": text}]},
        }
        event = prepare_event(raw, CredentialFilter()).model_dump(mode="json")
        receipt = request(EVENTS, credential, event)
        assert receipt["processing_state"] == "pending"
        return event, receipt["receipt_id"]

    forgotten, first = upload("Synthetic obsolete plan for a ceramic workshop.")
    pending, second = upload("Retain the synthetic airport timetable in the delivery queue.")
    body = {"scope_id": scope, "action": "forget", "record_ids": ["cmhe:" + first]}
    preview = request("/hub/v1/governance/preview", admin, body)
    result = request(
        "/hub/v1/governance/execute",
        admin,
        {**body, "expected_view": preview["view_digest"], "operation_id": str(uuid4())},
    )
    assert result["state"] == "completed"
    STATE.touch(mode=0o600, exist_ok=False)
    STATE.write_text(json.dumps([credential, forgotten, pending, second]))


def verify():
    credential, forgotten, pending, receipt_id = json.loads(STATE.read_text())
    session = request("/hub/v1/session", credential)
    assert session["instance_id"] == pending["instance_id"]
    assert session["device"]["device_id"] == pending["device_id"]
    request(
        EVENTS,
        credential,
        {**forgotten, "event_id": str(uuid4()), "revision": 2},
        expected_error="governance_source_suppressed",
    )
    # Replaying a lost acknowledgement must find the same pending job.
    stored = request(f"{EVENTS}/{pending['event_id']}", credential)
    assert stored["receipt_id"] == receipt_id and stored["processing_state"] == "pending"
    assert request(EVENTS, credential, pending) == stored
    history = request(
        "/hub/v1/history/get",
        credential,
        {"scope_id": pending["scope_id"], "record_id": "cmhe:" + receipt_id},
    )
    assert pending["content"]["messages"][0]["text"] in history["items"][0]["content"]
    evidence = [session["device"]["grants"], stored, history["items"]]
    print(hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest())


if __name__ == "__main__":
    if Path("/data/cmh-update-smoke.txt").read_text() != "original":
        raise RuntimeError("Disposable fixture required")
    if sys.argv[1] == "seed":
        seed()
    verify()
