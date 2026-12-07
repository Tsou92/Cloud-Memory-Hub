"""ADR-0065: actual HTTP boundary, SQLite authority and installed-client contract."""

import asyncio
import json
import secrets
from uuid import uuid4

from cloud_memory_hub.boundary import CloudBoundary
from cloud_memory_hub.client_setup import PairingBundle, import_pairing
from cloud_memory_hub.config import HubConfig
from cloud_memory_hub.remote_access import DeviceAccessStore
from cloud_memory_hub.remote_api import create_remote_api
from cloud_memory_hub.remote_ingest import RemoteIngest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from starlette.applications import Starlette


def configured(tmp_path, *, origin=True, public_origin="https://memory.example.test"):
    config = HubConfig(
        tmp_path / "data",
        tmp_path / "config",
        public_origin,
        "synthetic-admin-" + "a" * 40,
        Fernet.generate_key(),
    )
    access = DeviceAccessStore(config.config_dir / "remote-access.sqlite3")
    ingest = RemoteIngest(access, lambda: None)
    api = create_remote_api(
        access,
        ingest,
        None,
        None,
        public_origin=config.public_origin if origin else None,
    )
    boundary = CloudBoundary(Starlette(), config, "synthetic-internal-" + "b" * 40, remote_api=api)
    return config, boundary


def test_invite_claim_private_import_and_recovery_over_http(tmp_path):
    config, app = configured(tmp_path)

    async def scenario():
        transport = ASGITransport(app)
        async with AsyncClient(transport=transport, base_url=config.public_origin) as client:
            admin = {"Authorization": "Bearer " + config.admin_token}
            project = (
                await client.post(
                    "/hub/v1/projects", headers=admin, json={"display_name": "Synthetic project"}
                )
            ).json()
            created = await client.post(
                "/hub/v1/pairings",
                headers=admin,
                json={"scope_id": project["project_id"], "display_name": "Synthetic Mac"},
            )
            assert created.status_code == 201
            assert created.headers["cache-control"] == "no-store"
            invitation = created.json()
            assert invitation["origin"] == config.public_origin
            path = f"/hub/v1/pairings/{invitation['pairing_id']}"
            assert (await client.get(path)).status_code == 403
            pending = await client.get(path, headers=admin)
            assert pending.json()["state"] == "pending"
            assert "secret" not in pending.text and "hash" not in pending.text
            claimant = secrets.token_urlsafe(32)
            body = {
                "pairing_id": invitation["pairing_id"],
                "invitation_secret": invitation["invitation_secret"],
                "claimant_secret": claimant,
            }
            first = await client.post("/hub/v1/pairings/claim", json=body)
            assert first.status_code == 200
            assert first.headers["cache-control"] == "no-store"
            result = first.json()
            assert claimant not in first.text and invitation["invitation_secret"] not in first.text
            assert "credential" not in result
            token = f"cmhdev_v1_{result['device_id']}_{claimant}"
            bundle = PairingBundle.model_validate({**result, "credential": token})
            assert bundle.scope_id == project["project_id"]
            download = tmp_path / "synthetic-pairing.json"
            download.write_text(json.dumps({**result, "credential": token}))
            installed = await import_pairing(
                download, client_root=tmp_path / "client", transport=transport
            )
            assert installed["status"] == "installed"
            assert (
                await import_pairing(download, client_root=tmp_path / "client", transport=transport)
            )["status"] == "already_installed"
            assert (await client.post("/hub/v1/pairings/claim", json=body)).json() == result
            assert (
                await client.get("/hub/v1/devices", headers={"Authorization": "Bearer " + token})
            ).status_code == 403
            assert (
                await client.get(
                    "/api/v1/model-profiles", headers={"Authorization": "Bearer " + token}
                )
            ).status_code == 401
            assert (await client.get(path, headers=admin)).json()["state"] == "claimed"
            revoke = await client.post(path + "/revoke", headers=admin, json={})
            assert revoke.json()["state"] == "cancelled"
            assert (await client.post("/hub/v1/pairings/claim", json=body)).json() == {
                "detail": "pairing_invalid_or_expired"
            }
            # Cancelling recovery does not silently revoke an installed device.
            assert (
                await client.get("/hub/v1/session", headers={"Authorization": "Bearer " + token})
            ).status_code == 200

    asyncio.run(scenario())


def test_automatic_pairing_reuses_one_device_and_enforces_repository_permissions(tmp_path):
    config, app = configured(tmp_path)
    project_key = "a" * 64
    late_key = "b" * 64

    async def scenario():
        async with AsyncClient(
            transport=ASGITransport(app), base_url=config.public_origin
        ) as client:
            admin = {"Authorization": "Bearer " + config.admin_token}

            async def register(name, key):
                project = await client.post(
                    "/hub/v1/projects", headers=admin, json={"display_name": name}
                )
                scope = project.json()["project_id"]
                mapped = await client.post(
                    "/hub/v1/automatic/projects",
                    headers=admin,
                    json={"scope_id": scope, "repository_key": key},
                )
                assert mapped.status_code == 201
                return scope

            async def routes(headers, adapter="codex"):
                return await client.post(
                    "/hub/v1/automatic/routes", json={"adapter": adapter}, headers=headers
                )

            scope = await register("Synthetic project", project_key)
            issued = await client.post(
                "/hub/v1/automatic/pairings",
                headers=admin,
                json={"display_name": "Synthetic computer"},
            )
            assert issued.status_code == 201
            assert (await routes(admin)).status_code == 401
            late_scope = await register("Newly registered project", late_key)
            claimant = secrets.token_urlsafe(32)
            claim = {k: issued.json()[k] for k in ("pairing_id", "invitation_secret")}
            claim["claimant_secret"] = claimant
            paired = await client.post("/hub/v1/pairings/claim", json=claim)
            assert paired.status_code == 200
            bundle = paired.json()
            assert bundle["automation_mode"] == "device"
            assert bundle["scope_id"] not in (scope, late_scope, "global")
            assert (await client.post("/hub/v1/pairings/claim", json=claim)).json() == bundle
            token = "cmhdev_v1_" + bundle["device_id"] + "_" + claimant
            device_headers = {"Authorization": "Bearer " + token}
            for path, data in (
                ("/hub/v1/automatic/pairings", {"display_name": "Unauthorized"}),
                (
                    "/hub/v1/automatic/projects",
                    {"scope_id": scope, "repository_key": "c" * 64},
                ),
            ):
                assert (
                    await client.post(path, headers=device_headers, json=data)
                ).status_code == 403

            codex = (await routes(device_headers)).json()
            claude = (await routes(device_headers, "claude-code")).json()
            assert (await routes(device_headers)).json() == codex
            assert codex["device_id"] == claude["device_id"] == bundle["device_id"]
            assert (
                codex["personal"]["scope_id"]
                == claude["personal"]["scope_id"]
                == bundle["scope_id"]
            )
            assert codex["personal"]["source_id"] != claude["personal"]["source_id"]
            binding, denied = codex["repositories"]
            assert (
                binding["repository_key"] == project_key and binding["binding"]["scope_id"] == scope
            )
            assert denied == {"repository_key": late_key, "binding": None}
            assert not codex["global_memory_read"]

            source_id = binding["binding"]["source_id"]
            revoked = await client.post(
                f"/hub/v1/sources/{source_id}/revoke",
                headers=admin,
                json={"expected_revision": 1},
            )
            assert revoked.status_code == 200
            assert (await routes(device_headers)).json()["repositories"][0]["binding"] is None
            assert (await routes(device_headers, "claude-code")).json() == claude
            inventory = (await client.get("/hub/v1/devices", headers=admin)).json()
            assert len(inventory["devices"]) == 1

    asyncio.run(scenario())


def test_project_device_requires_admin_activation_and_keeps_existing_access(tmp_path):
    config, app = configured(tmp_path)

    async def scenario():
        async with AsyncClient(
            transport=ASGITransport(app), base_url=config.public_origin
        ) as client:
            admin = {"Authorization": "Bearer " + config.admin_token}
            scope = (
                await client.post(
                    "/hub/v1/projects", headers=admin, json={"display_name": "Legacy project"}
                )
            ).json()["project_id"]
            invite = (
                await client.post(
                    "/hub/v1/pairings",
                    headers=admin,
                    json={"display_name": "Legacy computer", "scope_id": scope},
                )
            ).json()
            claim = {key: invite[key] for key in ("pairing_id", "invitation_secret")}
            claim["claimant_secret"] = secrets.token_urlsafe(32)
            claimed = (await client.post("/hub/v1/pairings/claim", json=claim)).json()
            assert "automation_mode" not in claimed
            device_id = claimed["device_id"]
            token = f"cmhdev_v1_{device_id}_{claim['claimant_secret']}"
            headers = {"Authorization": "Bearer " + token}
            path = "/hub/v1/automatic/routes"
            assert (await client.post(path, headers=headers, json={"adapter": "codex"})).json() == {
                "detail": "automatic_memory_not_enabled"
            }
            activate = f"/hub/v1/devices/{device_id}/automatic"
            assert (
                await client.post(activate, headers=headers, json={"expected_revision": 2})
            ).status_code == 403
            assert (
                await client.post(activate, headers=admin, json={"expected_revision": 1})
            ).status_code == 409
            enabled = await client.post(activate, headers=admin, json={"expected_revision": 2})
            assert enabled.status_code == 200
            assert enabled.json()["device"]["device_id"] == device_id
            assert {grant["scope_id"] for grant in enabled.json()["device"]["grants"]} == {
                scope,
                enabled.json()["scope_id"],
            }
            route = await client.post(path, headers=headers, json={"adapter": "codex"})
            assert route.json()["personal"]["scope_id"] == enabled.json()["scope_id"]
            assert (await client.post("/hub/v1/pairings/claim", json=claim)).json() == claimed
            assert (
                await client.get(f"/hub/v1/sources/{claimed['source_id']}/access", headers=headers)
            ).json()["scope_id"] == scope

    asyncio.run(scenario())


def test_pairing_respects_admin_csrf_host_origin_and_strict_safe_errors(tmp_path):
    config, app = configured(tmp_path)

    async def scenario():
        async with AsyncClient(
            transport=ASGITransport(app), base_url=config.public_origin
        ) as client:
            payload = {"scope_id": str(uuid4()), "display_name": "Synthetic"}
            assert (await client.post("/hub/v1/pairings", json=payload)).status_code == 403
            origin = {"Origin": config.public_origin}
            await client.post("/hub/login", headers=origin, json={"credential": config.admin_token})
            assert (await client.post("/hub/v1/pairings", json=payload)).json() == {
                "detail": "origin_required"
            }
            for headers in (
                {"Origin": "https://untrusted.test"},
                {**origin, "Host": "untrusted.test"},
            ):
                assert (
                    await client.post("/hub/v1/pairings", headers=headers, json=payload)
                ).status_code == 403
            for extra in ({"scope_id": "global"}, {"permissions": ["admin"]}, {"display_name": ""}):
                rejected = await client.post(
                    "/hub/v1/pairings", headers=origin, json={**payload, **extra}
                )
                assert rejected.status_code == 422 and rejected.json() == {
                    "detail": "invalid_request"
                }
            assert (await client.post("/hub/v1/pairings", headers=origin, json=payload)).json() == {
                "detail": "unknown_scope"
            }
            body = {
                "pairing_id": str(uuid4()),
                "invitation_secret": secrets.token_urlsafe(32),
                "claimant_secret": secrets.token_urlsafe(32),
            }
            invalid = await client.post(
                "/hub/v1/pairings/claim", headers=origin, json={**body, "scope_id": str(uuid4())}
            )
            assert invalid.status_code == 422 and invalid.json() == {"detail": "invalid_request"}
            assert body["claimant_secret"] not in invalid.text
            missing = await client.post("/hub/v1/pairings/claim", headers=origin, json=body)
            assert missing.status_code == 401 and missing.json() == {
                "detail": "pairing_invalid_or_expired"
            }
            assert (
                await client.post(
                    "/hub/v1/pairings/claim",
                    headers={**origin, "Content-Type": "application/json"},
                    content=b"x" * 65537,
                )
            ).status_code == 413
            assert (
                await client.post("/hub/v1/pairings/claim", headers=origin, content="plain")
            ).status_code == 422

    asyncio.run(scenario())


def test_pairing_requires_explicit_public_origin_but_old_api_still_works(tmp_path):
    config, app = configured(tmp_path, origin=False)

    async def scenario():
        async with AsyncClient(
            transport=ASGITransport(app), base_url=config.public_origin
        ) as client:
            admin = {"Authorization": "Bearer " + config.admin_token}
            assert (
                await client.post(
                    "/hub/v1/projects", headers=admin, json={"display_name": "Synthetic"}
                )
            ).status_code == 201
            result = await client.post("/hub/v1/pairings", headers=admin, json={})
            assert result.status_code == 503 and result.json() == {"detail": "pairing_unavailable"}
            assert (await client.post("/hub/v1/pairings/claim", json={})).status_code == 503

    asyncio.run(scenario())
