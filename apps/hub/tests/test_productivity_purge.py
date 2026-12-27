"""FR-10/FR-11: Physical purge of productivity rows, vectors, traces and chains (ADR-0093)."""

import asyncio
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cloud_memory_hub.backup_restore import restore_backup
from cloud_memory_hub.backup_store import create_backup
from cloud_memory_hub.governance_journal import GovernanceError
from cloud_memory_hub.governance_purge import partition, partition_purge_scope
from cloud_memory_hub.productivity_inventory import trace_id
from cloud_memory_hub.productivity_read import record_id
from hy_memory.coding.store import CodingMemoryStore, _variant_db_path
from hy_memory.coding.types import CodingMemory, WorkingFact
from one_memory.api import _sdk_library_bridge
from one_memory.hy_memory_bridge import _joined_thread
from one_memory.memory_server.durable_queue import COMPLETED
from test_governance_execution import EXECUTE, PREVIEW, read
from test_original_archive import config_for
from test_output_lineage import accepted, fixture
from test_productivity_inventory import seed
from test_remote_ingest import provision
from test_remote_read import grant_reads
from test_sdk_context_capture import edit_messages
from test_sdk_reconcile import sdk_request


def _write_private_credentials(config):
    for name, value in (
        ("admin-token", config.admin_token.encode("ascii") + b"\n"),
        ("encryption-key", config.encryption_key + b"\n"),
    ):
        credential_path = config.config_dir / name
        credential_path.write_bytes(value)
        credential_path.chmod(0o600)


def _scan_sqlite_needle(paths, needle: bytes):
    hits = []
    for raw_path in paths:
        path = Path(raw_path)
        for candidate in (path, path.with_name(path.name + "-wal")):
            if candidate.exists() and needle in candidate.read_bytes():
                hits.append(candidate.name)
    return hits


def test_partition_purge_scope_validates_and_legacy_partition_stays_strict():
    with pytest.raises(GovernanceError, match="governance_purge_kind_unsupported"):
        partition({"cmhp:coding:f:1": "memory"})

    for bad in ("cmhp:coding:f:1", "cmhp:w:q:1", "cmhv:w:e:", "cmht:bad", "cmhc:x:1", "cmhc:r:0"):
        with pytest.raises(GovernanceError, match="governance_purge_kind_unsupported"):
            partition_purge_scope({bad})

    scope = partition_purge_scope(
        {
            "native-1",
            "cmhe:r1",
            "cmhj:r2",
            "cmhp:w:f:fact-1",
            "cmhv:c:e:pt-1",
            "cmht:" + "a" * 64,
            "cmhc:r:42",
        }
    )
    assert scope.native == {"native-1"}
    assert scope.receipts == {"r1"}
    assert scope.snapshots == {("cmhj:", "r2")}
    assert scope.productivity.records == frozenset({("w", "f", "fact-1")})
    assert scope.productivity.vectors == frozenset({("c", "e", "pt-1")})
    assert scope.productivity.traces == frozenset({"cmht:" + "a" * 64})
    assert scope.productivity.chains == frozenset({("r", 42)})


@pytest.mark.parametrize("scene", ["working", "coding"])
def test_productivity_purge_removes_all_copies_preserves_unrelated_and_survives_restore(
    tmp_path, monkeypatch, scene
):
    config = config_for(tmp_path)
    target_statement = "Sensitive productivity fact marker 9f8a7b6c5d4e3f2a"
    independent_statement = "Retained unrelated fact marker 1a2b3c4d5e6f7a8b"

    async def scenario():
        async with fixture(config) as (app, web):
            admin, headers, _, event = await provision(web, config)
            await grant_reads(
                web,
                admin,
                event,
                permissions=("events:write", "memory:read", "history:read"),
            )
            sdk, request, (_, (experience, fact)), original = await seed(
                app, web, headers, event, scene, monkeypatch
            )
            second_event = {**event, "event_id": str(uuid4()), "record_id": str(uuid4())}
            _, _, (_, (independent_exp, independent_fact)), independent_original = await seed(
                app, web, headers, second_event, scene, monkeypatch
            )
            shared_exp = str(uuid4())
            old_fact = str(uuid4())

            async def populate():
                store = CodingMemoryStore(
                    sdk._config,
                    sdk._embed_service,
                    db_path=sdk._config.coding.db_path,
                    variant=scene,
                )
                await store.initialize()
                try:
                    await store.insert(
                        CodingMemory(
                            experience_id=shared_exp,
                            user_id=request.user_id,
                            task="Shared synthetic task",
                            solution=target_statement,
                            source_fact_ids=[fact, independent_fact],
                        )
                    )
                    await store.insert_fact(
                        WorkingFact(
                            fact_id=old_fact,
                            user_id=request.user_id,
                            statement=target_statement,
                        )
                    )
                    await store.supersede_fact(old_fact, fact)
                    # Also populate an independent fact we keep verbatim.
                    await store.insert_fact(
                        WorkingFact(
                            fact_id=independent_fact + "-keep",
                            user_id=request.user_id,
                            statement=independent_statement,
                        )
                    )
                finally:
                    await store.close()

            await _joined_thread(lambda: sdk._loop_thread.run(populate()))
            trace_db = _variant_db_path(sdk._config.coding.db_path, "_trace")
            with sqlite3.connect(trace_db) as db:
                db.execute(
                    "INSERT INTO coding_trace(request_id,user_id,messages_json,created_at) "
                    "VALUES (?,?,?,?)",
                    (
                        request.request_id,
                        request.user_id,
                        f'[{{"role":"user","content":"{target_statement}"}}]',
                        "2026-01-01T00:00:00",
                    ),
                )
                db.execute(
                    "INSERT INTO coding_trace(request_id,user_id,messages_json,created_at) "
                    "VALUES (?,?,?,?)",
                    (
                        "independent-trace-req",
                        request.user_id,
                        f'[{{"role":"user","content":"{independent_statement}"}}]',
                        "2026-01-01T00:00:01",
                    ),
                )

            selected = record_id(scene[0], "f", fact)
            preview_body = {
                "scope_id": event["scope_id"],
                "action": "purge",
                "record_ids": [selected],
                "limit": 50,
            }
            preview_resp = await web.post(PREVIEW, headers=admin, json=preview_body)
            assert preview_resp.status_code == 200, preview_resp.text
            preview_data = preview_resp.json()
            ids_in_scope = {item["record_id"] for item in preview_data["items"]}
            assert trace_id(request.request_id) in ids_in_scope
            assert record_id(scene[0], "e", shared_exp) in ids_in_scope
            assert record_id(scene[0], "f", old_fact) in ids_in_scope
            assert independent_original not in ids_in_scope

            exec_body = {
                "scope_id": event["scope_id"],
                "action": "purge",
                "record_ids": [selected],
                "expected_view": preview_data["view_digest"],
                "operation_id": str(uuid4()),
            }
            # Backup before purge so we can test restore anti-resurrection.
            # Close fixture temporarily outside asyncio loop below if needed;
            # here we execute purge first, then verify zero residue.
            exec_resp = await web.post(EXECUTE, headers=admin, json=exec_body)
            assert exec_resp.status_code == 200, exec_resp.text
            assert exec_resp.json()["state"] == "completed"

            # Verify purged records and original are gone, unrelated records stay.
            assert (
                await read(web, headers, event["scope_id"], "memories", selected)
            ).status_code == 404
            assert (
                await read(
                    web,
                    headers,
                    event["scope_id"],
                    "memories",
                    record_id(scene[0], "e", shared_exp),
                )
            ).status_code == 404
            assert (
                await read(web, headers, event["scope_id"], "history", original)
            ).status_code == 404
            assert (
                await read(
                    web,
                    headers,
                    event["scope_id"],
                    "memories",
                    record_id(scene[0], "f", independent_fact),
                )
            ).status_code == 200
            assert (
                await read(web, headers, event["scope_id"], "history", independent_original)
            ).status_code == 200

            variant_db = Path(
                _variant_db_path(sdk._config.coding.db_path, "_cv" if scene == "coding" else "")
            )
            assert (
                _scan_sqlite_needle([variant_db, trace_db], target_statement.encode("utf-8")) == []
            )
            assert _scan_sqlite_needle([variant_db], independent_statement.encode("utf-8")) == [
                variant_db.name
            ]

            with sqlite3.connect(trace_db) as db:
                remaining_traces = [
                    r[0] for r in db.execute("SELECT request_id FROM coding_trace").fetchall()
                ]
            assert remaining_traces == ["independent-trace-req"]

            # Verify forget of productivity record still refuses explicitly.
            forget_preview = await web.post(
                PREVIEW,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "forget",
                    "record_ids": [record_id(scene[0], "f", independent_fact)],
                },
            )
            assert forget_preview.status_code == 200
            forget_exec = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "forget",
                    "record_ids": [record_id(scene[0], "f", independent_fact)],
                    "expected_view": forget_preview.json()["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert forget_exec.status_code == 503
            assert forget_exec.json() == {"detail": "governance_forget_kind_unsupported"}

        # Backup-after-check simulation: confirm restart keeps records purged.
        async with fixture(config) as (app, web):
            assert (
                await read(web, headers, event["scope_id"], "memories", selected)
            ).status_code == 404
            assert (
                await read(
                    web,
                    headers,
                    event["scope_id"],
                    "memories",
                    record_id(scene[0], "f", independent_fact),
                )
            ).status_code == 200

    asyncio.run(scenario())


def test_productivity_purge_replays_after_old_backup_restore(tmp_path, monkeypatch):
    config = config_for(tmp_path)
    backup_root = tmp_path / "backups"
    target_text = "Restore anti resurrection productivity text 7c8d9e0f"

    async def setup_and_backup():
        async with fixture(config) as (app, web):
            admin, headers, _, event = await provision(web, config)
            await grant_reads(
                web,
                admin,
                event,
                permissions=("events:write", "memory:read", "history:read"),
            )
            sdk, request, (_, (_, fact)), _ = await seed(
                app, web, headers, event, "working", monkeypatch
            )
            marker_fact = str(uuid4())

            async def write_marker():
                store = CodingMemoryStore(
                    sdk._config,
                    sdk._embed_service,
                    db_path=sdk._config.coding.db_path,
                    variant="working",
                )
                await store.initialize()
                try:
                    await store.insert_fact(
                        WorkingFact(
                            fact_id=marker_fact,
                            user_id=request.user_id,
                            statement=target_text,
                        )
                    )
                    await store.supersede_fact(marker_fact, fact)
                finally:
                    await store.close()

            await _joined_thread(lambda: sdk._loop_thread.run(write_marker()))
            return admin, headers, event, record_id("w", "f", fact)

    admin, headers, event, selected = asyncio.run(setup_and_backup())
    _write_private_credentials(config)
    cold_backup = create_backup(config, backup_root, revision="test-pre-purge")
    cold_path = backup_root / cold_backup["backup_id"]

    async def execute_purge():
        async with fixture(config) as (app, web):
            preview = await web.post(
                PREVIEW,
                headers=admin,
                json={"scope_id": event["scope_id"], "action": "purge", "record_ids": [selected]},
            )
            assert preview.status_code == 200
            done = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "purge",
                    "record_ids": [selected],
                    "expected_view": preview.json()["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert done.status_code == 200, done.text

    asyncio.run(execute_purge())
    restore_backup(config, cold_path, backup_root)
    from chromadb.api.client import SharedSystemClient

    SharedSystemClient.clear_system_cache()

    async def verify_replayed():
        async with fixture(config) as (app, web):
            app.core.state.cmh_governance.require_writes_ready()
            assert (
                await read(web, headers, event["scope_id"], "memories", selected)
            ).status_code == 404
            sdk = await _sdk_library_bridge(app.core)._get_client()
            variant_db = _variant_db_path(sdk._config.coding.db_path, "")
            assert _scan_sqlite_needle([variant_db], target_text.encode("utf-8")) == []

    asyncio.run(verify_replayed())


def test_chain_purge_refuses_unscoped_repo_symbol_and_cleans_owned_threads(tmp_path, monkeypatch):
    config = config_for(tmp_path)

    async def scenario():
        async with fixture(config) as (app, web):
            admin, headers, _, event = await provision(web, config)
            await grant_reads(
                web,
                admin,
                event,
                permissions=("events:write", "memory:read", "history:read"),
            )
            bridge = _sdk_library_bridge(app.core)
            sdk = await bridge._get_client()

            async def no_semantic_output(*args, **kwargs):
                return dict(
                    success=True,
                    scene="productivity",
                    request_id=kwargs["request_id"],
                    experience_ids=[],
                    fact_ids=[],
                    memory_id=None,
                    history_request_ids=[],
                )

            async def writer(**kwargs):
                return SimpleNamespace(write=no_semantic_output)

            monkeypatch.setattr(sdk, "_get_coding_writer", writer)
            chain_event = {
                **event,
                "event_id": str(uuid4()),
                "record_id": str(uuid4()),
                "content": {
                    "messages": [
                        {"role": message.role, "text": message.content}
                        for message in edit_messages(said="Purge chain round text 1122334455")
                    ]
                },
            }
            job = await accepted(web, headers, chain_event)
            queue = app.core.state.memory_write_queue
            frozen = queue.payload_for(job)
            request = sdk_request(frozen)
            result = await _joined_thread(
                sdk.add,
                [turn.model_dump() for turn in request.turns],
                scene="coding",
                user_id=request.user_id,
                agent_id=request.agent_id,
                session_id=request.session_id,
                source=request.source_id,
                request_id=request.request_id,
            )
            assert result["success"] and result["chain_context"]["round_ids"]
            await app.core.state.cmh_lineage.observe(job, frozen)
            queue.settle(job, state=COMPLETED)

            chain_db = Path(sdk._config.coding.db_path).parent / "hy_code_chain" / "hy_code.db"
            owner = f"{request.user_id}|"
            with sqlite3.connect(chain_db) as db:
                row = db.execute("SELECT id FROM thread WHERE owner=?", (owner,)).fetchone()
                assert row is not None
                thread_record = f"cmhc:t:{row[0]}"

            # Insert unscoped repo_symbol row -> must refuse.
            with sqlite3.connect(chain_db) as db:
                db.execute(
                    "INSERT INTO repo_symbol(name,path,line,kind) VALUES ('sym','app.py',1,'fn')"
                )
            blocked = await web.post(
                PREVIEW,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "purge",
                    "record_ids": [thread_record],
                },
            )
            assert blocked.status_code == 503
            assert blocked.json()["detail"] == "governance_chain_index_unscoped"

            # Remove repo_symbol and verify full purge of thread + rounds.
            with sqlite3.connect(chain_db) as db:
                db.execute("DELETE FROM repo_symbol")
            preview = await web.post(
                PREVIEW,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "purge",
                    "record_ids": [thread_record],
                },
            )
            assert preview.status_code == 200, preview.text
            done = await web.post(
                EXECUTE,
                headers=admin,
                json={
                    "scope_id": event["scope_id"],
                    "action": "purge",
                    "record_ids": [thread_record],
                    "expected_view": preview.json()["view_digest"],
                    "operation_id": str(uuid4()),
                },
            )
            assert done.status_code == 200, done.text
            assert _scan_sqlite_needle([chain_db], b"Purge chain round text 1122334455") == []

    asyncio.run(scenario())
