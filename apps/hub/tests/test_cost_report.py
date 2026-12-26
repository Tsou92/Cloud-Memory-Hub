"""Cost estimation is an estimate with named gaps, never a guessed bill."""

import sqlite3
from types import SimpleNamespace

import pytest
from cloud_memory_hub.console_api import usage_routes
from cloud_memory_hub.cost_report import (
    BUILTIN_PRICES,
    build_cost_report,
    estimate_cost,
    load_prices,
)
from cloud_memory_hub.remote_access import AccessError
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.testclient import TestClient

# Weekday follows SQLite's %w: 0=Sunday. 1=Monday, 6=Saturday.
MONDAY = 1
SATURDAY = 6


def _database(path, rows):
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE model_request_audit ("
        "model TEXT, started_at TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, "
        "cached_prompt_tokens INTEGER, total_tokens INTEGER)"
    )
    connection.executemany(
        "INSERT INTO model_request_audit VALUES (?,?,?,?,?,?)",
        rows,
    )
    connection.commit()
    connection.close()


def _row(model, weekday, hour, prompt, completion=0, cached=0, requests=1):
    return (model, weekday, hour, requests, prompt, completion, cached, prompt + completion)


def test_prices_known_models_and_names_unknown_ones(tmp_path):
    database = tmp_path / "one-memory.sqlite3"
    _database(
        database,
        [
            ("claude-opus-5-5", "2026-11-17T12:00:00Z", 1_000_000, 1_000_000, 0, 2_000_000),
            ("custom-gateway-model", "2026-11-17T12:00:00Z", 10, 1, 0, 11),
        ],
    )
    report = build_cost_report(tmp_path, environ={})
    assert report["available"] is True
    assert report["currency"] == "USD"
    assert report["estimated"] is True
    assert report["total"] == 24.0
    assert report["priced_requests"] == 1
    assert report["unpriced_requests"] == 1
    assert report["unpriced_models"] == ["custom-gateway-model"]
    priced = {item["model"]: item for item in report["models"]}
    assert priced["claude-opus-5-5"]["estimated_cost"] == 24.0
    assert priced["custom-gateway-model"]["estimated_cost"] is None


def test_cache_reads_are_not_billed_twice():
    total = estimate_cost(
        [_row("claude-opus-5-5", MONDAY, 12, 1_000_000, 0, 500_000)], BUILTIN_PRICES
    )
    # 500k fresh input at $4/M plus 500k cache reads at $0.20/M.
    assert total["total"] == 2.1


def test_cached_tokens_are_clamped_to_prompt_tokens():
    total = estimate_cost([_row("claude-opus-5-5", MONDAY, 12, 100, 0, 1_000_000)], BUILTIN_PRICES)
    assert total["total"] == round(100 * 0.20 / 1_000_000, 6)


def test_provider_prefixed_model_names_use_the_builtin_price():
    total = estimate_cost(
        [_row("anthropic/claude-opus-5-5", MONDAY, 12, 1_000_000)], BUILTIN_PRICES
    )
    assert total["total"] == 4.0


def test_deepseek_peak_and_off_peak_are_split_by_utc_hour():
    # 02:00 UTC on Monday is peak; 12:00 UTC is off-peak (half price).
    peak = estimate_cost(
        [_row("deepseek-v4.1-flash", MONDAY, 2, 1_000_000, 1_000_000)], BUILTIN_PRICES
    )
    off = estimate_cost(
        [_row("deepseek-v4.1-flash", MONDAY, 12, 1_000_000, 1_000_000)], BUILTIN_PRICES
    )
    assert peak["total"] == 0.30 + 1.20
    assert off["total"] == 0.15 + 0.60
    assert peak["models"][0]["peak_requests"] == 1
    assert off["models"][0]["off_peak_requests"] == 1


def test_deepseek_weekend_is_off_peak_all_day():
    total = estimate_cost([_row("deepseek-flash", SATURDAY, 2, 1_000_000, 0)], BUILTIN_PRICES)
    assert total["total"] == 0.15


def test_missing_start_time_is_estimated_at_peak():
    total = estimate_cost(
        [("deepseek-flash", None, None, 1, 1_000_000, 0, 0, 1_000_000)], BUILTIN_PRICES
    )
    assert total["total"] == 0.30


def test_configuration_overrides_the_builtin_table(tmp_path):
    raw = '{"claude-opus-5-5":{"input":1,"output":2,"cache_read":0.5}}'
    prices, source = load_prices({"CMH_MODEL_PRICES": raw})
    assert source == "configured"
    assert prices["claude-opus-5-5"]["input"] == 1.0
    database = tmp_path / "one-memory.sqlite3"
    _database(
        database,
        [("claude-opus-5-5", "2026-11-17T12:00:00Z", 1_000_000, 1_000_000, 0, 2_000_000)],
    )
    report = build_cost_report(tmp_path, environ={"CMH_MODEL_PRICES": raw})
    assert report["prices_source"] == "configured"
    assert report["total"] == 3.0


def test_configuration_can_define_peak_and_off_peak():
    raw = (
        '{"gateway-model":{"input":2,"output":4,"cache_read":0.2,'
        '"off_peak":{"input":1,"output":2,"cache_read":0.1},'
        '"peak_windows_utc":[["01:00","04:00"]],"peak_weekdays":[0,1,2,3,4]}}'
    )
    prices, source = load_prices({"CMH_MODEL_PRICES": raw})
    assert source == "configured"
    peak = estimate_cost([_row("gateway-model", MONDAY, 2, 1_000_000, 0)], prices)
    off = estimate_cost([_row("gateway-model", MONDAY, 5, 1_000_000, 0)], prices)
    assert peak["total"] == 2.0 and off["total"] == 1.0


@pytest.mark.parametrize("raw", ["not json", "[]", '{"m":{"input":-1,"output":1}}', "{}"])
def test_broken_configuration_falls_back_to_the_builtin_table(raw):
    prices, source = load_prices({"CMH_MODEL_PRICES": raw})
    assert prices is BUILTIN_PRICES and source == "builtin_config_invalid"


def test_missing_audit_store_is_reported_not_zeroed(tmp_path):
    report = build_cost_report(tmp_path, environ={})
    assert report["available"] is False
    assert report["reason"] == "audit_store_missing"
    assert "total" not in report


def _client(core):
    class Admin:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] == "http":
                scope.setdefault("state", {})["cmh_admin"] = True
            await self.app(scope, receive, send)

    def access_error(_request: Request, error: AccessError):
        return JSONResponse({"detail": error.code}, status_code=error.status)

    return TestClient(
        Starlette(
            routes=usage_routes(core),
            middleware=[Middleware(Admin)],
            exception_handlers={AccessError: access_error},
        )
    )


def _core(tmp_path, report=None):
    class Store:
        def report(self):
            return report or {
                "request_count": 2,
                "succeeded": 2,
                "failed": 0,
                "in_flight": 0,
                "prompt_tokens": 1_000_000,
                "completion_tokens": 1_000_000,
                "total_tokens": 2_000_000,
            }

    return SimpleNamespace(
        state=SimpleNamespace(
            model_request_audit_store=Store(),
            settings=SimpleNamespace(data_dir=tmp_path),
        )
    )


def test_usage_endpoint_adds_cost_without_touching_the_existing_fields(tmp_path):
    _database(
        tmp_path / "one-memory.sqlite3",
        [("claude-opus-5-5", "2026-11-17T12:00:00Z", 1_000_000, 1_000_000, 0, 2_000_000)],
    )
    client = _client(_core(tmp_path))
    response = client.get("/hub/v1/console/usage")
    assert response.status_code == 200
    body = response.json()
    assert body["request_count"] == 2
    assert body["billing"] == "provider_statement_is_authoritative"
    assert body["cost"]["available"] is True
    assert body["cost"]["total"] == 24.0
    assert client.get("/hub/v1/console/usage?x=1").status_code == 422


def test_usage_endpoint_flattens_the_nested_audit_summary(tmp_path):
    """The store nests totals under "summary"; the page reads them at top level."""
    _database(
        tmp_path / "one-memory.sqlite3",
        [("claude-opus-5-5", "2026-11-17T12:00:00Z", 1_000_000, 0, 0, 1_000_000)],
    )
    core = _core(
        tmp_path,
        report={
            "summary": {
                "request_count": 3,
                "succeeded": 2,
                "failed": 1,
                "in_flight": 0,
                "prompt_tokens": 1_000_000,
                "completion_tokens": 0,
                "total_tokens": 1_000_000,
            },
            "requests": [],
            "by_minute": [],
        },
    )
    body = _client(core).get("/hub/v1/console/usage").json()
    assert body["request_count"] == 3
    assert body["succeeded"] == 2 and body["failed"] == 1
    assert body["prompt_tokens"] == 1_000_000
    assert body["summary"]["request_count"] == 3
    assert body["cost"]["total"] == 4.0


def test_usage_endpoint_without_settings_still_answers(tmp_path):
    core = _core(tmp_path)
    core.state.settings = None
    client = _client(core)
    body = client.get("/hub/v1/console/usage").json()
    assert body["cost"] == {
        "schema_version": 1,
        "available": False,
        "reason": "settings_missing",
    }


def _full_audit_db(path, rows):
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE model_request_audit ("
        "audit_id TEXT PRIMARY KEY, request_id TEXT, prompt_stage TEXT, "
        "model TEXT, started_at TEXT, outcome TEXT, error_type TEXT, "
        "prompt_tokens INTEGER, completion_tokens INTEGER, "
        "cached_prompt_tokens INTEGER, total_tokens INTEGER)"
    )
    connection.executemany(
        "INSERT INTO model_request_audit VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    connection.commit()
    connection.close()


def _receipts_db(path, rows):
    import json

    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE cmh_event_receipts (request_id TEXT PRIMARY KEY, payload_json TEXT NOT NULL)"
    )
    connection.executemany(
        "INSERT INTO cmh_event_receipts VALUES (?,?)",
        [(req_id, json.dumps({"content": {"metadata": meta}})) for req_id, meta in rows],
    )
    connection.commit()
    connection.close()


def test_updated_pricing_models_and_official_sources():
    assert BUILTIN_PRICES["claude-opus-5-6"]["input"] == 4.0
    assert BUILTIN_PRICES["claude-opus-5-6"]["output"] == 20.0
    assert BUILTIN_PRICES["claude-sonnet-5-6"]["input"] == 2.0
    assert BUILTIN_PRICES["claude-sonnet-5-6"]["output"] == 10.0
    assert BUILTIN_PRICES["gpt-6"]["input"] == 8.0
    assert BUILTIN_PRICES["gpt-6.3-astra"]["output"] == 40.0
    assert BUILTIN_PRICES["gemini-3.1-pro"]["input"] == 2.0
    assert BUILTIN_PRICES["gemini-3.1-pro"]["output"] == 12.0


def test_breakdown_reconciles_history_daily_unknown_and_ask_memory(tmp_path):
    audit_db = tmp_path / "one-memory.sqlite3"
    access_db = tmp_path / "remote-access.sqlite3"
    _full_audit_db(
        audit_db,
        [
            # History import: $4 + $20 = $24
            (
                "a1",
                "cmh:req:import-1",
                "extract",
                "claude-opus-5-6",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                1_000_000,
                0,
                2_000_000,
            ),
            # Legacy alias historical_import: $2 + $10 = $12
            (
                "a2",
                "cmh:req:import-2",
                "extract",
                "claude-sonnet-5-6",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                1_000_000,
                0,
                2_000_000,
            ),
            # Daily: visible_hook ($8 + $40 = $48)
            (
                "a3",
                "cmh:req:hook",
                "extract",
                "gpt-6",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                1_000_000,
                0,
                2_000_000,
            ),
            # Daily: incremental_capture ($2 + $12 = $14)
            (
                "a4",
                "cmh:req:watch",
                "extract",
                "gemini-3.1-pro",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                1_000_000,
                0,
                2_000_000,
            ),
            # Daily: explicit remember (missing usage)
            (
                "a5",
                "cmh:req:remember",
                "extract",
                "gpt-6",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                None,
                None,
                None,
                None,
            ),
            # Daily: explicit handoff (unpriced model)
            (
                "a6",
                "cmh:req:handoff",
                "extract",
                "custom-unpriced",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                500,
                500,
                0,
                1000,
            ),
            # Daily + Ask Memory succeeded ($8)
            (
                "a7",
                "cmh:ask:1",
                "ask_memory",
                "gpt-6.3-astra",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                0,
                0,
                1_000_000,
            ),
            # Daily + Ask Memory cancelled
            (
                "a8",
                "cmh:ask:2",
                "ask_memory",
                "gpt-6.3-astra",
                "2026-12-26T12:00:00Z",
                "failed",
                "cancelled",
                None,
                None,
                None,
                None,
            ),
            # Daily + Ask Memory missing usage
            (
                "a9",
                "cmh:ask:3",
                "ask_memory",
                "gpt-6.3-astra",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                None,
                None,
                None,
                None,
            ),
            # Unknown: legacy receipt without capture_kind ($4)
            (
                "a10",
                "cmh:req:legacy",
                "extract",
                "claude-opus-5-5",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                0,
                0,
                1_000_000,
            ),
            # Unknown: purged / missing receipt ($2)
            (
                "a11",
                "cmh:req:purged",
                "extract",
                "claude-sonnet-5-5",
                "2026-12-26T12:00:00Z",
                "succeeded",
                None,
                1_000_000,
                0,
                0,
                1_000_000,
            ),
        ],
    )
    _receipts_db(
        access_db,
        [
            ("cmh:req:import-1", {"capture_kind": "history_import"}),
            ("cmh:req:import-2", {"capture_kind": "historical_import"}),
            ("cmh:req:hook", {"capture_kind": "visible_hook"}),
            ("cmh:req:watch", {"capture_kind": "incremental_capture"}),
            ("cmh:req:remember", {"agent_access_kind": "remember"}),
            ("cmh:req:handoff", {"agent_access_kind": "handoff"}),
            ("cmh:req:legacy", {"adapter_id": "claude-code"}),
        ],
    )

    core = _core(tmp_path)
    core.state.cmh_ingest = SimpleNamespace(access=SimpleNamespace(path=access_db))
    body = _client(core).get("/hub/v1/console/usage").json()
    cost = body["cost"]

    assert cost["price_table_date"] == "2026-12-26"
    assert cost["unit"] == "USD per 1M tokens"
    assert cost["currency"] == "USD"
    providers = {item["provider"]: item["official_url"] for item in cost["price_sources"]}
    assert set(providers) == {"Anthropic", "OpenAI", "DeepSeek", "Google Gemini"}
    assert all(url.startswith("https://") for url in providers.values())

    cats = cost["categories"]
    hist, daily, unknown = cats["history_import"], cats["daily_operation"], cats["unknown"]
    assert hist["requests"] == 2 and hist["estimated_cost"] == 36.0
    assert daily["requests"] == 7 and daily["estimated_cost"] == 70.0
    assert daily["cancelled"] == 1 and daily["missing_usage_requests"] == 2
    assert daily["unpriced_models"] == ["custom-unpriced"]
    assert unknown["requests"] == 2 and unknown["estimated_cost"] == 6.0

    # Strict reconciliation: categories sum == top-level totals.
    assert hist["requests"] + daily["requests"] + unknown["requests"] == 11
    assert (
        hist["priced_requests"] + daily["priced_requests"] + unknown["priced_requests"]
        == cost["priced_requests"]
    )
    assert (
        hist["unpriced_requests"] + daily["unpriced_requests"] + unknown["unpriced_requests"]
        == cost["unpriced_requests"]
    )
    assert (
        round(hist["estimated_cost"] + daily["estimated_cost"] + unknown["estimated_cost"], 6)
        == cost["total"]
    )
    assert hist["prompt_tokens"] + daily["prompt_tokens"] + unknown["prompt_tokens"] == sum(
        m["prompt_tokens"] for m in cost["models"]
    )
    assert hist["completion_tokens"] + daily["completion_tokens"] + unknown[
        "completion_tokens"
    ] == sum(m["completion_tokens"] for m in cost["models"])
    assert hist["total_tokens"] + daily["total_tokens"] + unknown["total_tokens"] == sum(
        m["total_tokens"] for m in cost["models"]
    )

    ask = cost["ask_memory"]
    assert ask["requests"] == 3
    assert ask["succeeded"] == 2
    assert ask["failed"] == 1
    assert ask["cancelled"] == 1
    assert ask["missing_usage_requests"] == 1
    assert ask["estimated_cost"] == 8.0
    assert ask["total_tokens"] == 1_000_000
