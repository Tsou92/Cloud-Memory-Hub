"""Thin administrator routes using the existing authenticated Hub boundary."""

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.routing import Route

from cloud_memory_hub.console_correct import CorrectRequest, correct_memory
from cloud_memory_hub.console_read import ConsolePageRequest
from cloud_memory_hub.cost_report import build_cost_report
from cloud_memory_hub.decision_conflicts import ResolveDecisionConflictRequest
from cloud_memory_hub.read_contract import READ_OPERATIONS, ListRequest, ScopeRequest
from cloud_memory_hub.remote_access import AccessError
from cloud_memory_hub.remote_api import read_body, require_admin, response


def usage_routes(core):
    """Content-free model usage for the administrator console (requirement 9).

    Reuses the Core audit store that already records every precipitation call.
    It reports counts and token totals only — never prompts, responses or
    provider identifiers beyond the stage name.
    """

    async def usage(request: Request):
        require_admin(request)
        if request.method not in {"GET", "HEAD"}:
            raise AccessError("method_not_allowed", 405)
        if request.query_params:
            raise AccessError("invalid_request", 422)
        store = getattr(core.state, "model_request_audit_store", None)
        if store is None:
            raise AccessError("usage_unavailable", 503)
        try:
            report = await run_in_threadpool(store.report)
        except Exception:
            raise AccessError("usage_unavailable", 503) from None
        # The audit store nests its totals under "summary"; the console reads
        # them at the top level, so publish both shapes.
        summary = report.get("summary") if isinstance(report, dict) else None
        if not isinstance(summary, dict):
            summary = {}
        settings = getattr(core.state, "settings", None)
        data_dir = getattr(settings, "data_dir", None)
        ingest = getattr(core.state, "cmh_ingest", None)
        access = getattr(ingest, "access", None)
        access_db = getattr(access, "path", None)
        cost = (
            await run_in_threadpool(build_cost_report, data_dir, access_db=access_db)
            if data_dir is not None
            else {"schema_version": 1, "available": False, "reason": "settings_missing"}
        )
        return response(
            {
                "schema_version": 1,
                **summary,
                **(report if isinstance(report, dict) else {}),
                "cost": cost,
                "billing": "provider_statement_is_authoritative",
            }
        )

    return [Route("/hub/v1/console/usage", usage, methods=["GET"])]


def console_routes(console):
    def endpoint(action):
        async def authorized(request: Request):
            require_admin(request)
            try:
                return response(await action(request, request.cookies.get("cmh_session", "")))
            except AccessError:
                raise
            except Exception:
                # Upstream and storage exceptions may contain configuration or content.
                raise AccessError("console_unavailable", 503) from None

        return authorized

    async def bootstrap(request, cookie):
        try:
            query = ConsolePageRequest.model_validate(dict(request.query_params))
        except ValidationError:
            raise AccessError("invalid_request", 422) from None
        return await console.bootstrap(query, session_credential=cookie)

    async def summary(request, cookie):
        body = await read_body(request, ListRequest)
        return await console.summary(body, session_credential=cookie)

    async def dashboard(request, cookie):
        body = await read_body(request, ScopeRequest)
        return await console.dashboard(body, session_credential=cookie)

    async def latest_handoff(request, cookie):
        body = await read_body(request, ScopeRequest)
        return await console.latest_handoff(body, session_credential=cookie)

    async def list_conflicts(request, cookie):
        body = await read_body(request, ScopeRequest)
        return await console.list_decision_conflicts(body, session_credential=cookie)

    async def resolve_conflict(request, cookie):
        body = await read_body(request, ResolveDecisionConflictRequest, max_bytes=16384)
        return await console.resolve_decision_conflict(body, session_credential=cookie)

    def reading(operation, model):
        async def read(request, cookie):
            body = await read_body(request, model)
            return await console.read(operation, body, session_credential=cookie)

        return endpoint(read)

    return [
        Route("/hub/v1/console/bootstrap", endpoint(bootstrap), methods=["GET"]),
        Route("/hub/v1/console/summary", endpoint(summary), methods=["POST"]),
        Route("/hub/v1/console/dashboard", endpoint(dashboard), methods=["POST"]),
        Route("/hub/v1/console/latest-handoff", endpoint(latest_handoff), methods=["POST"]),
        Route("/hub/v1/console/decision-conflicts", endpoint(list_conflicts), methods=["POST"]),
        Route(
            "/hub/v1/console/decision-conflicts/resolve",
            endpoint(resolve_conflict),
            methods=["POST"],
        ),
        *[
            Route(
                "/hub/v1/console/read/" + operation,
                reading(operation, model),
                methods=["POST"],
            )
            for operation, (_, model) in READ_OPERATIONS.items()
            if not operation.startswith("session-")
        ],
    ]


def correct_routes(console):
    """Administrator correction; scope is proven before anything is written."""

    async def correct(request: Request):
        require_admin(request)
        body = await read_body(request, CorrectRequest, max_bytes=32768)
        return response(await correct_memory(console, body))

    return [Route("/hub/v1/console/correct", correct, methods=["POST"])]
