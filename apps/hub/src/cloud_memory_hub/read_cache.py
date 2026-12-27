"""Private plaintext replies for explicit tools. See ADR-0073 and ADR-0084."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import time
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from pydantic import UUID4, BaseModel, ConfigDict, Field, StrictInt

from cloud_memory_hub.sqlite_connection import TrackedSQLiteConnection

MAX_ENTRIES = 5000
MAX_AGE_SECONDS = 30 * 24 * 3600
STALE_OFFLINE_DAYS = 7
STALE_OFFLINE_SECONDS = STALE_OFFLINE_DAYS * 86400
CACHE_HEADER = "X-CMH-Read-Cache"
_BINDING = "instance_id=? AND device_id=?"
_CACHE_ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, OverflowError)


def readable_scopes(device):
    return {
        grant["scope_id"]
        for grant in device["grants"]
        if {"history:read", "memory:read"}.intersection(grant["permissions"])
    }


class _Watermarks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: StrictInt = Field(ge=1)
    ledger_id: UUID4
    scopes: dict[
        str,
        tuple[Annotated[StrictInt, Field(ge=0)], Annotated[str, Field(pattern="^[0-9a-f]{64}$")]],
    ]

    def combined_floor(self, previous: _Watermarks) -> _Watermarks | None:
        """Retain observed lower bounds without reviving a revoked scope."""
        if self.ledger_id != previous.ledger_id:
            return None
        if self.revision == previous.revision and self.scopes.keys() != previous.scopes.keys():
            return None
        latest = self if self.revision > previous.revision else previous
        heads = latest.scopes.copy()
        for scope in self.scopes.keys() & previous.scopes.keys():
            before, after = previous.scopes[scope], self.scopes[scope]
            if after[0] == before[0] and after != before:
                return None
            heads[scope] = after if after[0] > before[0] else before
        return latest.model_copy(update={"scopes": heads})


class ReadCache:
    def __init__(self, path: Path, *, instance_id: str, device_id: str):
        self.path = Path(path)
        self.binding = (instance_id, device_id)
        binding_id = hashlib.sha256(json.dumps(self.binding).encode()).hexdigest()
        self._fence = self.path.with_name(f".read-cache-{binding_id}.blocked")
        self._unavailable = False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if self.path.is_file():
                with self._transaction(write=True, prepare=True) as db:
                    if (
                        db.execute("PRAGMA user_version").fetchone()[0] == 2
                        and db.execute(
                            f"SELECT 1 FROM cache_state WHERE {_BINDING}", self.binding
                        ).fetchone()
                    ):
                        db.execute(
                            "CREATE TABLE IF NOT EXISTS sync_meta ("
                            "instance_id TEXT NOT NULL, device_id TEXT NOT NULL, "
                            "last_synced_at INTEGER, ledger_id TEXT, "
                            "PRIMARY KEY(instance_id, device_id))"
                        )
                        os.chmod(self.path, 0o600)
                        return
            with self._transaction(write=True, prepare=True) as db:
                # A v1 reply has no provable governance position. Do not reuse it.
                db.execute("DROP TABLE IF EXISTS read_cache")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS replies (cache_key TEXT PRIMARY KEY,"
                    "instance_id TEXT NOT NULL,device_id TEXT NOT NULL,scope_id TEXT NOT NULL,"
                    "reply_json TEXT NOT NULL,cached_at INTEGER NOT NULL)"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS cache_state (instance_id TEXT NOT NULL,"
                    "device_id TEXT NOT NULL,epoch TEXT NOT NULL,watermarks TEXT,"
                    "PRIMARY KEY(instance_id,device_id))"
                )
                db.execute(
                    "CREATE TABLE IF NOT EXISTS sync_meta ("
                    "instance_id TEXT NOT NULL, device_id TEXT NOT NULL, "
                    "last_synced_at INTEGER, ledger_id TEXT, "
                    "PRIMARY KEY(instance_id, device_id))"
                )
                db.execute(
                    "INSERT OR IGNORE INTO cache_state VALUES (?,?,?,NULL)",
                    (*self.binding, uuid4().hex),
                )
                db.execute("PRAGMA user_version=2")
            os.chmod(self.path, 0o600)
        except _CACHE_ERRORS:
            pass

    @contextmanager
    def _transaction(self, *, write=False, prepare=False):
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            if not prepare:
                raise
        else:
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("unsafe_read_cache")
        with (
            closing(sqlite3.connect(self.path, timeout=1, factory=TrackedSQLiteConnection)) as db,
            db,
        ):
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version != 2 and not (prepare and version in (0, 1)):
                raise ValueError("unsupported_cache_version")
            if prepare and version in (0, 1):
                tables = {
                    row[0]
                    for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                if tables - {"read_cache"}:
                    raise ValueError("unknown_cache_database")
            yield db

    def _key(self, scope_id, operation, request):
        payload = json.dumps(
            [*self.binding, scope_id, operation, request],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode()).hexdigest()

    def _state(self, db):
        epoch, raw = db.execute(
            f"SELECT epoch,watermarks FROM cache_state WHERE {_BINDING}", self.binding
        ).fetchone()
        return epoch, _Watermarks.model_validate_json(raw) if raw is not None else None

    def begin(self, *, populated=False):
        """Capture a local epoch before the first HTTP request, never hold a lock over I/O."""
        try:
            with self._transaction() as db:
                if (
                    populated
                    and not db.execute(
                        f"SELECT 1 FROM replies WHERE {_BINDING} LIMIT 1", self.binding
                    ).fetchone()
                ):
                    return None
                return CacheAttempt(self, self._state(db)[0])
        except sqlite3.OperationalError:
            # Even reading the preflight epoch can fail under an exclusive lock.
            # Do not let a later outage expose old rows after that unchecked read.
            self._block()
            return None
        except _CACHE_ERRORS:
            return None

    def _block(self):
        # A busy database cannot itself record the failed invalidation.
        self._unavailable = True
        with suppress(OSError):
            self._fence.mkdir(mode=0o700)

    def _blocked(self):
        if self._unavailable:
            return True
        try:
            self._fence.lstat()
        except FileNotFoundError:
            return False
        return True

    def _sync(self, observed, *, expected=None):
        try:
            return self._apply(observed, expected)
        except _CACHE_ERRORS:
            self._block()
            return None

    def _apply(self, observed, expected):
        with self._transaction(write=True) as db:
            epoch, prior = self._state(db)
            concurrent = expected != epoch
            if observed is not None and prior is not None and observed != prior:
                # Authentication and journal reads are separate. A late response
                # may carry an older grant revision but a newer deletion, or vice versa.
                floor = observed.combined_floor(prior)
                if concurrent and floor == prior:
                    return None
                if floor != observed:
                    observed = floor if concurrent else None
            blocked = self._blocked()
            if not blocked and observed is not None and observed == prior:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS sync_meta ("
                    "instance_id TEXT NOT NULL, device_id TEXT NOT NULL, "
                    "last_synced_at INTEGER, ledger_id TEXT, "
                    "PRIMARY KEY(instance_id, device_id))"
                )
                db.execute(
                    "INSERT INTO sync_meta VALUES (?,?,?,?) "
                    "ON CONFLICT(instance_id,device_id) DO UPDATE SET "
                    "last_synced_at=excluded.last_synced_at, ledger_id=excluded.ledger_id",
                    (*self.binding, int(time.time()), str(observed.ledger_id)),
                )
                return None if concurrent else epoch
            if blocked or observed is None or prior is None or prior.revision != observed.revision:
                db.execute(f"DELETE FROM replies WHERE {_BINDING}", self.binding)
            else:
                db.executemany(
                    f"DELETE FROM replies WHERE {_BINDING} AND scope_id=?",
                    [
                        (*self.binding, scope)
                        for scope, head in prior.scopes.items()
                        if observed.scopes.get(scope) != head
                    ],
                )
            epoch = uuid4().hex
            db.execute(
                "UPDATE cache_state SET epoch=?,watermarks=COALESCE(?,watermarks) "
                f"WHERE {_BINDING}",
                (
                    epoch,
                    observed.model_dump_json() if observed is not None else None,
                    *self.binding,
                ),
            )
            if observed is not None:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS sync_meta ("
                    "instance_id TEXT NOT NULL, device_id TEXT NOT NULL, "
                    "last_synced_at INTEGER, ledger_id TEXT, "
                    "PRIMARY KEY(instance_id, device_id))"
                )
                db.execute(
                    "INSERT INTO sync_meta VALUES (?,?,?,?) "
                    "ON CONFLICT(instance_id,device_id) DO UPDATE SET "
                    "last_synced_at=excluded.last_synced_at, ledger_id=excluded.ledger_id",
                    (*self.binding, int(time.time()), str(observed.ledger_id)),
                )
        if blocked and observed is not None:
            # A crash before this point can only leave offline reads disabled.
            with suppress(FileNotFoundError):
                self._fence.rmdir()
            self._unavailable = False
        return epoch if observed is not None and not concurrent else None

    def sync_status(self, *, stale_days: int = STALE_OFFLINE_DAYS) -> dict:
        try:
            with self._transaction() as db:
                has_table = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_meta'"
                ).fetchone()
                row = (
                    db.execute(
                        f"SELECT last_synced_at, ledger_id FROM sync_meta WHERE {_BINDING}",
                        self.binding,
                    ).fetchone()
                    if has_table
                    else None
                )
        except _CACHE_ERRORS:
            return {"last_synced_at": None, "stale": False, "stale_days": stale_days}
        if row is None or type(row[0]) is not int:
            return {"last_synced_at": None, "stale": False, "stale_days": stale_days}
        last_synced_at = row[0]
        stale = (time.time() - last_synced_at) >= stale_days * 86400
        return {
            "last_synced_at": datetime.fromtimestamp(last_synced_at, UTC).isoformat(),
            "stale": stale,
            "stale_days": stale_days,
        }

    def get(self, scope_id, operation, request, *, epoch=None):
        try:
            key = self._key(scope_id, operation, request)
            with self._transaction() as db:
                if self._blocked() or (epoch is not None and epoch != self._state(db)[0]):
                    return None
                row = db.execute(
                    "SELECT reply_json,cached_at FROM replies WHERE cache_key=?", (key,)
                ).fetchone()
                has_sync = db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sync_meta'"
                ).fetchone()
                sync_row = (
                    db.execute(
                        f"SELECT last_synced_at FROM sync_meta WHERE {_BINDING}", self.binding
                    ).fetchone()
                    if has_sync
                    else None
                )
            if row is None:
                return None
            reply, cached_at = row
            now = time.time()
            if type(cached_at) is not int or not 0 <= now - cached_at <= MAX_AGE_SECONDS:
                return None
            value = json.loads(reply)
            if not isinstance(value, dict):
                return None
            value["served_from_cache"] = True
            value["cached_at"] = datetime.fromtimestamp(cached_at, UTC).isoformat()
            if sync_row is not None and type(sync_row[0]) is int:
                if now - sync_row[0] >= STALE_OFFLINE_SECONDS:
                    value["governance_sync_stale"] = True
                    value["last_governance_sync_at"] = datetime.fromtimestamp(
                        sync_row[0], UTC
                    ).isoformat()
            return value
        except _CACHE_ERRORS:
            return None

    def put(self, scope_id, operation, request, reply, *, epoch=None):
        if not isinstance(reply, dict):
            return
        try:
            key = self._key(scope_id, operation, request)
            now = int(time.time())
            encoded = json.dumps(reply, ensure_ascii=False, separators=(",", ":"))
            with self._transaction(write=True) as db:
                if self._blocked() or (epoch is not None and epoch != self._state(db)[0]):
                    return
                db.execute(
                    "INSERT OR REPLACE INTO replies VALUES (?,?,?,?,?,?)",
                    (key, *self.binding, scope_id, encoded, now),
                )
                db.execute("DELETE FROM replies WHERE cached_at<?", (now - MAX_AGE_SECONDS,))
                count = db.execute("SELECT COUNT(*) FROM replies").fetchone()[0]
                if count > MAX_ENTRIES:
                    db.execute(
                        "DELETE FROM replies WHERE cache_key IN ("
                        "SELECT cache_key FROM replies ORDER BY cached_at ASC LIMIT ?)",
                        (count - MAX_ENTRIES,),
                    )
        except _CACHE_ERRORS:
            pass


class CacheAttempt:
    """One explicit read (possibly paged) or one delivery preflight."""

    def __init__(self, cache, epoch):
        self.cache = cache
        self.epoch = epoch
        self.seen = False

    def observe(self, session):
        try:
            device = session["device"]
            observed = _Watermarks(revision=device["revision"], **session["read_cache"])
            if observed.scopes.keys() != readable_scopes(device):
                raise ValueError("cache_scope_mismatch")
        except (*_CACHE_ERRORS, KeyError):
            self.deny()
            return
        epoch = self.cache._sync(observed, expected=self.epoch)
        # Never cache an original assembled across governance changes.
        if self.epoch is None or (self.seen and epoch != self.epoch):
            self.epoch = None
        else:
            self.epoch = epoch
        self.seen = True

    def deny(self):
        self.epoch = None
        self.cache._sync(None)

    def get(self, *args):
        if self.epoch is not None:
            return self.cache.get(*args, epoch=self.epoch)
        return None

    def put(self, *args):
        if self.epoch is not None:
            self.cache.put(*args, epoch=self.epoch)
