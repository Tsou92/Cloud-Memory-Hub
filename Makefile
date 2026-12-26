.PHONY: check format prepare-upstream check-runtime check-upstream check-web check-container check-claude check-claude-recall probe-sdk-governance probe-sdk-governance-links probe-sdk-reconciliation probe-productivity-read probe-original-archive probe-output-lineage

check:
	uv run --locked ruff format --check scripts tests apps/hub/src apps/hub/tests
	uv run --locked ruff check scripts tests apps/hub/src apps/hub/tests
	uv run --locked python -m unittest discover -s tests -v
	uv run --locked python -m scripts.check_repository
	uv run --locked python -m scripts.check_secrets
	git diff --check
	git diff --cached --check

format:
	uv run --locked ruff format scripts tests apps/hub/src apps/hub/tests

.PHONY: build-setup-package
build-setup-package:
	uv tool run --from uv==0.12.5 uv python install 3.12.13 --install-dir .local/setup-python --no-bin
	uv run --locked python -m scripts.build_setup_package --runtime .local/setup-python/cpython-3.12.13-macos-aarch64-none --output dist/cloud-memory-hub-setup-preview-macos-arm64.zip

prepare-upstream:
	uv run --locked python -m scripts.prepare_upstream

check-runtime: prepare-upstream
	uv run --locked python .local/upstream/hy-memory/memhub/scripts/fetch_embedding_model.py
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub pytest -q

.PHONY: probe-diagnostic-inventory
probe-diagnostic-inventory: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_diagnostic_inventory.py

.PHONY: probe-diagnostic-file-execution
probe-diagnostic-file-execution: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_diagnostic_file_execution.py

.PHONY: probe-core-diagnostic-maintenance
probe-core-diagnostic-maintenance: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_core_diagnostic_maintenance.py

check-claude: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_claude_native.py

check-claude-recall: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_claude_recall.py

.PHONY: probe-automatic-session-handoff
probe-automatic-session-handoff: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_automatic_session_handoff.py

probe-sdk-governance: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_sdk_governance.py

probe-sdk-governance-links: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_sdk_governance_links.py

probe-sdk-reconciliation: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_sdk_reconciliation.py

probe-productivity-read: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_productivity_read.py

probe-original-archive: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_original_archive.py

probe-output-lineage: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_output_lineage.py

.PHONY: probe-input-context
probe-input-context: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_input_context.py

.PHONY: probe-reconcile-inputs
probe-reconcile-inputs: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_reconcile_inputs.py

.PHONY: probe-record-origins
probe-record-origins: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_record_origins.py

.PHONY: probe-reconcile-graph
probe-reconcile-graph: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_reconcile_graph.py

.PHONY: probe-chat-history
probe-chat-history: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_chat_history.py

.PHONY: probe-chat-graph
probe-chat-graph: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_chat_graph.py

.PHONY: probe-chat-reconcile
probe-chat-reconcile: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_chat_reconcile.py

.PHONY: check-memory-origins probe-memory-origins
check-memory-origins: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub --with faiss-cpu==1.15.1 --with qdrant-client==1.19.1 python -m pytest -q tests/test_memory_origins.py

probe-memory-origins: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_memory_origins.py

.PHONY: probe-memory-graph
probe-memory-graph: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_memory_graph.py

.PHONY: probe-profile-evidence
probe-profile-evidence: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_profile_evidence.py

.PHONY: probe-profile-graph
probe-profile-graph: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_profile_graph.py

.PHONY: probe-derived-lifecycle
probe-derived-lifecycle: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_derived_lifecycle.py

check-upstream: prepare-upstream
	uv run --locked python .local/upstream/hy-memory/memhub/scripts/fetch_embedding_model.py
	@set -eu; sdk_path=$$(mktemp -d "$${TMPDIR:-/tmp}/cmh-core-sdk.XXXXXX"); \
	trap 'rm -rf -- "$$sdk_path"' EXIT; \
	ln -s "$(CURDIR)/.local/upstream/hy-memory/hy_memory" "$$sdk_path/hy_memory"; \
	cd .local/upstream/hy-memory/memhub; \
	PYTHONPATH="$$sdk_path:$(CURDIR)/scripts" uv tool run --from uv==0.12.5 uv run --no-project -- bash scripts/run-tests-isolated.sh core-pr -q -p verify_core_sdk_source

check-container:
	docker build --platform linux/amd64 --tag cloud-memory-hub:development .
	uv run --locked python -m scripts.smoke_container
	uv run --locked python -m scripts.smoke_managed_updates

check-web:
	docker build --platform linux/amd64 --target web-tests .

.PHONY: probe-governance-execution
probe-governance-execution: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_governance_execution.py

.PHONY: probe-drain-quiescence
probe-drain-quiescence: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_drain_quiescence.py

.PHONY: probe-entity-inventory
probe-entity-inventory: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_entity_inventory.py

.PHONY: probe-productivity-forget-guard
probe-productivity-forget-guard: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_productivity_forget_guard.py

.PHONY: probe-chroma-delete-replay
probe-chroma-delete-replay: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_chroma_delete_replay.py

.PHONY: probe-inflight-governance
probe-inflight-governance: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_inflight_governance.py

.PHONY: probe-write-effects
probe-write-effects: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_write_effects.py

.PHONY: probe-diagnostic-quiescence
probe-diagnostic-quiescence: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_diagnostic_quiescence.py

.PHONY: probe-diagnostic-content
probe-diagnostic-content: prepare-upstream
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python ../../scripts/probe_diagnostic_content.py

.PHONY: check-continuity
check-continuity: prepare-upstream
	uv run --locked python .local/upstream/hy-memory/memhub/scripts/fetch_embedding_model.py
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub python -c 'from cloud_memory_hub.source_history import _semantic_scores, _default_embedder; assert _semantic_scores(_default_embedder(), "备份", ["最近请求:定时备份"]) is not None'
	uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub pytest -q tests/test_continuity_quality.py

.PHONY: check-stability
CMH_STABILITY_ROUNDS ?= 100
check-stability: prepare-upstream
	CMH_STABILITY_ROUNDS=$(CMH_STABILITY_ROUNDS) uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub pytest -q -s tests/test_sqlite_cursor_lock_cleanup.py::test_repeated_ingest_recall_and_cache_rotation
