"""Physical purge of pinned SDK productivity rows, vector copies, traces and chains.

Reuses upstream CodingMemoryStore collection derivation, ChromaVectorStore and
existing Hub chroma_governance/chain_inventory primitives. Productivity forget
remains explicitly refused elsewhere because WorkingFactReconciler has no
internal suppression flag.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from chromadb.errors import NotFoundError
from hy_memory.coding.store import CodingMemoryStore, _variant_db_path
from hy_memory.data.vector_store_chroma import ChromaVectorStore, _run_in_vdb_pool
from one_memory.hy_memory_bridge import _joined_thread

from cloud_memory_hub.chain_inventory import _check_schema
from cloud_memory_hub.chroma_governance import purge_payload_rows, queue_topic, require_sequence
from cloud_memory_hub.governance_journal import GovernanceError
from cloud_memory_hub.privacy import parse_json
from cloud_memory_hub.productivity_inventory import trace_id
from cloud_memory_hub.productivity_read import _VARIANTS, parse_id
from cloud_memory_hub.sqlite_connection import TrackedSQLiteConnection

_POINT_ID = re.compile(r"[A-Za-z0-9_:-]{1,191}\Z")
_TRACE_HASH = re.compile(r"[0-9a-f]{64}\Z")
_CHAIN_INT = re.compile(r"[1-9][0-9]{0,18}\Z")


@dataclass(frozen=True, slots=True)
class ProductivityTargets:
    """Strictly parsed productivity/chain purge targets."""

    records: frozenset[tuple[str, str, str]] = frozenset()  # (variant, kind, native_id)
    vectors: frozenset[tuple[str, str, str]] = frozenset()  # (variant, kind, point_id)
    traces: frozenset[str] = frozenset()  # full cmht:<sha256>
    chains: frozenset[tuple[str, int]] = frozenset()  # (kind 'r'|'t', int_id)

    def __bool__(self) -> bool:
        return bool(self.records or self.vectors or self.traces or self.chains)


def _reject_unsupported() -> None:
    raise GovernanceError("governance_purge_kind_unsupported")


def parse_productivity_targets(identities) -> ProductivityTargets:
    """Parse cmhp/cmhv/cmht/cmhc identities; refuse anything malformed or unknown."""
    records: set[tuple[str, str, str]] = set()
    vectors: set[tuple[str, str, str]] = set()
    traces: set[str] = set()
    chains: set[tuple[str, int]] = set()
    for identity in identities:
        if not isinstance(identity, str):
            _reject_unsupported()
        if identity.startswith("cmhp:"):
            parsed = parse_id(identity)
            if parsed is None:
                _reject_unsupported()
            records.add(parsed)
        elif identity.startswith("cmhv:"):
            parts = identity.split(":", 3)
            if (
                len(parts) != 4
                or parts[1] not in ("w", "c")
                or parts[2] not in ("e", "f")
                or not _POINT_ID.fullmatch(parts[3])
            ):
                _reject_unsupported()
            vectors.add((parts[1], parts[2], parts[3]))
        elif identity.startswith("cmht:"):
            digest = identity[5:]
            if not _TRACE_HASH.fullmatch(digest):
                _reject_unsupported()
            traces.add(identity)
        elif identity.startswith("cmhc:"):
            parts = identity.split(":", 2)
            if len(parts) != 3 or parts[1] not in ("r", "t") or not _CHAIN_INT.fullmatch(parts[2]):
                _reject_unsupported()
            number = int(parts[2])
            if not 0 < number < 2**63:
                _reject_unsupported()
            chains.add((parts[1], number))
        else:
            _reject_unsupported()
    return ProductivityTargets(
        records=frozenset(records),
        vectors=frozenset(vectors),
        traces=frozenset(traces),
        chains=frozenset(chains),
    )


def _checked_existing_db(path: Path) -> Path | None:
    resolved = Path(path)
    if not resolved.is_absolute() or resolved.is_symlink():
        raise GovernanceError("governance_purge_incomplete")
    try:
        resolved.stat()
    except FileNotFoundError:
        return None
    return resolved


def _chain_db_path(base_path: str | Path) -> Path:
    return Path(base_path).parent / "hy_code_chain" / "hy_code.db"


def productivity_db_paths(sdk) -> list[Path]:
    """Return all existing absolute non-symlink productivity SQLite files."""
    base = sdk._config.coding.db_path
    candidates = [
        *(Path(_variant_db_path(str(base), suffix)) for _, _, suffix in _VARIANTS),
        Path(_variant_db_path(str(base), "_trace")),
        _chain_db_path(base),
    ]
    paths: list[Path] = []
    for candidate in candidates:
        existing = _checked_existing_db(candidate)
        if existing is not None:
            paths.append(existing)
    return paths


def _delete_in(
    db, table: str, column: str, values: set[str] | set[int], *, where: str = "", params=()
):
    ordered = sorted(values)
    for start in range(0, len(ordered), 500):
        chunk = ordered[start : start + 500]
        placeholders = ",".join("?" for _ in chunk)
        sql = f"DELETE FROM {table} WHERE {column} IN ({placeholders})"
        if where:
            sql += f" AND ({where})"
        db.execute(sql, (*chunk, *params))


def _namespace(instance_id: str, scope_id: str) -> str:
    return f"cmh:{instance_id}:{scope_id}"


def _open_rw(path: Path):
    db = sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True,
        timeout=30,
        factory=TrackedSQLiteConnection,
    )
    db.row_factory = sqlite3.Row
    return db


def _open_ro(path: Path):
    db = sqlite3.connect(
        path.as_uri() + "?mode=ro",
        uri=True,
        timeout=30,
        factory=TrackedSQLiteConnection,
    )
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


def _sqlite_targets_present(
    base_path: str | Path, targets: ProductivityTargets, namespace: str
) -> bool:
    for variant, _, suffix in _VARIANTS:
        db_path = _checked_existing_db(Path(_variant_db_path(str(base_path), suffix)))
        if db_path is None:
            continue
        exp_ids = {native for v, k, native in targets.records if v == variant and k == "e"}
        fact_ids = {native for v, k, native in targets.records if v == variant and k == "f"}
        if not exp_ids and not fact_ids:
            continue
        db = _open_ro(db_path)
        try:
            for table, column, values in (
                ("coding_memory_meta", "experience_id", exp_ids),
                ("working_fact", "fact_id", fact_ids),
            ):
                ordered = sorted(values)
                for start in range(0, len(ordered), 500):
                    chunk = ordered[start : start + 500]
                    placeholders = ",".join("?" for _ in chunk)
                    if db.execute(
                        f"SELECT 1 FROM {table} WHERE user_id=? "
                        f"AND {column} IN ({placeholders}) LIMIT 1",
                        (namespace, *chunk),
                    ).fetchone():
                        return True
        finally:
            db.close_cursors()
            db.close()

    if targets.traces:
        trace_path = _checked_existing_db(Path(_variant_db_path(str(base_path), "_trace")))
        if trace_path is not None:
            db = _open_ro(trace_path)
            try:
                for row in db.execute(
                    "SELECT request_id FROM coding_trace WHERE user_id=?", (namespace,)
                ):
                    if trace_id(row["request_id"]) in targets.traces:
                        return True
            finally:
                db.close_cursors()
                db.close()

    if targets.chains:
        chain_path = _checked_existing_db(_chain_db_path(base_path))
        if chain_path is not None:
            round_ids = sorted(i for k, i in targets.chains if k == "r")
            thread_ids = sorted(i for k, i in targets.chains if k == "t")
            owner = namespace + "|"
            db = _open_ro(chain_path)
            try:
                _check_schema(db)
                if thread_ids:
                    for start in range(0, len(thread_ids), 500):
                        chunk = thread_ids[start : start + 500]
                        placeholders = ",".join("?" for _ in chunk)
                        if db.execute(
                            "SELECT 1 FROM thread WHERE owner=? "
                            f"AND id IN ({placeholders}) LIMIT 1",
                            (owner, *chunk),
                        ).fetchone():
                            return True
                if round_ids:
                    for start in range(0, len(round_ids), 500):
                        chunk = round_ids[start : start + 500]
                        placeholders = ",".join("?" for _ in chunk)
                        if db.execute(
                            "SELECT 1 FROM round WHERE id IN "
                            f"({placeholders}) AND thread_id IN "
                            "(SELECT id FROM thread WHERE owner=?) LIMIT 1",
                            (*chunk, owner),
                        ).fetchone():
                            return True
            finally:
                db.close_cursors()
                db.close()
    return False


def _purge_variant_sqlite(
    base_path: str | Path,
    variant: str,
    suffix: str,
    exp_ids: set[str],
    fact_ids: set[str],
    namespace: str,
) -> tuple[int, int]:
    if not exp_ids and not fact_ids:
        return 0, 0
    db_path = _checked_existing_db(Path(_variant_db_path(str(base_path), suffix)))
    if db_path is None:
        return 0, 0
    deleted_exps = 0
    deleted_facts = 0
    db = _open_rw(db_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        if exp_ids:
            ordered = sorted(exp_ids)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                cursor = db.execute(
                    "DELETE FROM coding_memory_meta WHERE user_id=? "
                    f"AND experience_id IN ({placeholders})",
                    (namespace, *chunk),
                )
                deleted_exps += max(0, cursor.rowcount)
        if fact_ids:
            ordered = sorted(fact_ids)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                cursor = db.execute(
                    f"DELETE FROM working_fact WHERE user_id=? AND fact_id IN ({placeholders})",
                    (namespace, *chunk),
                )
                deleted_facts += max(0, cursor.rowcount)
            # Clear fact_link on retained facts pointing to deleted facts.
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                db.execute(
                    "UPDATE working_fact SET fact_link=NULL WHERE user_id=? "
                    f"AND fact_link IN ({placeholders})",
                    (namespace, *chunk),
                )
            # Verify no retained experience still depends on a deleted fact.
            for row in db.execute(
                "SELECT source_fact_ids FROM coding_memory_meta WHERE user_id=?",
                (namespace,),
            ).fetchall():
                refs = parse_json(row["source_fact_ids"])
                if isinstance(refs, list) and any(ref in fact_ids for ref in refs):
                    raise GovernanceError("governance_purge_incomplete")
        if exp_ids:
            # Strip deleted experience IDs from retained facts' derived_experience_ids arrays.
            for row in db.execute(
                "SELECT fact_id, derived_experience_ids FROM working_fact WHERE user_id=?",
                (namespace,),
            ).fetchall():
                derived = parse_json(row["derived_experience_ids"])
                if not isinstance(derived, list):
                    continue
                filtered = [item for item in derived if item not in exp_ids]
                if len(filtered) != len(derived):
                    db.execute(
                        "UPDATE working_fact SET derived_experience_ids=? "
                        "WHERE user_id=? AND fact_id=?",
                        (json.dumps(filtered, ensure_ascii=False), namespace, row["fact_id"]),
                    )
        db.close_cursors()
        db.commit()
    except BaseException:
        db.close_cursors()
        db.rollback()
        raise
    finally:
        db.close()
    return deleted_exps, deleted_facts


def _purge_traces_sqlite(base_path: str | Path, traces: frozenset[str], namespace: str) -> int:
    if not traces:
        return 0
    trace_path = _checked_existing_db(Path(_variant_db_path(str(base_path), "_trace")))
    if trace_path is None:
        return 0
    deleted = 0
    db = _open_rw(trace_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        matching = [
            row["request_id"]
            for row in db.execute(
                "SELECT request_id FROM coding_trace WHERE user_id=?", (namespace,)
            ).fetchall()
            if trace_id(row["request_id"]) in traces
        ]
        if matching:
            _delete_in(
                db,
                "coding_trace",
                "request_id",
                set(matching),
                where="user_id=?",
                params=(namespace,),
            )
            deleted = len(matching)
        db.close_cursors()
        db.commit()
    except BaseException:
        db.close_cursors()
        db.rollback()
        raise
    finally:
        db.close()
    return deleted


def _purge_chains_sqlite(
    base_path: str | Path, chains: frozenset[tuple[str, int]], namespace: str
) -> int:
    if not chains:
        return 0
    chain_path = _checked_existing_db(_chain_db_path(base_path))
    if chain_path is None:
        return 0
    round_ids = {i for k, i in chains if k == "r"}
    thread_ids = {i for k, i in chains if k == "t"}
    owner = namespace + "|"
    deleted = 0
    db = _open_rw(chain_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        _check_schema(db)
        if db.execute("SELECT 1 FROM repo_symbol LIMIT 1").fetchone():
            raise GovernanceError("governance_chain_index_unscoped")
        owned_threads = {
            row["id"]
            for row in db.execute("SELECT id FROM thread WHERE owner=?", (owner,)).fetchall()
        }
        if round_ids:
            ordered = sorted(round_ids)
            for start in range(0, len(ordered), 500):
                chunk = ordered[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                if owned_threads:
                    t_placeholders = ",".join("?" for _ in owned_threads)
                    cursor = db.execute(
                        f"DELETE FROM round WHERE id IN ({placeholders}) "
                        f"AND thread_id IN ({t_placeholders})",
                        (*chunk, *sorted(owned_threads)),
                    )
                    deleted += max(0, cursor.rowcount)
        if thread_ids:
            target_threads = thread_ids & owned_threads
            if target_threads:
                _delete_in(db, "round", "thread_id", target_threads)
                t_holders = ",".join("?" for _ in target_threads)
                cursor = db.execute(
                    f"DELETE FROM thread WHERE owner=? AND id IN ({t_holders})",
                    (owner, *sorted(target_threads)),
                )
                deleted += max(0, cursor.rowcount)
        # Validate no orphan rounds or inconsistent n_rounds remain for retained threads.
        if db.execute(
            "SELECT 1 FROM round LEFT JOIN thread ON round.thread_id=thread.id "
            "WHERE thread.id IS NULL LIMIT 1"
        ).fetchone():
            raise GovernanceError("governance_purge_incomplete")
        for row in db.execute("SELECT id, n_rounds FROM thread WHERE owner=?", (owner,)).fetchall():
            actual = db.execute(
                "SELECT count(*) FROM round WHERE thread_id=?", (row["id"],)
            ).fetchone()[0]
            if actual != row["n_rounds"]:
                raise GovernanceError("governance_purge_incomplete")
        db.close_cursors()
        db.commit()
    except BaseException:
        db.close_cursors()
        db.rollback()
        raise
    finally:
        db.close()
    return deleted


async def _matching_collection_points(
    vector, namespace: str, variant: str, kind: str, targets: ProductivityTargets
):
    explicit = {point for v, k, point in targets.vectors if v == variant and k == kind}
    native_ids = {native for v, k, native in targets.records if v == variant and k == kind}
    if not explicit and not native_ids:
        return set(), False
    try:
        vector._collection = await _run_in_vdb_pool(
            lambda: vector._client.get_collection(name=vector._collection_name)
        )
    except NotFoundError:
        return set(), False
    matched = set()
    if explicit:
        found_explicit = await _run_in_vdb_pool(
            lambda: vector._collection.get(
                ids=sorted(explicit),
                where={"user_id": {"$eq": namespace}},
                include=[],
            )
        )
        matched.update(found_explicit.get("ids") or ())
    if native_ids:
        found_all = await _run_in_vdb_pool(
            lambda: vector._collection.get(
                where={"user_id": {"$eq": namespace}},
                include=["metadatas"],
            )
        )
        id_field = "coding_experience_id" if kind == "e" else "working_fact_id"
        for point, metadata in zip(
            found_all.get("ids") or (), found_all.get("metadatas") or (), strict=True
        ):
            try:
                custom = parse_json(metadata["custom"])
            except Exception:
                continue
            if isinstance(custom, dict) and custom.get(id_field) in native_ids:
                matched.add(point)
    return matched, True


def _check_queue_payloads(chroma_path: Path, topic: str, point_ids: set[str]) -> bool:
    if not point_ids or not chroma_path.exists():
        return False
    from cloud_memory_hub.chroma_governance import payload_rows_present

    return payload_rows_present(chroma_path, topic, sorted(point_ids))


async def productivity_present(
    sdk, targets: ProductivityTargets, *, scope_id: str, instance_id: str
) -> bool:
    """Return True if any purged productivity row, vector point, trace or chain remains."""
    if not targets:
        return False
    if not isinstance(sdk._vector_store, ChromaVectorStore):
        raise GovernanceError("governance_purge_cache_unsupported")
    namespace = _namespace(instance_id, scope_id)
    if await _joined_thread(
        _sqlite_targets_present, sdk._config.coding.db_path, targets, namespace
    ):
        return True
    chroma_path = Path(sdk._config.vector_store.persist_directory) / "chroma.sqlite3"
    for variant, name, _ in _VARIANTS:
        store = CodingMemoryStore(sdk._config, sdk._embed_service, variant=name)
        for kind, config in (("e", store._coding_config), ("f", store._fact_config)):
            explicit = {point for v, k, point in targets.vectors if v == variant and k == kind}
            native_ids = {native for v, k, native in targets.records if v == variant and k == kind}
            if not explicit and not native_ids:
                continue
            vector = ChromaVectorStore(config)
            vector._client = sdk._vector_store._client

            async def _check(vector=vector, variant=variant, kind=kind, explicit=explicit):
                matched, exists = await _matching_collection_points(
                    vector, namespace, variant, kind, targets
                )
                if not exists:
                    return False
                if matched:
                    return True
                if explicit:
                    topic = queue_topic(vector)
                    return await _joined_thread(_check_queue_payloads, chroma_path, topic, explicit)
                return False

            if await _joined_thread(lambda fn=_check: sdk._loop_thread.run(fn())):
                return True
    return False


async def purge_productivity(
    sdk, targets: ProductivityTargets, *, scope_id: str, instance_id: str
) -> dict:
    """Idempotently delete all targeted productivity copies across Chroma and SQLite."""
    if not targets:
        return {"records": 0, "vectors": 0, "traces": 0, "chains": 0, "db_paths": []}
    if not isinstance(sdk._vector_store, ChromaVectorStore):
        raise GovernanceError("governance_purge_cache_unsupported")
    chroma_path = Path(sdk._config.vector_store.persist_directory) / "chroma.sqlite3"
    await _joined_thread(require_sequence, chroma_path)
    namespace = _namespace(instance_id, scope_id)
    base_path = sdk._config.coding.db_path
    deleted_vectors = 0
    for variant, name, _ in _VARIANTS:
        store = CodingMemoryStore(sdk._config, sdk._embed_service, variant=name)
        for kind, config in (("e", store._coding_config), ("f", store._fact_config)):
            explicit = {point for v, k, point in targets.vectors if v == variant and k == kind}
            native_ids = {native for v, k, native in targets.records if v == variant and k == kind}
            if not explicit and not native_ids:
                continue
            vector = ChromaVectorStore(config)
            vector._client = sdk._vector_store._client

            async def _delete_vec(vector=vector, variant=variant, kind=kind, explicit=explicit):
                matched, exists = await _matching_collection_points(
                    vector, namespace, variant, kind, targets
                )
                if not exists:
                    return 0
                all_points = sorted(matched | explicit)
                if all_points:
                    for start in range(0, len(all_points), 500):
                        batch = all_points[start : start + 500]
                        await _run_in_vdb_pool(vector._collection.delete, ids=batch)
                    topic = queue_topic(vector)
                    await _joined_thread(purge_payload_rows, chroma_path, topic, all_points)
                return len(all_points)

            deleted_vectors += await _joined_thread(
                lambda fn=_delete_vec: sdk._loop_thread.run(fn())
            )

    deleted_records = 0
    for variant, _, suffix in _VARIANTS:
        exp_ids = {native for v, k, native in targets.records if v == variant and k == "e"}
        fact_ids = {native for v, k, native in targets.records if v == variant and k == "f"}
        de, df = await _joined_thread(
            _purge_variant_sqlite, base_path, variant, suffix, exp_ids, fact_ids, namespace
        )
        deleted_records += de + df

    deleted_traces = await _joined_thread(
        _purge_traces_sqlite, base_path, targets.traces, namespace
    )
    deleted_chains = await _joined_thread(
        _purge_chains_sqlite, base_path, targets.chains, namespace
    )
    return {
        "records": deleted_records,
        "vectors": deleted_vectors,
        "traces": deleted_traces,
        "chains": deleted_chains,
        "db_paths": productivity_db_paths(sdk),
    }
