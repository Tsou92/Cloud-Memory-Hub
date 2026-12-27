"""Exercise a real Compose upgrade and rollback with disposable local images."""

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from operator import itemgetter
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "/opt/cmh/venv/bin/python"
MARKER = "/data/cmh-update-smoke.txt"
FIXTURE_UPDATER = """\
from pathlib import Path

from cloud_memory_hub import update_state, update_worker
from cloud_memory_hub.update_docker import Deployment

def fixture_image(self, tag):
    identifier = self.inspect('image', 'cloud-memory-hub:' + tag)['Id']
    return {'image': identifier, 'image_ids': [identifier]}

Deployment.prepare_image = fixture_image
update_worker.fetch_latest = lambda: update_state.read_request(Path('/updates'))['target']
update_worker.run_worker()
"""


def smoke(image: str) -> None:
    nonce = uuid.uuid4()
    project = f"cmh-update-smoke-{nonce.hex[:12]}"
    major = 10_000_000 + nonce.int % 90_000_000
    versions = [f"v{major}.0.{patch}" for patch in range(3)]
    refs = [f"cloud-memory-hub:{version}" for version in versions]
    installed = []
    fixture_container = None
    environment = os.environ.copy()

    def docker(*args, check=True):
        return subprocess.run(
            ("docker", *args),
            env=environment,
            check=check,
            text=True,
            capture_output=True,
            timeout=90,
        ).stdout.strip()

    platform = docker("image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", image)
    if (
        platform not in {"linux/amd64", "linux/arm64"}
        or environment.get("DOCKER_DEFAULT_PLATFORM", platform) != platform
    ):
        raise RuntimeError("Expected a matching, locally available Linux release image")
    environment["DOCKER_DEFAULT_PLATFORM"] = platform
    print(f"Checking managed update on {platform}", flush=True)
    with tempfile.TemporaryDirectory(prefix=project) as path:
        directory = Path(path).resolve()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        env = directory / ".env"
        original_env = f"CMH_IMAGE={refs[0]}\nCMH_PORT={port}\nCMH_PUBLIC_ORIGIN={origin}\n"
        env.write_text(original_env)
        shutil.copyfile(ROOT / "compose.yaml", directory / "compose.yaml")
        (directory / "compose.override.yaml").write_text(
            "services:\n"
            f"  setup:\n    platform: {platform}\n"
            f"  hub:\n    platform: {platform}\n"
            f"  updater:\n    platform: {platform}\n"
            f'    entrypoint: ["{PYTHON}", "/deployment/smoke_updater.py"]\n'
        )
        (directory / "smoke_updater.py").write_text(FIXTURE_UPDATER)
        # Compose must use the disposable .env even when CI supplied its own image tag.
        for name in (
            "CMH_IMAGE",
            "CMH_PORT",
            "CMH_PUBLIC_ORIGIN",
            "CMH_BACKUP_PATH",
            "CMH_DATA_VOLUME",
            "CMH_CONFIG_VOLUME",
            "CMH_GOVERNANCE_VOLUME",
            "CMH_BACKUPS_VOLUME",
            "COMPOSE_PROFILES",
        ):
            environment.pop(name, None)

        def compose(*args, check=True):
            return docker(
                "compose",
                "--project-directory",
                str(directory),
                "--env-file",
                str(env),
                "-f",
                str(directory / "compose.yaml"),
                "-f",
                str(directory / "compose.override.yaml"),
                "-p",
                project,
                "--profile",
                "updates",
                *args,
                check=check,
            )

        def container():
            identifier = compose("ps", "--quiet", "hub")
            return json.loads(docker("container", "inspect", identifier))[0]

        def execute(service, command):
            return compose("exec", "-T", service, PYTHON, "-c", command)

        def wait_for_status(phase, target=None):
            deadline = time.monotonic() + 240
            while time.monotonic() < deadline:
                value = execute(
                    "updater",
                    "import json; from pathlib import Path; "
                    "p = Path('/updates/status.json'); "
                    "s = json.loads(p.read_text()) if p.exists() else {}; "
                    "print(json.dumps([s, Path('/updates/requests/request.json').exists()]))",
                )
                status, pending = json.loads(value)
                job = status.get("job") or {}
                if phase is None and status.get("protocol"):
                    return job
                if job.get("target") == target and not pending:
                    if phase is not None and job.get("phase") == phase:
                        return job
                    if job.get("phase") in {"updated", "rolled_back", "failed"}:
                        raise RuntimeError(f"Expected {phase}, updater returned {job}")
                time.sleep(2)
            raise RuntimeError(f"Expected {phase}, updater last returned {job}")

        def readiness():
            opener = build_opener(ProxyHandler({}))
            for _ in range(60):
                try:
                    with opener.open(origin + "/healthz", timeout=2) as response:
                        if (
                            json.load(response) == {"status": "ok"}
                            and container()["State"]["Health"]["Status"] == "healthy"
                        ):
                            return
                except OSError:
                    pass
                time.sleep(1)
            raise RuntimeError("The disposable Hub failed its HTTP health probe")

        def identity():
            return execute(
                "hub",
                f"""
import hashlib
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

credential = Path('/config/admin-token').read_bytes()
request = Request('http://127.0.0.1:8800/hub/v1/projects', headers={{
    'Host': '127.0.0.1:{port}',
    'Authorization': 'Bearer ' + credential.decode('ascii').strip(),
}})
with build_opener(ProxyHandler({{}})).open(request, timeout=3) as response:
    assert response.status == 200
print(hashlib.sha256(credential).hexdigest())
""",
            )

        def queue(version):
            execute(
                "hub",
                "from pathlib import Path; from cloud_memory_hub.update_state import enqueue; "
                f"enqueue(Path('/updates'), {version!r})",
            )

        def continuity(phase):
            script = (ROOT / "scripts/probe_update_continuity.py").read_text()
            return compose("exec", "-T", "hub", PYTHON, "-c", script, phase)

        try:
            if any(docker("image", "ls", "--quiet", ref) for ref in refs):
                raise RuntimeError("Disposable image name already in use")
            docker("image", "tag", image, refs[0])
            installed.append(refs[0])
            fixture_container = docker("create", image)
            corrupt = (
                f"from pathlib import Path; Path({MARKER!r}).write_text('candidate only'); "
                "raise SystemExit(23)"
            )
            docker(
                "commit",
                "--change",
                "ENTRYPOINT " + json.dumps([PYTHON, "-c", corrupt]),
                fixture_container,
                refs[1],
            )
            installed.append(refs[1])
            docker(
                "commit",
                "--change",
                f"LABEL io.cloud-memory-hub.smoke={project}",
                fixture_container,
                refs[2],
            )
            installed.append(refs[2])
            accepted = docker("image", "inspect", "--format", "{{.Id}}", refs[2])

            compose("run", "--rm", "--no-deps", "--pull", "never", "-T", "setup")
            compose("up", "-d", "--no-build", "--pull", "never", "hub", "updater")
            readiness()
            wait_for_status(None)
            before = container()
            credentials = identity()
            execute("hub", f"from pathlib import Path; Path({MARKER!r}).write_text('original')")
            baseline = continuity("seed")

            queue(versions[1])
            result = wait_for_status("rolled_back", versions[1])
            if result.get("error") != "hub_health_failed":
                raise RuntimeError(f"The candidate failed in the wrong stage: {result}")
            readiness()
            restored = container()
            assert restored["Image"] == before["Image"], "Rollback changed the image"
            destination = itemgetter("Destination")
            assert sorted(restored["Mounts"], key=destination) == sorted(
                before["Mounts"], key=destination
            ), "Rollback changed the mount configuration"
            assert env.read_text() == original_env and identity() == credentials
            assert continuity("verify") == baseline, "Rollback changed durable state"
            assert (
                execute("hub", f"from pathlib import Path; print(Path({MARKER!r}).read_text())")
                == "original"
            )
            failed_copy = f"{project}_hub_data_{result['id'][:12]}"
            failed_value = docker(
                "run",
                "--rm",
                "--pull=never",
                "--read-only",
                "--network=none",
                "--mount",
                f"type=volume,src={failed_copy},dst=/data,readonly,volume-nocopy",
                "--entrypoint",
                PYTHON,
                refs[0],
                "-c",
                f"from pathlib import Path; print(Path({MARKER!r}).read_text())",
            )
            assert failed_value == "candidate only"
            print(
                "Rollback restored the original image, volumes, identity, grants, rules and queue",
                flush=True,
            )

            queue(versions[2])
            wait_for_status("updated", versions[2])
            readiness()
            upgraded = container()
            assert accepted == upgraded["Image"] and identity() == credentials
            assert continuity("verify") == baseline, "Upgrade changed durable state"
            assert (
                execute("hub", f"from pathlib import Path; print(Path({MARKER!r}).read_text())")
                == "original"
            )
            old = {item["Destination"]: item["Name"] for item in before["Mounts"]}
            new = {item["Destination"]: item["Name"] for item in upgraded["Mounts"]}
            assert new["/updates"] == old["/updates"]
            assert all(
                new[path] != old[path] for path in ("/data", "/config", "/governance", "/backups")
            )
            print(
                "Managed update started the new image with copied volumes and kept the identity",
                flush=True,
            )
        finally:
            if installed:
                compose("down", "--volumes", "--remove-orphans", check=False)
                volumes = docker(
                    "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}"
                ).splitlines()
                for name in volumes:
                    if name.startswith(project + "_"):
                        docker("volume", "rm", name, check=False)
            if fixture_container:
                docker("container", "rm", fixture_container, check=False)
            for ref in reversed(installed):
                docker("image", "rm", ref, check=False)


if __name__ == "__main__":
    smoke(os.environ.get("CMH_IMAGE", "cloud-memory-hub:development"))
