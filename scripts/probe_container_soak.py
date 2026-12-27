"""Run *inside a disposable new Hub only*. Emit counters, never credentials or bodies."""

import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from cloud_memory_hub.admin_credentials import initial_admin_setup_proof
from cloud_memory_hub.events import prepare_event
from cloud_memory_hub.privacy import CredentialFilter

BASE = "http://localhost:8800"


def call(path, key=None, body=None, method=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    else:
        headers["Origin"] = BASE
    request = Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        method=method,
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=25) as reply:
            return json.load(reply)
    except HTTPError as err:
        with err:
            raise RuntimeError(f"http_{err.code}_{path.split('/')[-1]}") from None


class Model(BaseHTTPRequestHandler):
    """Return deterministic Messages replies, retaining no request bodies."""

    calls = Counter()
    lock = threading.Lock()

    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/messages":
            self.send_error(404)
            return
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        txt = json.dumps(data.get("messages", []))
        ids = re.findall(r"SOAK-[0-9]+-[0-9]+", txt)
        marker = ids[-1] if ids else "sample"
        note = {
            "content": f"The synthetic batch {marker} uses a dedicated checkpoint.",
            "owner": "user",
            "tags": ["batch"],
        }
        if "memory_probe" in txt:
            kind, answer = "probe", {"memory_probe": True}
        elif "SUPERSEDE" in txt and "ADD" in txt:
            kind, answer = "reconcile", [{"op": "ADD", **note}]
        elif "search queries" in txt and "Extract durable" not in txt:
            kind, answer = "query", [marker]
        else:
            kind, answer = "extract", {"memory": [note], "intentions": [], "basic_info": {}}
        with self.lock:
            self.calls[kind] += 1
        result = {
            "id": "msg_synthetic",
            "model": "synthetic-model",
            "type": "message",
            "role": "assistant",
            "content": [{"type": "text", "text": json.dumps(answer)}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 6},
        }
        payload = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def init():
    if os.environ.get("CMH_DISPOSABLE_FIXTURE") != "soak" or not __debug__:
        raise RuntimeError("Disposable container with assertions required")
    admin = Path("/config/admin-token").read_text().strip()
    proof = initial_admin_setup_proof(admin)
    if not proof or call("/hub/v1/projects", admin)["projects"]:
        raise RuntimeError("An empty, newly initialized container is required")
    admin = secrets.token_urlsafe(48)
    call(
        "/hub/setup",
        body={
            "password": "admin",  # pragma: allowlist secret -- documented bootstrap password
            "proof": proof,
            "new_credential": admin,
            "confirm_credential": admin,
        },
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = "/api/v1/model-profiles"
    profile = call(
        root,
        admin,
        dict(
            name="Offline synthetic soak",
            provider_kind="anthropic",
            base_url="http://127.0.0.1:" + str(server.server_port),
            model="synthetic-model",
            api_key=secrets.token_urlsafe(36),
            max_concurrency=2,
            timeout_seconds=20,
        ),
    )
    ref = root + "/" + profile["profile_id"]
    probe = call(ref + "/probe", admin, method="POST")
    assert probe["capabilities"]["model_available"]
    assert call(ref + "/activate", admin, method="POST")["is_active"]
    scope = call("/hub/v1/projects", admin, {"display_name": "Synthetic container soak"})[
        "project_id"
    ]
    clients = []
    for idx in range(2):
        issued = call("/hub/v1/devices", admin, {"display_name": f"Synthetic device {idx}"})
        key = issued["credential"]
        device = issued["device"]["device_id"]
        instance = call("/hub/v1/session", key)["instance_id"]
        call(
            "/hub/v1/devices/" + device + "/grants",
            admin,
            {
                "expected_revision": 1,
                "grants": [
                    {
                        "scope_id": scope,
                        "permissions": ["events:write", "history:read", "memory:read"],
                    }
                ],
            },
            "PUT",
        )
        source = call(
            "/hub/v1/sources",
            admin,
            dict(
                display_name=f"Synthetic source {idx}",
                adapter_id="reference.extra-agent",
                scope_id=scope,
                device_id=device,
            ),
        )["source_id"]
        clients.append(
            (key, dict(device_id=device, scope_id=scope, instance_id=instance, source_id=source))
        )
    return server, clients


def event(client, idx, n):
    key, identity = client
    raw = dict(
        **identity,
        revision=1,
        kind="conversation_turn",
        event_id=str(uuid4()),
        record_id=str(uuid4()),
        conversation_id=str(uuid4()),
        content={
            "messages": [
                {
                    "role": "user",
                    "text": f"Remember to retain the checkpoint for synthetic run SOAK-{idx}-{n}.",
                },
                {"role": "assistant", "text": f"Confirmed checkpoint SOAK-{idx}-{n}."},
            ]
        },
    )
    return prepare_event(raw, CredentialFilter()).model_dump(mode="json")


def write(client, idx, n):
    record = event(client, idx, n)
    r = call("/hub/v1/events", client[0], record)
    assert r["status"] == "accepted"
    if n % 10 == 0:
        replay = call("/hub/v1/events", client[0], record)
        assert r["receipt_id"] == replay["receipt_id"]


def read(client, kind):
    return call("/hub/v1/" + kind, client[0], dict(scope_id=client[1]["scope_id"], limit=3))


busy = Counter()


def sql(path, query):
    db = sqlite3.connect("file:" + path + "?mode=ro", uri=True, timeout=0)
    try:
        for i in range(501):
            try:
                return db.execute(query).fetchall()
            except sqlite3.OperationalError as e:
                if (
                    e.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
                    or i == 500
                ):
                    raise
                busy["read_lock_retries"] += 1
                time.sleep(0.01)
    finally:
        db.close()


def counters():
    start = time.monotonic()
    jobs = dict(
        sql(
            "/data/one-memory.sqlite3",
            "SELECT state,COUNT(*) FROM memory_write_jobs GROUP BY state",
        )
    )
    receipts = sql("/config/remote-access.sqlite3", "SELECT count(*) FROM cmh_event_receipts")[0][0]
    with Model.lock:
        model = dict(Model.calls)
    return dict(
        busy=dict(busy),
        queue=jobs,
        receipts=receipts,
        model=model,
        sqlite_read_ms=round(1000 * (time.monotonic() - start), 2),
    )


def run(clients, duration, interval):
    start = time.monotonic()
    errors = Counter()
    lock = threading.Lock()

    def measure(key, func, *args):
        t = time.monotonic()
        try:
            result = func(*args)
            return (
                key,
                round(1000 * (time.monotonic() - t), 2),
                len(result.get("items", [])) if result else None,
            )
        except Exception as e:
            reason = type(e).__name__
            if isinstance(e, RuntimeError) and str(e).startswith("http_"):
                reason = str(e)
            with lock:
                errors[key + "_" + reason] += 1
            return (key, None, None)

    with ThreadPoolExecutor(max_workers=6) as pool:
        n = 0
        while True:
            t = time.monotonic()
            tasks = [pool.submit(measure, "write", write, c, i, n) for i, c in enumerate(clients)]
            tasks += [
                pool.submit(measure, k, read, clients[n % 2], k)
                for k in ("sessions/recent", "memories/list")
            ]
            readings = [f.result() for f in tasks]
            info = counters()
            print(
                json.dumps(
                    dict(
                        time=int(time.time()),
                        elapsed=round(t - start, 2),
                        round=n,
                        readings=readings,
                        errors=dict(errors),
                        **info,
                    )
                ),
                flush=True,
            )
            if t - start >= duration:
                break
            n += 1
            time.sleep(max(0, start + n * interval - time.monotonic()))
        for _ in range(60):
            time.sleep(3)
            info = counters()
            if info["receipts"] == info["queue"].get("completed", 0):
                break
        recalled = read(clients[0], "memories/list")
        if not any("SOAK-" in row["content"] for row in recalled["items"]):
            errors["missing_extraction"] += 1
        print(
            json.dumps(
                {
                    "final": True,
                    "elapsed": round(time.monotonic() - start, 2),
                    "errors": dict(errors),
                    **info,
                }
            ),
            flush=True,
        )


if __name__ == "__main__":
    server, clients = init()
    try:
        run(clients, int(sys.argv[1]), int(sys.argv[2]))
    finally:
        server.shutdown()
        server.server_close()
