"""Failure injection for the browser request and independent update transaction."""

import asyncio
import errno
import http.client
import json
import multiprocessing
import os
import shutil
import sqlite3
import time
from contextlib import closing
from copy import deepcopy
from email.message import Message
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from cloud_memory_hub import update_api, update_docker, update_release, update_state, update_worker
from cloud_memory_hub.update_docker import VOLUMES, Deployment, UpdateError
from httpx import ASGITransport, AsyncClient
from test_pairing_api import configured

TARGET = "v0.2.0"
PREVIOUS = "v0.1.17"


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_update_uses_running_image_architecture_and_rejects_swapped_candidate(
    tmp_path, monkeypatch, arch
):
    deployment = Deployment("cmh-test", tmp_path, tmp_path)
    fetcher = Mock()
    fetcher.release_files.return_value = ()
    receipt = {
        "artifact": {"filename": f"linux-{arch}.tar.gz"},
        "image_id": "target",
        "config_digest": "config",
    }
    fetcher.fetch_release.return_value = {
        "image_arm64" if arch == "arm64" else "image": receipt,
        "commit": "revision",
    }
    archive = Mock()
    archive._platform_manifest_id.return_value = "manifest"
    tools = {"install_release_fetch": fetcher, "install_local_docker": archive}
    monkeypatch.setattr(update_docker, "_tool", tools.__getitem__)
    monkeypatch.setattr(deployment, "container", lambda: {"Image": "installed"})
    monkeypatch.setattr(deployment, "docker", Mock())
    current = {"Os": "linux", "Architecture": arch}
    candidate = {
        **current,
        "Id": "manifest",
        "Config": {
            "Labels": {
                update_docker.PROTOCOL_LABEL: update_state.PROTOCOL,
                "org.opencontainers.image.revision": "revision",
            }
        },
    }
    monkeypatch.setattr(
        deployment, "inspect", lambda kind, name: current if name == "installed" else candidate
    )
    assert deployment.prepare_image(TARGET)["image"] == "manifest"
    assert fetcher.fetch_release.call_args.kwargs["architecture"] == arch
    assert archive._platform_manifest_id.call_args.kwargs["architecture"] == arch
    candidate["Architecture"] = "amd64" if arch == "arm64" else "arm64"
    with pytest.raises(UpdateError, match="candidate_image_invalid"):
        deployment.prepare_image(TARGET)
    current["Architecture"] = "mips"
    fetcher.reset_mock()
    with pytest.raises(UpdateError, match="deployment_unsupported"):
        deployment.prepare_image(TARGET)
    fetcher.fetch_release.assert_not_called()


def test_official_ghcr_source_can_rollback_to_the_original_reference():
    ref = f"ghcr.io/tsou92/cloud-memory-hub:{PREVIOUS}"
    assert update_docker._environment(f"CMH_IMAGE={ref}") == ({"CMH_IMAGE": ref}, PREVIOUS)
    for invalid in (ref.replace("tsou92", "other"), ref.replace(PREVIOUS, "latest"), ref + "-rc"):
        with pytest.raises(UpdateError):
            update_docker._environment(f"CMH_IMAGE={invalid}")


class Interrupted(BaseException):
    pass


class SimulatedDeployment:
    def __init__(self, root):
        self.root = root
        self.image = "old"
        self.running = True
        self.original = {"tag": PREVIOUS, "image": self.image, "volumes": {"hub_data": "original"}}
        self.volumes = {"original": ["existing project", "existing device"]}
        self.fail_at = ""
        self.restore_unavailable = False
        self.steps = []

    def source(self):
        assert self.running and self.image == "old"
        return deepcopy(self.original)

    def prepare_image(self, target):
        assert self.running and not update_state.in_maintenance(self.root)
        assert target == TARGET
        self.steps.append("download")
        if self.fail_at == "download":
            raise UpdateError("release_verification_failed")
        return {"image": "new"}

    def check_space(self, original):
        assert self.running and original == self.original
        if self.fail_at == "space":
            raise UpdateError("insufficient_copy_space")

    def probe_image(self, image):
        assert image == {"image": "new"} and self.running
        assert not update_state.in_maintenance(self.root)
        if self.fail_at == "probe":
            raise UpdateError("candidate_probe_failed")

    def candidate(self, original, target, image, job_id):
        return {**image, "volumes": {"hub_data": "copy"}}

    def stop(self):
        self.steps.append("stop")
        assert update_state.in_maintenance(self.root)
        self.running = False

    def copy(self, original, candidate):
        assert not self.running
        assert original == self.original
        self.volumes["copy"] = self.volumes["original"].copy()
        if self.fail_at == "copy":
            raise UpdateError("docker_action_failed")

    def start(self, candidate, original):
        self.image = candidate["image"]
        self.volumes["copy"].append("new schema")
        self.running = True
        if self.fail_at == "interrupt":
            raise Interrupted()

    def wait(self, candidate):
        assert self.running and self.image == candidate["image"]
        assert update_state.in_maintenance(self.root)
        if self.fail_at == "health":
            raise UpdateError("hub_health_failed")

    def restore(self, original):
        self.steps.append("restore")
        assert original == self.original
        assert self.volumes["original"] == ["existing project", "existing device"]
        if self.restore_unavailable:
            raise UpdateError("docker_action_failed")
        self.image = original["image"]
        self.running = True

    def write_env(self, target, original):
        assert target == original == self.original


@pytest.fixture
def transaction(tmp_path, monkeypatch):
    root = tmp_path / "updates"
    (root / "requests").mkdir(parents=True)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(update_worker, "fetch_latest", lambda: TARGET)
    deployment = SimulatedDeployment(root)
    worker = update_worker.Worker(deployment, root, work)
    job = update_state.enqueue(root, TARGET)
    return worker, deployment, job


@pytest.mark.parametrize("failure", ["download", "probe", "space"])
def test_prepare_failure_does_not_pause_or_stop_current_hub(transaction, failure):
    worker, deployment, job = transaction
    deployment.fail_at = failure
    worker.tick()
    ready, result = update_state.public_status(worker.root)
    assert ready and result["id"] == job["id"] and result["phase"] == "failed"
    assert deployment.steps == ["download"] and deployment.running and deployment.image == "old"
    assert not worker.gate.exists() and not worker.journal.exists()


@pytest.mark.parametrize("failure", ["copy", "health"])
def test_provisional_failure_restores_original_volumes_and_healthy_service(transaction, failure):
    worker, deployment, _ = transaction
    deployment.fail_at = failure
    worker.tick()
    assert update_state.public_status(worker.root)[1]["phase"] == "rolled_back"
    assert deployment.steps == ["download", "stop", "restore"]
    assert deployment.running and deployment.image == "old"
    assert not worker.gate.exists() and not worker.journal.exists()
    assert update_state.read_request(worker.root) is None


def test_interrupted_cutover_resumes_rollback_when_docker_recovers(transaction):
    worker, deployment, job = transaction
    deployment.fail_at = "interrupt"
    with pytest.raises(Interrupted):
        worker.tick()
    assert worker.gate.exists() and worker.journal.exists() and deployment.image == "new"
    restarted = update_worker.Worker(deployment, worker.root, worker.journal.parent)
    deployment.restore_unavailable = True
    with pytest.raises(UpdateError, match="docker_action_failed"):
        restarted.tick()
    assert restarted.gate.exists() and restarted.journal.exists()
    deployment.restore_unavailable = False
    restarted.tick()
    assert update_state.public_status(worker.root)[1]["id"] == job["id"]
    assert deployment.image == "old" and deployment.running and not worker.gate.exists()


def test_full_disk_cannot_block_restore_before_recording_rollback(transaction, monkeypatch):
    worker, deployment, job = transaction
    real_write = update_state.write_json

    def fail_after_stop(*args, **kwargs):
        if not deployment.running:
            raise OSError(errno.ENOSPC, "synthetic full disk")
        return real_write(*args, **kwargs)

    deployment.fail_at = "copy"
    monkeypatch.setattr(update_state, "write_json", fail_after_stop)
    worker.tick()
    result = update_state.public_status(worker.root)[1]
    assert result["id"] == job["id"] and result["phase"] == "rolled_back"
    assert deployment.running and deployment.image == "old" and not worker.gate.exists()


def test_committed_version_is_never_rolled_back_after_supervisor_restart(transaction):
    worker, deployment, job = transaction
    worker.recover = Mock(side_effect=Interrupted)
    with pytest.raises(Interrupted):
        worker.tick()
    assert json.loads(worker.journal.read_bytes())["committed"] is True
    assert worker.gate.exists() and deployment.image == "new"
    restarted = update_worker.Worker(deployment, worker.root, worker.journal.parent)
    restarted.tick()
    result = update_state.public_status(worker.root)[1]
    assert result["phase"] == "updated" and result["id"] == job["id"]
    assert "restore" not in deployment.steps and not worker.gate.exists()


def test_target_changes_never_trigger_a_downgrade_or_switch(transaction, monkeypatch):
    worker, deployment, _ = transaction
    monkeypatch.setattr(update_worker, "fetch_latest", lambda: "v0.2.1")
    worker.tick()
    assert update_state.public_status(worker.root)[1]["error"] == "update_target_changed"
    assert deployment.steps == [] and deployment.running


def test_candidate_names_keep_original_storage_separate(tmp_path):
    deployment = Deployment("cmh-test", tmp_path, tmp_path)
    original = {
        "env": "# comment\nCMH_IMAGE=cloud-memory-hub:v0.1.17\nCMH_PORT=8800\n",
        "access": {"port": "8800", "origin": "http://localhost:8800"},
    }
    candidate = deployment.candidate(original, TARGET, {"image": "test-id"}, "a" * 32)
    assert "CMH_IMAGE=cloud-memory-hub:v0.2.0\n" in candidate["env"]
    assert "# comment\n" in candidate["env"] and "CMH_PORT=8800\n" in candidate["env"]
    assert candidate["access"] == original["access"]
    assert set(candidate["volumes"]) == set(VOLUMES)
    assert all(
        name.startswith("cmh-test_") and name.endswith("a" * 12)
        for name in candidate["volumes"].values()
    )


def test_hub_configuration_rejects_an_unapplied_compose_port_change(tmp_path, monkeypatch):
    deployment = Deployment("cmh-test", tmp_path, tmp_path)
    access = {"port": "8800", "origin": "http://localhost:8800"}
    sources = {name: "cmh-test_" + name for name in VOLUMES}
    image = "cloud-memory-hub:" + PREVIOUS
    config = {
        "name": "cmh-test",
        "services": {
            "hub": {
                "image": image,
                "environment": {
                    "CMH_PUBLIC_ORIGIN": access["origin"],
                    "CMH_UPDATE_DIR": "/updates",
                },
                "ports": [
                    {"host_ip": "127.0.0.1", "published": "8801", "target": 8800, "protocol": "tcp"}
                ],
            },
        },
        "networks": {},
        "volumes": {},
    }
    monkeypatch.setattr(deployment, "compose", lambda *_: json.dumps(config))
    with pytest.raises(UpdateError, match="deployment_changed"):
        deployment.configuration(image, access, sources)


def test_cutover_rejects_a_healthy_container_on_the_wrong_host_port(tmp_path, monkeypatch):
    deployment = Deployment("cmh-test", tmp_path, tmp_path)
    target = {
        "image_ids": ["expected"],
        "access": {"port": "8800", "origin": "http://localhost:8800"},
    }
    container = {
        "Image": "expected",
        "HostConfig": {"PortBindings": {"8800/tcp": [{"HostIp": "127.0.0.1", "HostPort": "8801"}]}},
        "Config": {"Env": ["CMH_PUBLIC_ORIGIN=http://localhost:8800"]},
        "State": {"Running": True, "Health": {"Status": "healthy"}},
    }
    monkeypatch.setattr(deployment, "container", lambda: container)
    monkeypatch.setattr(deployment, "_same_mounts", lambda *_: True)
    with pytest.raises(UpdateError, match="unexpected_candidate"):
        deployment.wait(target)


def test_release_api_fallback_only_accepts_the_official_stable_redirect(monkeypatch):
    headers = Message()
    headers["Location"] = update_release.RELEASES + "/tag/" + TARGET
    opener = Mock()
    monkeypatch.setattr(update_release.urllib.request, "build_opener", lambda *_: opener)
    opener.open.side_effect = [
        HTTPError(update_release.API, 403, "quota", None, None),
        HTTPError(update_release.RELEASES, 302, "redirect", headers, BytesIO()),
    ]
    assert update_release.fetch_latest() == TARGET
    headers.replace_header("Location", "https://example.invalid/releases/tag/" + TARGET)
    opener.open.side_effect = [
        HTTPError(update_release.API, 429, "quota", None, None),
        HTTPError(update_release.RELEASES, 302, "redirect", headers, BytesIO()),
    ]
    with pytest.raises(ValueError, match="invalid_release_metadata"):
        update_release.fetch_latest()


def test_release_cache_survives_network_failure(monkeypatch):
    fetch = Mock(side_effect=[TARGET, http.client.IncompleteRead(b"partial")])
    monkeypatch.setattr(update_release, "fetch_latest", fetch)
    cache = update_release.ReleaseCache()
    assert cache.check()[::2] == (TARGET, True)
    assert cache.check()[::2] == (TARGET, True)
    cache.next_check = 0
    assert cache.check()[::2] == (TARGET, False)


def test_manual_release_check_refreshes_cache_with_rate_limit(monkeypatch):
    fetch = Mock(side_effect=[TARGET, "v0.2.1"])
    monkeypatch.setattr(update_release, "fetch_latest", fetch)
    now = Mock(return_value=1000)
    monkeypatch.setattr(update_release.time, "monotonic", now)
    cache = update_release.ReleaseCache()
    assert cache.check()[0] == TARGET
    assert cache.check(refresh=True)[0] == TARGET
    now.return_value += 60
    assert cache.check()[0] == TARGET
    assert cache.check(refresh=True)[0] == "v0.2.1"
    assert fetch.call_count == 2


def test_admin_update_api_and_maintenance_fence(tmp_path, monkeypatch):
    config, boundary = configured(tmp_path)
    root = tmp_path / "updates"
    (root / "requests").mkdir(parents=True)
    update_state.write_json(
        root / "status.json",
        {"protocol": update_state.PROTOCOL, "updated": int(time.time()), "job": None},
    )
    monkeypatch.setattr(update_release, "fetch_latest", lambda: TARGET)
    monkeypatch.setattr(update_api, "version", lambda package: PREVIOUS.removeprefix("v"))
    boundary.update_root = root
    boundary.remote_api.routes.extend(update_api.update_routes(root))
    admin = {"Authorization": "Bearer " + config.admin_token}
    request = "/hub/v1/updates/request"

    async def scenario():
        async with AsyncClient(
            transport=ASGITransport(app=boundary), base_url=config.public_origin
        ) as http:
            assert (await http.get(update_state.STATUS_PATH)).status_code == 403
            assert (await http.post(request, json={"target": TARGET})).status_code == 403
            assert (
                await http.post(
                    request,
                    headers={**admin, "Origin": "https://foreign.invalid"},
                    json={"target": TARGET},
                )
            ).status_code == 403
            assert (
                await http.post(
                    request,
                    headers=admin,
                    json={"target": TARGET, "url": "https://foreign.invalid"},
                )
            ).status_code == 422
            assert (
                await http.post(request, headers=admin, json={"target": "v0.2.1"})
            ).status_code == 409
            response = await http.post(request, headers=admin, json={"target": TARGET})
            assert response.status_code == 202 and response.json()["phase"] == "queued"
            assert (
                await http.post(request, headers=admin, json={"target": TARGET})
            ).status_code == 409
            update_state.write_bytes(root / "maintenance", b"maintenance\n")
            assert (await http.get(update_state.STATUS_PATH, headers=admin)).json()["job"][
                "phase"
            ] == "queued"
            assert (await http.get("/healthz")).status_code == 200
            assert (
                await http.post(
                    "/hub/v1/projects", headers=admin, json={"display_name": "Synthetic"}
                )
            ).status_code == 503

    asyncio.run(scenario())


class _VolumeDeployment(SimulatedDeployment):
    """Only Docker is simulated. The transaction and both SQLite files survive process exit."""

    def __init__(self, root):
        super().__init__(root)
        self.active = root.parent / "selected"
        self.original_db = root.parent / "original.sqlite3"
        self.candidate_db = root.parent / "candidate.sqlite3"

    def copy(self, original, candidate):
        super().copy(original, candidate)
        shutil.copyfile(self.original_db, self.candidate_db)

    def start(self, candidate, original):
        super().start(candidate, original)
        with closing(sqlite3.connect(self.candidate_db)) as db, db:
            db.execute("ALTER TABLE continuity ADD COLUMN candidate_only TEXT")
            db.execute("UPDATE continuity SET candidate_only='changed'")
        update_state.write_bytes(self.active, b"candidate")

    def restore(self, original):
        super().restore(original)
        update_state.write_bytes(self.active, b"original")


def _interrupt_updater(root, work, committed):
    deployment = _VolumeDeployment(root)
    update_worker.fetch_latest = lambda: TARGET
    worker = update_worker.Worker(deployment, root, work)

    def exit_on_wait(candidate):
        assert update_state.in_maintenance(root)
        assert candidate["image"] == "new"
        os._exit(72)

    def exit_before_finish(transaction):
        assert transaction["committed"]
        os._exit(73)

    if committed:
        worker.recover = exit_before_finish
    else:
        deployment.wait = exit_on_wait
    worker.tick()


@pytest.mark.parametrize("committed", [False, True])
def test_real_updater_exit_preserves_only_the_committed_volume_selection(transaction, committed):
    worker, _, request = transaction
    root, work = worker.root, worker.journal.parent
    deployment = _VolumeDeployment(root)
    with closing(sqlite3.connect(deployment.original_db)) as db, db:
        db.execute("CREATE TABLE continuity (message TEXT)")
        db.execute("INSERT INTO continuity VALUES ('before update')")
    original = deployment.original_db.read_bytes()
    child = multiprocessing.get_context("spawn").Process(
        target=_interrupt_updater, args=(root, work, committed)
    )
    child.start()
    try:
        child.join(timeout=30)
        assert child.exitcode == (73 if committed else 72)
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()
    assert deployment.active.read_bytes() == b"candidate"
    assert worker.gate.exists() and worker.journal.exists()
    assert update_state.read_json(worker.journal)["committed"] is committed
    assert deployment.original_db.read_bytes() == original

    restarted = update_worker.Worker(deployment, root, work)
    restarted.tick()
    restarted.tick()
    job = update_state.public_status(root)[1]
    assert job["id"] == request["id"]
    assert job["phase"] == ("updated" if committed else "rolled_back")
    assert deployment.steps == ([] if committed else ["restore"])
    assert not worker.gate.exists() and not worker.journal.exists()
    assert update_state.read_request(root) is None
    assert deployment.active.read_bytes() == (b"candidate" if committed else b"original")
    selected = deployment.candidate_db if committed else deployment.original_db
    with closing(sqlite3.connect(selected)) as db, db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT * FROM continuity").fetchone() == (
            ("before update", "changed") if committed else ("before update",)
        )
        db.execute("INSERT INTO continuity(message) VALUES ('next turn')")
        assert db.execute("SELECT COUNT(*) FROM continuity").fetchone() == (2,)
