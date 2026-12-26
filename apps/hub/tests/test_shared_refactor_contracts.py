"""Characterization contracts for #77 (ENG-01) shared archive, permission, and config logic."""

from __future__ import annotations

import ast
import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from cloud_memory_hub import (
    __main__ as hub_main,
)
from cloud_memory_hub import (
    backup_restore,
    backup_store,
    input_context,
    reconcile_evidence,
)
from cloud_memory_hub.automatic_memory import AUTOMATIC_PERMISSIONS
from cloud_memory_hub.config import HubConfig
from cloud_memory_hub.console_dashboard import _connections
from cloud_memory_hub.input_context import (
    InputContext,
    check_context,
    commit_context,
    initialize_context,
    stored_context,
)
from cloud_memory_hub.onboarding import connect
from cloud_memory_hub.reconcile_evidence import (
    check_inputs,
    commit_inputs,
    digest,
    encode,
    initialize_inputs,
    stored_inputs,
)
from cloud_memory_hub.remote_access import (
    PROJECT_ACCESS_PERMISSIONS,
    AccessError,
    ScopeGrant,
    has_any_project_permission,
    has_full_project_permissions,
    has_project_access,
)
from cloud_memory_hub.remote_pairing import PAIRING_PERMISSIONS
from cloud_memory_hub.transport import RemoteConnection, TransportError, verify_connection
from cryptography.fernet import Fernet


def _inputs_db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE cmh_event_outcomes(receipt_id TEXT PRIMARY KEY)")
    return db


def _context_db() -> sqlite3.Connection:
    db = _inputs_db()
    db.execute(
        "CREATE TABLE cmh_event_receipts(receipt_id TEXT PRIMARY KEY, request_id TEXT NOT NULL)"
    )
    return db


def _write_private(path: Path, data: bytes, mode: int = 0o600) -> Path:
    path.write_bytes(data)
    path.chmod(mode)
    return path


def _make_config_dirs(tmp_path: Path, *, mode: int = 0o600, symlink: bool = False):
    data_dir = tmp_path / "data"
    config_dir = tmp_path / "config"
    governance_dir = tmp_path / "governance"
    for directory in (data_dir, config_dir, governance_dir):
        directory.mkdir(mode=0o700)
    token = "a" * 40
    key = Fernet.generate_key()
    if symlink:
        real_token = _write_private(tmp_path / "real-token", (token + "\n").encode(), 0o600)
        (config_dir / "admin-token").symlink_to(real_token)
    else:
        _write_private(config_dir / "admin-token", f"  {token}\n".encode(), mode)
    _write_private(config_dir / "encryption-key", key + b"\n", 0o600)
    return data_dir, config_dir, governance_dir, token, key


def test_reconcile_inputs_archive_contract(monkeypatch):
    request = SimpleNamespace(user_id="scope", request_id="now")
    value = {"variant": "w", "capture": None}

    with _inputs_db() as db:
        db.execute("CREATE TABLE cmh_event_inputs(receipt_id TEXT)")
        with pytest.raises(AccessError) as error:
            initialize_inputs(db)
        assert (error.value.code, error.value.status) == ("lineage_inputs_store_unrecognized", 503)

    with _inputs_db() as db:
        initialize_inputs(db)
        check_inputs(db)
        assert stored_inputs(db, "missing", request) is None
        commit_inputs(db, "r1", value, request)
        assert stored_inputs(db, "r1", request) == value
        commit_inputs(db, "r1", value, request)
        with pytest.raises(ValueError, match="^lineage_inputs_changed$"):
            commit_inputs(db, "r1", {"variant": "c", "capture": None}, request)

        encoded = encode(value)
        db.execute("INSERT INTO cmh_event_inputs VALUES (?,?,?)", ("bad-digest", encoded, "0" * 64))
        with pytest.raises(ValueError, match="^lineage_inputs_digest_invalid$"):
            stored_inputs(db, "bad-digest", request)

        noncanonical = '{"variant":"w","capture":null}'
        db.execute(
            "INSERT INTO cmh_event_inputs VALUES (?,?,?)",
            ("bad-enc", noncanonical, digest(noncanonical)),
        )
        with pytest.raises(ValueError, match="^lineage_inputs_encoding_invalid$"):
            stored_inputs(db, "bad-enc", request)

        monkeypatch.setattr(reconcile_evidence, "MAX_BYTES", 8)
        with pytest.raises(ValueError, match="^lineage_inputs_limit$"):
            commit_inputs(db, "r2", value, request)
        with pytest.raises(ValueError, match="^lineage_inputs_digest_invalid$"):
            stored_inputs(db, "r1", request)

        db.execute("UPDATE cmh_inputs_schema SET version=2")
        with pytest.raises(AccessError) as error:
            check_inputs(db)
        assert (error.value.code, error.value.status) == (
            "lineage_inputs_store_version_unsupported",
            503,
        )


def test_input_context_archive_contract(monkeypatch):
    context = InputContext("chat", "unobserved", (), "unobserved", ())
    other = InputContext("productivity", "unobserved", (), "unobserved", ())

    with _context_db() as db:
        db.execute("CREATE TABLE cmh_event_contexts(receipt_id TEXT)")
        with pytest.raises(AccessError) as error:
            initialize_context(db)
        assert (error.value.code, error.value.status) == (
            "lineage_context_store_unrecognized",
            503,
        )

    with _context_db() as db:
        initialize_context(db)
        check_context(db)
        columns = db.execute("PRAGMA index_info(cmh_context_requests)").fetchall()
        assert [row[2] for row in columns] == ["request_id"]
        assert stored_context(db, "missing") is None

        calls = []

        def record_parents(_db, ctx, event):
            calls.append((ctx, event))
            return frozenset()

        monkeypatch.setattr(input_context, "context_parents", record_parents)
        commit_context(db, "r1", context, "evt-1")
        assert calls == [(context, "evt-1")]
        assert stored_context(db, "r1") == context
        commit_context(db, "r1", context, "evt-1")
        assert len(calls) == 2

        with pytest.raises(ValueError, match="^lineage_context_changed$"):
            commit_context(db, "r1", other, "evt-1")

        def fail_parents(_db, _ctx, _event):
            raise RuntimeError("parents_failed")

        monkeypatch.setattr(input_context, "context_parents", fail_parents)
        with pytest.raises(RuntimeError, match="parents_failed"):
            commit_context(db, "r2", context, "evt-2")
        assert stored_context(db, "r2") is None

        noncanonical = json.dumps(
            {
                "scene": "chat",
                "history_status": "unobserved",
                "history_request_ids": [],
                "chain_status": "unobserved",
                "chain_round_ids": [],
            },
            indent=2,
        )
        db.execute(
            "INSERT INTO cmh_event_contexts VALUES (?,?,?)",
            ("bad-enc", noncanonical, digest(noncanonical)),
        )
        with pytest.raises(ValueError, match="^lineage_context_invalid$"):
            stored_context(db, "bad-enc")

        db.execute(
            "INSERT INTO cmh_event_contexts VALUES (?,?,?)",
            ("bad-digest", context.encode(), "f" * 64),
        )
        with pytest.raises(ValueError, match="^lineage_context_digest_invalid$"):
            stored_context(db, "bad-digest")

        monkeypatch.setattr(input_context, "MAX_CONTEXT_BYTES", 8)
        with pytest.raises(ValueError, match="^lineage_context_digest_invalid$"):
            stored_context(db, "r1")

        db.execute("DROP INDEX cmh_context_requests")
        with pytest.raises(AccessError) as error:
            check_context(db)
        assert (error.value.code, error.value.status) == ("lineage_context_index_invalid", 503)

        db.execute("UPDATE cmh_context_schema SET version=9")
        with pytest.raises(AccessError) as error:
            check_context(db)
        assert (error.value.code, error.value.status) == (
            "lineage_context_store_version_unsupported",
            503,
        )


def test_console_dashboard_counts_any_project_permission():
    scope = str(uuid4())
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE devices(device_id TEXT PRIMARY KEY, status TEXT)")
        db.execute("CREATE TABLE grants(device_id TEXT, scope_id TEXT, permissions TEXT)")
        db.execute("CREATE TABLE cmh_computer_assignments(device_id TEXT, computer_id TEXT)")
        db.execute(
            "CREATE TABLE cmh_sources(source_id TEXT, device_id TEXT, scope_id TEXT, status TEXT)"
        )
        rows = [
            ("d-write", "active", ["events:write"]),
            ("d-mem", "active", ["memory:read"]),
            ("d-hist", "active", ["history:read"]),
            ("d-sync", "active", ["sync:read"]),
            ("d-revoked", "revoked", ["events:write", "history:read", "memory:read"]),
        ]
        for device_id, status, perms in rows:
            db.execute("INSERT INTO devices VALUES (?,?)", (device_id, status))
            db.execute("INSERT INTO grants VALUES (?,?,?)", (device_id, scope, json.dumps(perms)))
            db.execute(
                "INSERT INTO cmh_sources VALUES (?,?,?,?)",
                (f"src-{device_id}", device_id, scope, "active"),
            )
        connections, computers = _connections(db, scope)
    assert connections == {"device_connections": 3, "agent_connections": 3}
    assert computers == {"authorized": 0, "unassigned_connections": 3}


@pytest.mark.parametrize(
    "missing",
    ["events:write", "history:read", "memory:read", None],
)
def test_transport_verify_connection_requires_all_three_permissions(missing):
    scope_id = str(uuid4())
    source_id = str(uuid4())
    instance_id = str(uuid4())
    device_id = str(uuid4())
    token = f"cmhdev_v1_{device_id}_{'b' * 43}"
    connection = RemoteConnection(
        schema_version=1,
        origin="https://nas.example.test",
        instance_id=instance_id,
        device_id=device_id,
        credential=token,
    )
    all_perms = ["events:write", "history:read", "memory:read"]
    perms = [p for p in all_perms if p != missing]

    def _json_response(payload: dict) -> httpx.Response:
        body = json.dumps(payload).encode("utf-8")
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(body),
        )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/hub/v1/session":
            return _json_response(
                {
                    "protocol_version": 1,
                    "instance_id": instance_id,
                    "features": ["device_identity", "event_upload", "source_preflight"],
                    "device": {
                        "device_id": device_id,
                        "status": "active",
                        "grants": [{"scope_id": scope_id, "permissions": perms}],
                    },
                }
            )
        if request.url.path == f"/hub/v1/sources/{source_id}/access":
            return _json_response(
                {
                    "protocol_version": 1,
                    "instance_id": instance_id,
                    "device_id": device_id,
                    "scope_id": scope_id,
                    "source_id": source_id,
                    "allowed": True,
                }
            )
        return httpx.Response(404, stream=httpx.ByteStream(b""))

    transport = httpx.MockTransport(handler)
    if missing is None:
        result = asyncio.run(
            verify_connection(
                connection, scope_id=scope_id, source_id=source_id, transport=transport
            )
        )
        assert result == {
            "status": "authorized",
            "checked": "session_and_source",
            "scope_id": scope_id,
        }
    else:
        with pytest.raises(TransportError) as error:
            asyncio.run(
                verify_connection(
                    connection, scope_id=scope_id, source_id=source_id, transport=transport
                )
            )
        assert error.value.code == "source_permission_required"


def test_permission_constants_and_standalone_connect_contract():
    assert AUTOMATIC_PERMISSIONS == PROJECT_ACCESS_PERMISSIONS
    assert PAIRING_PERMISSIONS == AUTOMATIC_PERMISSIONS
    assert connect.PROJECT_ACCESS_PERMISSIONS == PROJECT_ACCESS_PERMISSIONS

    assert has_any_project_permission(("events:write",))
    assert has_any_project_permission(("history:read",))
    assert has_any_project_permission(("memory:read",))
    assert not has_any_project_permission(("sync:read",))
    assert not has_full_project_permissions(("events:write", "memory:read"))
    assert has_full_project_permissions(PROJECT_ACCESS_PERMISSIONS)

    scope_id = str(uuid4())
    other_scope = str(uuid4())
    assert has_project_access(
        [ScopeGrant(scope_id=scope_id, permissions=PROJECT_ACCESS_PERMISSIONS)],
        scope_id,
    )
    assert has_project_access(
        [{"scope_id": scope_id, "permissions": list(PROJECT_ACCESS_PERMISSIONS)}],
        scope_id,
    )
    assert not has_project_access(
        [{"scope_id": scope_id, "permissions": ["events:write", "memory:read"]}],
        scope_id,
    )
    assert not has_project_access(
        [{"scope_id": other_scope, "permissions": list(PROJECT_ACCESS_PERMISSIONS)}],
        scope_id,
    )
    assert not has_project_access([{"scope_id": scope_id, "permissions": "events:write"}], scope_id)

    connect_path = Path(connect.__file__)
    tree = ast.parse(connect_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("cloud_memory_hub") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("cloud_memory_hub")

    bundle = {
        "instance_id": str(uuid4()),
        "device_id": str(uuid4()),
        "scope_id": str(uuid4()),
        "source_id": str(uuid4()),
    }

    class PartialRemote:
        def request(self, path, *, token, payload=None):
            assert path == "/hub/v1/session"
            return {
                "protocol_version": 1,
                "instance_id": bundle["instance_id"],
                "features": ["device_identity", "event_upload", "source_preflight"],
                "device": {
                    "device_id": bundle["device_id"],
                    "status": "active",
                    "grants": [
                        {
                            "scope_id": bundle["scope_id"],
                            "permissions": ["events:write", "memory:read"],
                        }
                    ],
                },
            }

    with pytest.raises(connect.ConnectError, match="^remote_session_invalid$"):
        connect.verify_remote(PartialRemote(), bundle, "tok")


@pytest.mark.parametrize("target", ["direct", "restore", "store", "activate", "preview", "migrate"])
def test_offline_hub_config_paths_load_private_files_with_localhost_origin(
    tmp_path, monkeypatch, target
):
    data_dir, config_dir, governance_dir, token, key = _make_config_dirs(tmp_path)
    monkeypatch.setenv("CMH_PUBLIC_ORIGIN", "https://ignored.example.test")
    monkeypatch.setenv("CMH_DATA_DIR", str(data_dir))
    monkeypatch.setenv("CMH_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CMH_GOVERNANCE_DIR", str(governance_dir))

    captured = _run_offline_target(
        monkeypatch, target, tmp_path, data_dir, config_dir, governance_dir
    )
    assert captured.public_origin == "http://localhost:8800"
    assert captured.data_dir == data_dir
    assert captured.config_dir == config_dir
    assert captured.governance_dir == governance_dir
    assert captured.admin_token == token
    assert captured.encryption_key == key


@pytest.mark.parametrize("target", ["direct", "restore", "store", "activate", "preview", "migrate"])
@pytest.mark.parametrize("bad_kind", ["mode", "symlink"])
def test_offline_hub_config_paths_reject_non_private_credentials(
    tmp_path, monkeypatch, target, bad_kind
):
    data_dir, config_dir, governance_dir, _, _ = _make_config_dirs(
        tmp_path, mode=0o644 if bad_kind == "mode" else 0o600, symlink=bad_kind == "symlink"
    )
    monkeypatch.setenv("CMH_DATA_DIR", str(data_dir))
    monkeypatch.setenv("CMH_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CMH_GOVERNANCE_DIR", str(governance_dir))

    expected = ValueError if bad_kind == "mode" else OSError
    with pytest.raises(expected):
        _run_offline_target(monkeypatch, target, tmp_path, data_dir, config_dir, governance_dir)


def _run_offline_target(monkeypatch, target, tmp_path, data_dir, config_dir, governance_dir):
    if target == "direct":
        return HubConfig.for_offline(data_dir, config_dir, governance_dir)
    if target == "restore":
        return backup_restore._config(data_dir, config_dir, governance_dir)
    if target == "store":
        captured = {}

        def fake_open_authority(config, *, read_only=False):
            captured["config"] = config
            raise RuntimeError("captured")

        monkeypatch.setattr(backup_store, "open_authority", fake_open_authority)
        with pytest.raises(RuntimeError, match="captured"):
            backup_store._authority_metadata(tmp_path)
        return captured["config"]

    captured = {}

    def capture(config, *_args):
        captured["config"] = config
        if target == "migrate":
            return 0
        return {"ok": True}

    if target == "activate":
        from cloud_memory_hub import governance_diagnostic_maintenance

        monkeypatch.setattr(governance_diagnostic_maintenance, "activate_file_coverage", capture)
        argv = ["cloud-memory-hub", "activate-file-coverage", "--writers-stopped"]
    elif target == "preview":
        from cloud_memory_hub import governance_diagnostic_maintenance

        monkeypatch.setattr(governance_diagnostic_maintenance, "preview_diagnostic_repair", capture)
        argv = [
            "cloud-memory-hub",
            "diagnostic-preview",
            "--writers-stopped",
            "--operation-id",
            "op-1",
        ]
    else:
        from contextlib import nullcontext

        from cloud_memory_hub import original_archive

        monkeypatch.setattr(original_archive, "migrate_originals", capture)
        monkeypatch.setattr(hub_main, "StorageLease", lambda *_a: nullcontext())
        argv = ["cloud-memory-hub", "migrate-originals", "--writers-stopped"]

    monkeypatch.setattr(sys, "argv", argv)
    os.environ.setdefault("CMH_CONFIG_DIR", str(config_dir))
    hub_main._main()
    return captured["config"]
