"""Index proven SDK outputs to accepted originals, without another writer queue."""

import hashlib
import json
import logging
from dataclasses import replace
from importlib.metadata import version
from itertools import pairwise

from hy_memory.coding.record_origin import verified_origin
from one_memory.hy_memory_bridge import _joined_thread
from one_memory.memory_processing import MemoryTaskRunner
from one_memory.memory_server.durable_queue import COMPLETED

from cloud_memory_hub.chain_inventory import ROUND_LAYER, chain_id
from cloud_memory_hub.chat_evidence import capture_chat, check_chat, commit_chat, initialize_chat
from cloud_memory_hub.chat_graph import ChatGraph
from cloud_memory_hub.governance_journal import GovernanceError
from cloud_memory_hub.governance_plan import RelationNode
from cloud_memory_hub.input_context import (
    capture_context,
    check_context,
    commit_context,
    context_parents,
    initialize_context,
    stored_context,
)
from cloud_memory_hub.memory_evidence import (
    capture_memory,
    check_memory,
    commit_memory,
    initialize_memory,
)
from cloud_memory_hub.memory_graph import MemoryGraph
from cloud_memory_hub.original_archive import validate_original
from cloud_memory_hub.productivity_inventory import trace_id
from cloud_memory_hub.profile_evidence import (
    LAYER as PROFILE_LAYER,
)
from cloud_memory_hub.profile_evidence import (
    capture_profile,
    check_profile,
    commit_profile,
    initialize_profile,
    prove_profile_outputs,
    read_profile,
)
from cloud_memory_hub.profile_graph import ProfileGraph
from cloud_memory_hub.reconcile_evidence import (
    capture_inputs,
    check_inputs,
    commit_inputs,
    initialize_inputs,
)
from cloud_memory_hub.reconcile_graph import ReconcileGraph
from cloud_memory_hub.remote_access import AccessError
from cloud_memory_hub.remote_ingest import write_request
from cloud_memory_hub.sdk_reconcile import MAX_REFERENCES, proven_write
from cloud_memory_hub.source_history import PREFIX

_LOG = logging.getLogger(__name__)
_IGNORED_REQUEST_FIELDS = {"event_at", "time_quality", "priority"}


def _digest(links):
    return hashlib.sha256(json.dumps(sorted(links), separators=(",", ":")).encode()).hexdigest()


class OutputLineage:
    def __init__(self, ingest, bridge, governance):
        self.ingest, self.bridge, self.governance = ingest, bridge, governance
        self._cursor, self._running = 0, False
        with ingest._database(writing=True) as db:
            found = db.execute(
                "SELECT name FROM sqlite_master WHERE name='cmh_lineage_schema'"
            ).fetchone()
            if found is None:
                if db.execute(
                    "SELECT name FROM sqlite_master WHERE name IN "
                    "('cmh_event_outcomes','cmh_event_output_links')"
                ).fetchone():
                    raise AccessError("lineage_store_unrecognized", 503)
                db.execute(
                    "CREATE TABLE cmh_lineage_schema(id INTEGER PRIMARY KEY,version INTEGER)"
                )
                db.execute("INSERT INTO cmh_lineage_schema VALUES (1,1)")
                db.execute(
                    "CREATE TABLE cmh_event_outcomes (receipt_id TEXT PRIMARY KEY "
                    "REFERENCES cmh_event_receipts(receipt_id), links_digest TEXT NOT NULL)"
                )
                db.execute(
                    "CREATE TABLE cmh_event_output_links (receipt_id TEXT NOT NULL "
                    "REFERENCES cmh_event_outcomes(receipt_id), kind TEXT NOT NULL "
                    "CHECK(kind IN ('raw','memory')), output_id TEXT NOT NULL, "
                    "PRIMARY KEY(receipt_id,kind,output_id))"
                )
                db.execute(
                    "CREATE INDEX cmh_output_origins ON cmh_event_output_links(kind,output_id)"
                )
            initialize_context(db)
            initialize_inputs(db)
            initialize_chat(db)
            initialize_memory(db)
            initialize_profile(db)
            from cloud_memory_hub.governance_purge import Purger

            Purger.initialize(db)
            self._check(db)

    @staticmethod
    def _check(db):
        version = db.execute("SELECT version FROM cmh_lineage_schema WHERE id=1").fetchone()
        if version is None or version[0] != 1:
            raise AccessError("lineage_store_version_unsupported", 503)
        db.execute("SELECT receipt_id,links_digest FROM cmh_event_outcomes LIMIT 0")
        db.execute("SELECT receipt_id,kind,output_id FROM cmh_event_output_links LIMIT 0")
        check_context(db)
        check_inputs(db)
        check_chat(db)
        check_memory(db)
        check_profile(db)

    def _request(self, job_id, frozen):
        self.governance.require_ready()
        with self.ingest._database() as db:
            self._check(db)
            row = db.execute(
                "SELECT * FROM cmh_event_receipts WHERE receipt_id=?", (job_id,)
            ).fetchone()
            if row is None:
                raise ValueError("lineage_original_missing")
            event = validate_original(row, self.ingest.access.instance_id)
            rebuilt = write_request(event, request_id=row["request_id"])
            if frozen is not None and frozen.model_dump(
                exclude=_IGNORED_REQUEST_FIELDS
            ) != rebuilt.model_dump(exclude=_IGNORED_REQUEST_FIELDS):
                raise ValueError("lineage_input_mismatch")
            return event, rebuilt

    @staticmethod
    def _stored_links(db, receipt):
        links = tuple(
            (row[0], row[1])
            for row in db.execute(
                "SELECT kind,output_id FROM cmh_event_output_links "
                "WHERE receipt_id=? ORDER BY kind,output_id LIMIT ?",
                (receipt, MAX_REFERENCES + 1),
            )
        )
        if len(links) > MAX_REFERENCES:
            raise ValueError("lineage_links_invalid")
        return links

    def _commit(self, job_id, event, links, context, inputs, chat, memory, profile):
        self.governance.require_ready()
        with self.ingest._database(writing=True) as db:
            self._check(db)
            row = db.execute(
                "SELECT * FROM cmh_event_receipts WHERE receipt_id=?", (job_id,)
            ).fetchone()
            if row is None or validate_original(row, event.instance_id) != event:
                raise ValueError("lineage_original_changed")
            previous = db.execute(
                "SELECT links_digest FROM cmh_event_outcomes WHERE receipt_id=?", (job_id,)
            ).fetchone()
            if previous is not None:
                if previous[0] != _digest(links) or self._stored_links(db, job_id) != links:
                    raise ValueError("lineage_result_changed")
            else:
                db.execute("INSERT INTO cmh_event_outcomes VALUES (?,?)", (job_id, _digest(links)))
                db.executemany(
                    "INSERT INTO cmh_event_output_links VALUES (?,?,?)",
                    [(job_id, kind, identity) for kind, identity in links],
                )
            if db.execute(
                "SELECT 1 FROM cmh_purged_snapshots WHERE receipt_id=?", (job_id,)
            ).fetchone():
                raise ValueError("lineage_snapshot_purged")
            commit_context(db, job_id, context, event)
            rebuilt = write_request(event, request_id=row["request_id"])
            request = MemoryTaskRunner.request_for(rebuilt.idempotency_key, rebuilt.input_records)
            commit_inputs(db, job_id, inputs, request)
            commit_chat(db, job_id, chat, request)
            commit_memory(db, job_id, memory, request)
            commit_profile(db, job_id, profile, request)

    async def observe(self, job_id, frozen):
        # Core can also hold non-Hub jobs. Only our own instance's events have archives.
        if frozen is not None and not frozen.idempotency_key.startswith(
            (f"cmh:{self.ingest.access.instance_id}:", f"cmh2:{self.ingest.access.instance_id}:")
        ):
            return
        if version("hy-memory") != "2.0.5.dev3":
            raise ValueError("lineage_sdk_version_unsupported")
        bridge = self.bridge()
        async with bridge.exclusive_access():
            event, rebuilt = await _joined_thread(self._request, job_id, frozen)
            request = MemoryTaskRunner.request_for(rebuilt.idempotency_key, rebuilt.input_records)
            _, links, result = await proven_write(bridge, job_id, request, "add")
            sdk = await bridge._get_client()
            context = await _joined_thread(
                capture_context, result, sdk._config.coding.db_path, request
            )
            inputs = capture_inputs(result, request)
            chat = capture_chat(result, request)
            memory = capture_memory(result, request)
            profile = capture_profile(result, request)
            await prove_profile_outputs(bridge, profile, request)
            await _joined_thread(
                self._commit, job_id, event, links, context, inputs, chat, memory, profile
            )

    def _pending(self):
        self.governance.require_ready()
        with self.ingest._database() as db:
            self._check(db)
            return db.execute(
                "SELECT rowid,receipt_id,request_id FROM cmh_event_receipts receipt "
                "WHERE rowid>? AND (NOT EXISTS (SELECT 1 FROM cmh_event_contexts context "
                "WHERE context.receipt_id=receipt.receipt_id) OR NOT EXISTS "
                "(SELECT 1 FROM cmh_event_inputs inputs "
                "WHERE inputs.receipt_id=receipt.receipt_id) OR NOT EXISTS "
                "(SELECT 1 FROM cmh_event_chat_inputs chat "
                "WHERE chat.receipt_id=receipt.receipt_id) OR NOT EXISTS "
                "(SELECT 1 FROM cmh_event_memory_inputs memory "
                "WHERE memory.receipt_id=receipt.receipt_id) OR NOT EXISTS "
                "(SELECT 1 FROM cmh_event_profile_inputs profile "
                "WHERE profile.receipt_id=receipt.receipt_id)) "
                # A governance purge removed a snapshot on purpose; never recapture it.
                "AND NOT EXISTS (SELECT 1 FROM cmh_purged_snapshots purged "
                "WHERE purged.receipt_id=receipt.receipt_id) "
                "ORDER BY rowid LIMIT 32",
                (self._cursor,),
            ).fetchall()

    async def reconcile_completed(self):
        if self._running:
            return 0
        self._running, count = True, 0
        try:
            rows = await _joined_thread(self._pending)
            if not rows:
                self._cursor = 0
            for row in rows:
                self._cursor = row[0]
                try:
                    job = await _joined_thread(self.ingest._queue().get, row[2])
                    if job is not None and job.job_id == row[1] and job.state == COMPLETED:
                        await self.observe(job.job_id, None)
                        count += 1
                except Exception:
                    _LOG.debug("lineage_reconcile_deferred")
            return count
        except Exception:
            _LOG.warning("lineage_reconcile_unavailable")
            return count
        finally:
            self._running = False

    def _new_graphs(self, db, scope):
        graph = ReconcileGraph(
            db, self.ingest.access.instance_id, scope, self._stored_links, _digest
        )
        chat = ChatGraph(graph)
        return graph, chat, MemoryGraph(graph, chat), ProfileGraph(graph, chat)

    def _references_in_db(self, db, record, scope, profile=None, graphs=None):
        display_limit = 33
        targets = [("memory", record.memory_id)]
        targets.extend(("raw", raw) for raw in record.source_raw_ids[:32])
        originals, outputs = set(), []
        for kind, identity in targets:
            rows = db.execute(
                "SELECT receipt.*,outcome.links_digest FROM "
                "(SELECT receipt_id FROM cmh_event_output_links WHERE kind=? AND output_id=? "
                "UNION SELECT receipt_id FROM cmh_event_profile_outputs "
                "WHERE ?='memory' AND output_id=?) link "
                "JOIN cmh_event_receipts receipt USING(receipt_id) "
                "JOIN cmh_event_outcomes outcome USING(receipt_id) "
                "WHERE receipt.scope_id=? "
                "ORDER BY receipt.rowid LIMIT 33",
                (kind, identity, kind, identity, scope),
            ).fetchall()
            for row in rows:
                event = validate_original(row, self.ingest.access.instance_id)
                if (
                    profile is not None
                    and identity == record.memory_id
                    and (
                        profile["agent_id"] not in (None, "")
                        or profile["session_id"] not in (None, "")
                        or profile["source"] != "default"
                        or verified_origin("profile", profile) != row["request_id"]
                    )
                ):
                    raise ValueError("lineage_profile_output_changed")
                if _digest(self._stored_links(db, row["receipt_id"])) != row["links_digest"]:
                    raise ValueError("lineage_links_invalid")
                originals.add(PREFIX + row["receipt_id"])
                outputs.append((row["receipt_id"], identity))
                originals.update(context_parents(db, stored_context(db, row["receipt_id"]), event))
                if len(originals) >= display_limit:
                    break
            if len(originals) >= display_limit:
                break
        if len(originals) < display_limit and outputs:
            graph, chat, memory, profile_graph = (
                self._new_graphs(db, scope) if graphs is None else graphs
            )
            originals.update(
                graph.original_parents(outputs, limit=display_limit, existing=originals)
            )
            if len(originals) < display_limit:
                originals.update(chat.original_parents(outputs))
            if len(originals) < display_limit:
                originals.update(
                    memory.original_parents(outputs, limit=display_limit, existing=originals)
                )
            if len(originals) < display_limit:
                originals.update(
                    profile_graph.original_parents(outputs, limit=display_limit, existing=originals)
                )
        return tuple(sorted(originals)[:display_limit])

    def _references(self, record, profile=None):
        instance_prefix = f"cmh:{self.ingest.access.instance_id}:"
        if not record.user_id.startswith(instance_prefix):
            return ()
        scope = record.user_id[len(instance_prefix) :]
        with self.ingest._database() as db:
            self._check(db)
            return self._references_in_db(db, record, scope, profile=profile)

    def _enrich_ordinary_batch(self, records, *, tolerate_errors=False):
        instance_prefix = f"cmh:{self.ingest.access.instance_id}:"
        enriched = []
        with self.ingest._database() as db:
            self._check(db)
            caches = {}
            for record in records:
                if record is None or not record.user_id.startswith(instance_prefix):
                    enriched.append(record)
                    continue
                scope = record.user_id[len(instance_prefix) :]
                graphs = caches.get(scope)
                if graphs is None:
                    graphs = self._new_graphs(db, scope)
                    caches[scope] = graphs
                try:
                    originals = self._references_in_db(db, record, scope, graphs=graphs)
                except GovernanceError as error:
                    if str(error) == "governance_scan_limit" and graphs[0].entries:
                        # Sibling records sharing the page cache can accumulate bytes
                        # near the scan cap; retry once with a fresh per-record cache.
                        fresh = self._new_graphs(db, scope)
                        caches[scope] = fresh
                        try:
                            originals = self._references_in_db(db, record, scope, graphs=fresh)
                        except Exception:
                            caches.pop(scope, None)
                            if not tolerate_errors:
                                raise
                            enriched.append(record)
                            continue
                    elif tolerate_errors:
                        caches.pop(scope, None)
                        enriched.append(record)
                        continue
                    else:
                        raise
                except Exception:
                    caches.pop(scope, None)
                    if not tolerate_errors:
                        raise
                    enriched.append(record)
                    continue
                references = tuple(dict.fromkeys((*originals, *record.source_raw_ids)))
                enriched.append(record.model_copy(update={"source_raw_ids": references}))
        return enriched

    async def enrich(self, record):
        if record is None:
            return None
        profile = None
        if record.layer == PROFILE_LAYER:
            bridge = self.bridge()
            async with bridge.exclusive_access():
                profile = await read_profile(bridge, record.memory_id)
                if (profile["user_id"], profile["content"], profile["layer"]) != (
                    record.user_id,
                    record.content,
                    record.layer,
                ):
                    raise ValueError("lineage_profile_output_changed")
                originals = await _joined_thread(self._references, record, profile)
        else:
            originals = await _joined_thread(self._references, record)
        references = tuple(dict.fromkeys((*originals, *record.source_raw_ids)))
        return record.model_copy(update={"source_raw_ids": references})

    async def enrich_many(self, records, *, tolerate_errors=False):
        if not records:
            return []
        ordinary_indices, ordinary_records = [], []
        results = list(records)
        for index, record in enumerate(records):
            if record is not None and record.layer == PROFILE_LAYER:
                try:
                    results[index] = await self.enrich(record)
                except Exception:
                    if not tolerate_errors:
                        raise
                    results[index] = record
            else:
                ordinary_indices.append(index)
                ordinary_records.append(record)
        if ordinary_records:
            enriched = await _joined_thread(
                self._enrich_ordinary_batch,
                ordinary_records,
                tolerate_errors=tolerate_errors,
            )
            for index, item in zip(ordinary_indices, enriched, strict=True):
                results[index] = item
        return results

    def inventory(self, namespace, nodes, profile_origins=None):
        """Merge complete scoped relation sets, not the display reference limit."""
        from cloud_memory_hub.governance_inventory import MAX_CONTENT_BYTES, MAX_EDGES, MAX_RECORDS

        self.governance.require_ready()
        prefix = f"cmh:{self.ingest.access.instance_id}:"
        if not namespace.startswith(prefix):
            raise GovernanceError("governance_scope_mismatch")
        records = dict(nodes)
        revisions = {}
        used_bytes = sum(len(node.content.encode()) for node in records.values())
        used_edges = sum(len(node.parents) + len(node.versions) for node in records.values())
        with self.ingest._database() as db:
            self._check(db)
            count, size = db.execute(
                "SELECT count(*),COALESCE(sum(length(CAST(payload_json AS BLOB)) + "
                "COALESCE(length(CAST(context_json AS BLOB)),0) + "
                "COALESCE(length(CAST(inputs_json AS BLOB)),0) + "
                "COALESCE(length(CAST(chat_json AS BLOB)),0) + "
                "COALESCE(length(CAST(memory_json AS BLOB)),0) + "
                "COALESCE(length(CAST(profile_json AS BLOB)),0)),0) "
                "FROM cmh_event_receipts LEFT JOIN cmh_event_contexts USING(receipt_id) "
                "LEFT JOIN cmh_event_inputs USING(receipt_id) "
                "LEFT JOIN cmh_event_chat_inputs USING(receipt_id) "
                "LEFT JOIN cmh_event_memory_inputs USING(receipt_id) "
                "LEFT JOIN cmh_event_profile_inputs USING(receipt_id) "
                "WHERE scope_id=?",
                (namespace[len(prefix) :],),
            ).fetchone()
            if count > MAX_RECORDS or size > MAX_CONTENT_BYTES:
                raise GovernanceError("governance_scan_limit")
            rows = db.execute(
                "SELECT receipt.*,outcome.links_digest FROM cmh_event_receipts receipt "
                "LEFT JOIN cmh_event_outcomes outcome USING(receipt_id) "
                "WHERE receipt.scope_id=? ORDER BY receipt.rowid LIMIT ?",
                (namespace[len(prefix) :], MAX_RECORDS + 1),
            ).fetchall()
            for row in rows:
                event = validate_original(row, self.ingest.access.instance_id)
                original = PREFIX + row["receipt_id"]
                if original in records:
                    raise GovernanceError("governance_record_identity_mismatch")
                used_bytes += len(row["payload_json"].encode())
                if len(records) >= MAX_RECORDS or used_bytes > MAX_CONTENT_BYTES:
                    raise GovernanceError("governance_scan_limit")
                records[original] = RelationNode(
                    original,
                    "raw",
                    row["payload_json"],
                    "accepted_original",
                    "retained",
                )
                revisions.setdefault(
                    (event.source_id, event.conversation_id, event.record_id), []
                ).append((event.revision, original))
                trace = trace_id(row["request_id"])
                if trace in records:
                    records[trace] = replace(records[trace], parents=frozenset({original}))
                    used_edges += 1
                links = self._stored_links(db, row["receipt_id"])
                context = stored_context(db, row["receipt_id"])
                parents = context_parents(db, context, event)
                used_bytes += len(context.encode()) if context is not None else 0
                if used_bytes > MAX_CONTENT_BYTES:
                    raise GovernanceError("governance_scan_limit")
                used_edges += len(parents) + len(links) * (1 + len(parents))
                if used_edges > MAX_EDGES:
                    raise GovernanceError("governance_scan_limit")
                if row["links_digest"] is None:
                    if links or context is not None:
                        raise GovernanceError("governance_lineage_invalid")
                    continue
                if _digest(links) != row["links_digest"]:
                    raise GovernanceError("governance_lineage_invalid")
                if context is not None:
                    if context.chain_status == "unavailable":
                        raise GovernanceError("governance_chain_capture_incomplete")
                    used_edges += len(context.chain_round_ids)
                    if used_edges > MAX_EDGES:
                        raise GovernanceError("governance_scan_limit")
                    for native in context.chain_round_ids:
                        identity = chain_id("r", native)
                        node = records.get(identity)
                        if node is None or node.kind != "raw" or node.layer != ROUND_LAYER:
                            raise GovernanceError("governance_reference_unresolved")
                        records[identity] = replace(node, parents=node.parents | {original})
                for kind, identity in links:
                    if identity not in records or records[identity].kind != kind:
                        raise GovernanceError("governance_reference_unresolved")
                    node = records[identity]
                    records[identity] = replace(node, parents=node.parents | {original} | parents)
            # plan_relations treats versions as undirected. One edge per
            # adjacent revision connects the entire history without a clique.
            for versions in revisions.values():
                for (_, earlier), (_, later) in pairwise(sorted(versions)):
                    used_edges += 1
                    if used_edges > MAX_EDGES:
                        raise GovernanceError("governance_scan_limit")
                    node = records[later]
                    records[later] = replace(node, versions=node.versions | {earlier})
            graph = ReconcileGraph(
                db,
                self.ingest.access.instance_id,
                namespace[len(prefix) :],
                self._stored_links,
                _digest,
            )
            receipts = [row["receipt_id"] for row in rows if row["links_digest"] is not None]
            records = graph.merge(records, receipts)
            chat = ChatGraph(graph)
            records = MemoryGraph(graph, chat).merge(records, receipts)
            records = ProfileGraph(graph, chat, profile_origins).merge(records, receipts)
            records = chat.merge(records, receipts)
        return records
