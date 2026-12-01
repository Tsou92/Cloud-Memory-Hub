"""Administrator read and enqueue endpoints. Docker runs outside this process."""

import asyncio
from importlib.metadata import PackageNotFoundError, version

from pydantic import BaseModel, ConfigDict
from starlette.routing import Route

from cloud_memory_hub import update_state as state
from cloud_memory_hub.remote_access import AccessError
from cloud_memory_hub.remote_api import read_body, require_admin, response
from cloud_memory_hub.update_release import ReleaseCache


class UpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    target: str


def update_routes(root):
    cache = ReleaseCache()
    try:
        current = "v" + version("cloud-memory-hub")
    except PackageNotFoundError:
        current = "development"

    def status_data(*, refresh=False):
        tag, checked_at, checked = cache.check(refresh=refresh)
        try:
            managed, job = state.public_status(root)
        except (OSError, ValueError):
            managed, job = False, None
        try:
            newer = tag is not None and state.version_tuple(tag) > state.version_tuple(current)
        except ValueError:
            newer = False
        return {
            "current": current,
            "latest": tag,
            "checked_at": checked_at,
            "check_state": "checked" if checked else "unavailable",
            "update_available": newer,
            "managed": managed,
            "job": job,
        }

    async def status_route(request):
        require_admin(request)
        query = request.query_params.multi_items()
        if query and query != [("refresh", "1")]:
            raise AccessError("invalid_request", 422)
        return response(await asyncio.to_thread(status_data, refresh=bool(query)))

    def start_update(target):
        current_status = status_data()
        job = current_status["job"]
        if job and job["phase"] in state.ACTIVE:
            raise AccessError("update_pending", 409)
        if not current_status["managed"]:
            raise AccessError("updater_unavailable", 503)
        if (
            current_status["check_state"] != "checked"
            or not current_status["update_available"]
            or target != current_status["latest"]
        ):
            raise AccessError("update_target_changed", 409)
        try:
            return state.enqueue(root, target)
        except (FileExistsError, BlockingIOError):
            raise AccessError("update_pending", 409) from None
        except (OSError, ValueError):
            raise AccessError("updater_unavailable", 503) from None

    async def request_route(request):
        require_admin(request)
        if request.query_params:
            raise AccessError("invalid_request", 422)
        body = await read_body(request, UpdateRequest, max_bytes=1024)
        return response(await asyncio.to_thread(start_update, body.target), 202)

    return [
        Route(state.STATUS_PATH, status_route, methods=["GET"]),
        Route("/hub/v1/updates/request", request_route, methods=["POST"]),
    ]
