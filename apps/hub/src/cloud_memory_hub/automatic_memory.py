"""Device enrollment and authorized repository routes for ADR-0082."""

import hashlib
import json
import re
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cloud_memory_hub.automatic_contract import (
    AUTOMATIC_SOURCE_PREFIX,
    MAX_REPOSITORY_ROUTES,
    REPOSITORY_FIELD,
    REPOSITORY_ROUTE_CHANGED,
    AutomaticAdapter,
)
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.remote_access import (
    PROJECT_ACCESS_PERMISSIONS,
    AccessError,
    GrantRequest,
    _now,
    has_full_project_permissions,
)
from cloud_memory_hub.remote_ingest import SourceRegistration

AUTOMATIC_MODE = "device"
AUTOMATIC_PERMISSIONS = PROJECT_ACCESS_PERMISSIONS
_ADAPTER_NAMES = {
    "claude-code": "Claude Code",
    "codex": "Codex",
    "deepseek-harness": "DeepSeek Harness",
    "opencode": "OpenCode",
    "hermes": "Hermes",
    "workbuddy": "WorkBuddy",
    "antigravity": "Antigravity",
    "cursor": "Cursor",
    "windsurf": "Windsurf",
}
_AUTHORITY_TABLES = ("cmh_auto_space", "cmh_auto_projects", "cmh_auto_devices")
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS cmh_auto_space (
        id INTEGER PRIMARY KEY CHECK(id=1), scope_id TEXT NOT NULL REFERENCES projects(project_id)
    )""",
    """CREATE TABLE IF NOT EXISTS cmh_auto_projects (
        repository_key TEXT PRIMARY KEY, scope_id TEXT NOT NULL REFERENCES projects(project_id)
    )""",
    """CREATE TABLE IF NOT EXISTS cmh_auto_devices (
        device_id TEXT PRIMARY KEY REFERENCES devices(device_id)
    )""",
    """CREATE TABLE IF NOT EXISTS cmh_auto_status (
        device_id TEXT NOT NULL REFERENCES devices(device_id), adapter TEXT NOT NULL,
        installed INTEGER NOT NULL, reported_at TEXT NOT NULL, queued INTEGER NOT NULL,
        last_hook_at TEXT, last_recall TEXT, last_receipt_at TEXT,
        PRIMARY KEY(device_id, adapter)
    )""",
    """CREATE TABLE IF NOT EXISTS cmh_auto_pairings (
        pairing_id TEXT PRIMARY KEY REFERENCES cmh_pairings(pairing_id), scope_ids TEXT NOT NULL
    )""",
)


class RepositoryRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)
    scope_id: str
    repository_key: str = Field(pattern=r"^[a-f0-9]{64}$", min_length=64, max_length=64)

    @field_validator("scope_id")
    @classmethod
    def project_scope(cls, value):
        return canonical_uuid(value)


class AutomaticRoutesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    adapter: AutomaticAdapter


class AutomaticStatusReport(AutomaticRoutesRequest):
    action: Literal["installed", "disabled", "prompt", "stop"]
    queued: int = Field(strict=True, ge=0, le=2**31 - 1)
    recall: Literal["empty", "retrieved", "partial", "denied", "unavailable"] | None = None
    receipt_event_id: str | None = None

    @field_validator("receipt_event_id")
    @classmethod
    def event_identity(cls, value):
        return canonical_uuid(value) if value is not None else None


class AutomaticDeliveryReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, hide_input_in_errors=True)
    queued: int = Field(ge=0, le=2**31 - 1)
    receipt_event_ids: list[str] = Field(max_length=32)

    @field_validator("receipt_event_ids")
    @classmethod
    def event_identities(cls, values):
        return [canonical_uuid(value) for value in values]


def _initialize(db, *, include_invitations=True):
    for statement in _SCHEMA if include_invitations else _SCHEMA[:-1]:
        db.execute(statement)


def preserve_automatic_authority(live, staged):
    """Restore reads the current auto-enrollment policy, never an old policy."""
    live_tables = {
        row[0] for row in live.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    staged_tables = {
        row[0] for row in staged.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    if not (live_tables | staged_tables).intersection(_AUTHORITY_TABLES):
        return
    _initialize(staged, include_invitations=False)
    staged.execute("DELETE FROM cmh_auto_status")
    for name in _AUTHORITY_TABLES:
        staged.execute(f"DELETE FROM {name}")
        if name in live_tables:
            rows = [tuple(row) for row in live.execute(f"SELECT * FROM {name}")]
            if rows:
                placeholders = ",".join("?" for _ in rows[0])
                staged.executemany(f"INSERT INTO {name} VALUES ({placeholders})", rows)


class AutomaticMemoryStore:
    def __init__(self, ingest, db):
        self.ingest, self.access = ingest, ingest.access
        _initialize(db)

    @staticmethod
    def _scope(db):
        row = db.execute("SELECT scope_id FROM cmh_auto_space WHERE id=1").fetchone()
        return row[0] if row else None

    def ensure_scope(self, db):
        scope_id = self._scope(db)
        if scope_id is None:
            scope_id = str(uuid4())
            db.execute("INSERT INTO projects VALUES (?, ?, ?)", (scope_id, "个人记忆", _now()))
            db.execute("INSERT INTO cmh_auto_space VALUES (1, ?)", (scope_id,))
        return scope_id

    @staticmethod
    def register_invitation(db, pairing_id):
        scope_ids = [
            row[0]
            for row in db.execute("SELECT DISTINCT scope_id FROM cmh_auto_projects ORDER BY 1")
        ]
        db.execute(
            "INSERT INTO cmh_auto_pairings VALUES (?, ?)", (pairing_id, json.dumps(scope_ids))
        )

    @staticmethod
    def invitation_projects(db, pairing_id):
        row = db.execute(
            "SELECT scope_ids FROM cmh_auto_pairings WHERE pairing_id=?", (pairing_id,)
        ).fetchone()
        return tuple(json.loads(row[0])) if row else None

    @staticmethod
    def enable_device(db, device_id):
        db.execute("INSERT OR IGNORE INTO cmh_auto_devices VALUES (?)", (device_id,))

    @staticmethod
    def enabled_device(db, device_id):
        return (
            db.execute("SELECT 1 FROM cmh_auto_devices WHERE device_id=?", (device_id,)).fetchone()
            is not None
        )

    def activate(self, device_id, request):
        with self.ingest._database(writing=True) as db:
            self.access._require_revision(db, device_id, request.expected_revision)
            device = self.access._receipt(db, device_id)
            scope_id = self.ensure_scope(db)
            grants = {grant["scope_id"]: grant["permissions"] for grant in device["grants"]}
            permissions = sorted(set(grants.get(scope_id, ())) | set(AUTOMATIC_PERMISSIONS))
            if grants.get(scope_id) != permissions:
                if scope_id not in grants and len(grants) >= 256:
                    raise AccessError("automatic_device_grant_limit", 409)
                grants[scope_id] = permissions
                device = self.access._replace_grants(
                    db,
                    device_id,
                    GrantRequest(
                        expected_revision=device["revision"],
                        grants=[
                            {"scope_id": scope, "permissions": values}
                            for scope, values in grants.items()
                        ],
                    ),
                )
            self.enable_device(db, device_id)
            return {"device": device, "scope_id": scope_id}

    def register_project(self, request):
        with self.ingest._database(writing=True) as db:
            if (
                request.scope_id == self._scope(db)
                or not db.execute(
                    "SELECT 1 FROM projects WHERE project_id=?", (request.scope_id,)
                ).fetchone()
            ):
                raise AccessError("automatic_project_required", 422)
            row = db.execute(
                "SELECT scope_id FROM cmh_auto_projects WHERE repository_key=?",
                (request.repository_key,),
            ).fetchone()
            if row is not None and row[0] != request.scope_id:
                raise AccessError("automatic_repository_already_assigned", 409)
            if row is None:
                count = db.execute("SELECT count(*) FROM cmh_auto_projects").fetchone()[0]
                if count >= MAX_REPOSITORY_ROUTES:
                    raise AccessError("automatic_repository_limit", 409)
                db.execute(
                    "INSERT INTO cmh_auto_projects VALUES (?, ?)",
                    (request.repository_key, request.scope_id),
                )
            return request.model_dump()

    def list_projects(self):
        with self.ingest._database() as db:
            return [
                dict(row)
                for row in db.execute("SELECT * FROM cmh_auto_projects ORDER BY repository_key")
            ]

    def _device(self, db, credential):
        device = self.access._authenticate(db, credential)
        if not self.enabled_device(db, device["device_id"]):
            raise AccessError("automatic_memory_not_enabled", 403)
        return device

    def _check_repository_scope(self, db, scope_id, repository_key, *, status):
        registered = None
        if repository_key is not None:
            if (
                type(repository_key) is not str
                or re.fullmatch(r"[a-f0-9]{64}", repository_key) is None
            ):
                raise AccessError(REPOSITORY_ROUTE_CHANGED, status)
            registered = db.execute(
                "SELECT scope_id FROM cmh_auto_projects WHERE repository_key=?", (repository_key,)
            ).fetchone()
        expected_scope = registered[0] if registered else self._scope(db)
        if scope_id != expected_scope:
            raise AccessError(REPOSITORY_ROUTE_CHANGED, status)

    def require_event_repository(self, db, event):
        metadata = event.content.get("metadata")
        if (
            event.kind != "conversation_turn"
            or not self.enabled_device(db, event.device_id)
            or not isinstance(metadata, dict)
            or REPOSITORY_FIELD not in metadata
        ):
            raise AccessError(REPOSITORY_ROUTE_CHANGED, 409)
        self._check_repository_scope(db, event.scope_id, metadata[REPOSITORY_FIELD], status=409)

    def require_read_repository(self, credential, scope_id, repository_key):
        with self.ingest._database() as db:
            self._device(db, credential)
            self._check_repository_scope(db, scope_id, repository_key, status=403)

    def routes(self, credential, adapter):
        with self.ingest._database(writing=True) as db:
            device = self._device(db, credential)
            device_id = device["device_id"]
            scope_id = self._scope(db)
            if scope_id is None:
                raise AccessError("automatic_memory_not_enabled", 403)
            allowed = {
                grant["scope_id"]
                for grant in device["grants"]
                if has_full_project_permissions(grant["permissions"])
            }
            bindings = {}
            repositories = []
            rows = db.execute("SELECT * FROM cmh_auto_projects ORDER BY repository_key").fetchall()
            for row in rows:
                project = row["scope_id"]
                if project in allowed and project not in bindings:
                    bindings[project] = self._source(db, device, project, adapter)
                repositories.append(
                    {"repository_key": row["repository_key"], "binding": bindings.get(project)}
                )
            personal = self._source(db, device, scope_id, adapter) if scope_id in allowed else None
            return {
                "schema_version": 1,
                "instance_id": self.access.instance_id,
                "device_id": device_id,
                "device_revision": device["revision"],
                "adapter": adapter,
                "personal": personal,
                "repositories": repositories,
                "global_memory_read": any(
                    grant["scope_id"] == "global" and "memory:read" in grant["permissions"]
                    for grant in device["grants"]
                ),
            }

    def report(self, credential, report):
        with self.ingest._database(writing=True) as db:
            device = self._device(db, credential)
            device_id = device["device_id"]
            now = _now()
            receipt = None
            if report.receipt_event_id is not None:
                receipt = db.execute(
                    "SELECT 1 FROM cmh_event_receipts e "
                    "JOIN cmh_sources s ON s.source_id=e.source_id "
                    "WHERE e.device_id=? AND e.event_id=? AND s.adapter_id=?",
                    (device_id, report.receipt_event_id, AUTOMATIC_SOURCE_PREFIX + report.adapter),
                ).fetchone()
            installed = {"installed": 1, "disabled": 0}.get(report.action)
            last_hook = now if report.action in {"prompt", "stop"} else None
            db.execute(
                """INSERT INTO cmh_auto_status VALUES (?, ?, coalesce(?, 1), ?, ?, ?, ?, ?)
                ON CONFLICT(device_id, adapter) DO UPDATE SET
                    installed=coalesce(?, cmh_auto_status.installed),
                    reported_at=excluded.reported_at, queued=excluded.queued,
                    last_hook_at=coalesce(excluded.last_hook_at, cmh_auto_status.last_hook_at),
                    last_recall=coalesce(excluded.last_recall, cmh_auto_status.last_recall),
                    last_receipt_at=coalesce(
                        excluded.last_receipt_at, cmh_auto_status.last_receipt_at
                    )""",
                (
                    device_id,
                    report.adapter,
                    installed,
                    now,
                    report.queued,
                    last_hook,
                    report.recall,
                    now if receipt else None,
                    installed,
                ),
            )
        return {"status": "recorded"}

    def report_delivery(self, credential, report):
        with self.ingest._database(writing=True) as db:
            device = self._device(db, credential)
            now = _now()
            db.execute(
                """UPDATE cmh_auto_status AS activity
                SET reported_at=?, queued=?, last_receipt_at=CASE WHEN EXISTS (
                    SELECT 1 FROM cmh_event_receipts e JOIN cmh_sources s ON s.source_id=e.source_id
                    WHERE e.device_id=activity.device_id AND s.device_id=e.device_id
                    AND s.adapter_id=? || activity.adapter
                    AND e.event_id IN (SELECT value FROM json_each(?))
                ) THEN ? ELSE last_receipt_at END
                WHERE device_id=?""",
                (
                    now,
                    report.queued,
                    AUTOMATIC_SOURCE_PREFIX,
                    json.dumps(report.receipt_event_ids),
                    now,
                    device["device_id"],
                ),
            )
        return {"status": "recorded"}

    def diagnostics(self):
        with self.ingest._database() as db:
            devices = [
                {"device_id": row[0], "display_name": row[1], "agents": []}
                for row in db.execute(
                    "SELECT d.device_id,d.display_name FROM cmh_auto_devices a JOIN devices d "
                    "ON a.device_id=d.device_id WHERE d.status='active' ORDER BY d.created_at"
                )
            ]
            agents = {device["device_id"]: device["agents"] for device in devices}
            for row in db.execute("SELECT * FROM cmh_auto_status ORDER BY adapter"):
                item = dict(row)
                device_id = item.pop("device_id")
                if device_id in agents:
                    item["installed"] = bool(item["installed"])
                    agents[device_id].append(item)
        return {"devices": devices}

    def _source(self, db, device, scope_id, adapter):
        device_id = device["device_id"]
        adapter_id = AUTOMATIC_SOURCE_PREFIX + adapter
        identity = f"{self.access.instance_id}:{device_id}:{scope_id}:{adapter_id}".encode()
        source_id = str(UUID(bytes=hashlib.sha256(identity).digest()[:16], version=4))
        row = db.execute("SELECT * FROM cmh_sources WHERE source_id=?", (source_id,)).fetchone()
        if row is None:
            self.ingest._create_source(
                db,
                SourceRegistration(
                    display_name=_ADAPTER_NAMES[adapter],
                    device_id=device_id,
                    scope_id=scope_id,
                    adapter_id=adapter_id,
                ),
                source_id=source_id,
            )
        elif row["adapter_id"] != adapter_id or not self.ingest._source_allowed(
            db, device, source_id, scope_id
        ):
            return None
        return {"scope_id": scope_id, "source_id": source_id}
