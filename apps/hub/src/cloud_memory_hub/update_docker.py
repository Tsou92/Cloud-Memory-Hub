"""Docker operations for the updater's one Compose project."""

import importlib.util
import json
import re
import shutil
import stat
import subprocess
import tempfile
import time
from copy import deepcopy
from pathlib import Path

from cloud_memory_hub import update_state as state

PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
VOLUME_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
CONTAINER = re.compile(r"[a-f0-9]{12,64}")
PROJECT_LABEL = "com.docker.compose.project"
VOLUME_LABEL = "com.docker.compose.volume"
PROTOCOL_LABEL = "io.cloud-memory-hub.update-protocol"
REPOSITORY_IMAGE = "cloud-memory-hub:"
REGISTRY_IMAGE = "ghcr.io/tsou92/cloud-memory-hub:"
DISK_HEADROOM = 256 * 1024**2
VOLUMES = {
    "hub_data": ("/data", "CMH_DATA_VOLUME"),
    "hub_config": ("/config", "CMH_CONFIG_VOLUME"),
    "hub_governance": ("/governance", "CMH_GOVERNANCE_VOLUME"),
    "hub_backups": ("/backups", "CMH_BACKUPS_VOLUME"),
}
ENV_NAMES = {"CMH_IMAGE", "CMH_PORT", "CMH_PUBLIC_ORIGIN"} | {
    variable for _, variable in VOLUMES.values()
}
PROBE = """
import json
import os
import subprocess
import sys
import time
import urllib.request

command = [sys.executable, '-m', 'cloud_memory_hub']
subprocess.run([*command, 'init'], check=True, timeout=45, stdout=subprocess.DEVNULL)
child = subprocess.Popen([*command, 'serve'], stdout=subprocess.DEVNULL)
port = int(os.environ.get('CMH_PORT', '8800'))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline and child.poll() is None:
        try:
            with opener.open(f'http://127.0.0.1:{port}/healthz', timeout=2) as response:
                if response.status == 200 and json.loads(response.read(256)) == {'status': 'ok'}:
                    sys.exit(0)
        except OSError:
            pass
        time.sleep(1)
    sys.exit(1)
finally:
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)
"""
CHECK_RUNNING = """
import json
import urllib.request

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open('http://127.0.0.1:8800/healthz', timeout=3) as reply:
    if reply.status != 200 or json.loads(reply.read(256)) != {'status': 'ok'}:
        raise SystemExit(1)
"""


class UpdateError(RuntimeError):
    """A fixed failure code, suitable for the update status page."""


def require(condition, code="deployment_unsupported"):
    if not condition:
        raise UpdateError(code)


def _tool(name):
    path = Path("/opt/cmh/update-tools") / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _environment(raw):
    result = {}
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition("=")
        require(separator and key in ENV_NAMES and key not in result)
        require(re.fullmatch(r"[A-Za-z0-9_./:\[\]-]+", value))
        result[key] = value
    repository, separator, tag = result.get("CMH_IMAGE", "").rpartition(":")
    require(repository + separator in (REPOSITORY_IMAGE, REGISTRY_IMAGE))
    require(state.TAG.fullmatch(tag))
    return result, tag


class Deployment:
    def __init__(self, project, directory, work):
        require(PROJECT.fullmatch(project) and directory.is_dir())
        self.project = project
        self.directory = directory
        self.work = work
        self.env_path = directory / ".env"

    def docker(self, *args, timeout=30, definition=None):
        environment = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": "/tmp",
            "DOCKER_HOST": "unix:///var/run/docker.sock",
        }
        try:
            result = subprocess.run(
                ["docker", *args],
                env=environment,
                stdin=subprocess.DEVNULL if definition is None else None,
                input=definition,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=timeout,
                encoding="utf-8",
            )
        except (OSError, UnicodeError, subprocess.SubprocessError):
            raise UpdateError("docker_action_failed") from None
        require(result.returncode == 0, "docker_action_failed")
        return result.stdout.strip()

    def compose(self, *args, timeout=45, configuration=None):
        options = ["-f", str(self.directory / "compose.yaml")]
        override = self.directory / "compose.override.yaml"
        if override.exists():
            options += ["-f", str(override)]
        if configuration is not None:
            options = ["-f", "-"]
        return self.docker(
            "compose",
            "--project-name",
            self.project,
            "--project-directory",
            str(self.directory),
            "--env-file",
            str(self.env_path) if configuration is None else "/dev/null",
            *options,
            *args,
            timeout=timeout,
            definition=None if configuration is None else json.dumps(configuration),
        )

    def inspect(self, kind, name):
        result = json.loads(self.docker(kind, "inspect", name))
        require(isinstance(result, list) and len(result) == 1 and isinstance(result[0], dict))
        return result[0]

    def container(self):
        identifier = self.docker(
            "ps",
            "--all",
            "--quiet",
            "--filter",
            f"label={PROJECT_LABEL}={self.project}",
            "--filter",
            "label=com.docker.compose.service=hub",
            "--filter",
            "label=com.docker.compose.oneoff=False",
        )
        require(CONTAINER.fullmatch(identifier))
        info = self.inspect("container", identifier)
        labels = info["Config"]["Labels"]
        require(
            labels.get(PROJECT_LABEL) == self.project
            and labels.get("com.docker.compose.service") == "hub"
        )
        return info

    @staticmethod
    def _same_access(info, access):
        return (
            info["HostConfig"]["PortBindings"]
            == {"8800/tcp": [{"HostIp": "127.0.0.1", "HostPort": access["port"]}]}
            and f"CMH_PUBLIC_ORIGIN={access['origin']}" in info["Config"]["Env"]
        )

    def configuration(self, image, access, sources):
        raw = self.compose("config", "--format", "json", "hub")
        require(len(raw.encode()) <= 32768)
        configuration = json.loads(raw)
        require(
            set(configuration) == {"name", "services", "networks", "volumes"}
            and configuration["name"] == self.project
            and set(configuration["services"]) == {"hub"}
        )
        hub = configuration["services"]["hub"]
        ports = hub["ports"]
        require(
            hub["image"] == image
            and hub["environment"]
            == {"CMH_PUBLIC_ORIGIN": access["origin"], "CMH_UPDATE_DIR": "/updates"}
            and len(ports) == 1
            and ports[0]["host_ip"] == "127.0.0.1"
            and str(ports[0]["published"]) == access["port"]
            and ports[0]["target"] == 8800
            and ports[0]["protocol"] == "tcp",
            "deployment_changed",
        )
        mounts = {item["target"]: item for item in hub["volumes"]}
        expected = {path: name for name, (path, _) in VOLUMES.items()}
        expected["/updates"] = "hub_updates"
        names = {**sources, "hub_updates": f"{self.project}_hub_updates"}
        require(set(mounts) == set(expected) and set(configuration["volumes"]) == set(names))
        for path, name in expected.items():
            volume = configuration["volumes"][name]
            mount = mounts[path]
            require(
                mount["source"] == name
                and mount["type"] == "volume"
                and not mount.get("read_only")
                and volume["name"] == names[name]
                and not volume.get("external")
                and not volume.get("driver_opts"),
                "deployment_changed",
            )
        # The immutable definition is used with --no-build for cutover and recovery.
        hub.pop("build", None)
        return configuration

    def source(self):
        raw = state.read_bytes(self.env_path, 65536).decode("ascii")
        environment, tag = _environment(raw)
        info = self.container()
        current = self.inspect("image", info["Image"])
        require(current["Config"]["Labels"].get(PROTOCOL_LABEL) == state.PROTOCOL)
        require(current["Id"] == self.inspect("image", environment["CMH_IMAGE"])["Id"])
        require(
            IMAGE_ID.fullmatch(current["Id"])
            and IMAGE_ID.fullmatch(info["Image"])
            and self.healthy(info)
        )
        require("CMH_UPDATE_DIR=/updates" in info["Config"]["Env"])
        access = {
            "port": environment.get("CMH_PORT", "8800"),
            "origin": environment.get("CMH_PUBLIC_ORIGIN", "http://localhost:8800"),
        }
        require(self._same_access(info, access), "deployment_changed")
        owner = info["Config"]["Labels"].get(state.INSTALL_ID)
        mounts = {item["Destination"]: item for item in info["Mounts"]}
        require(set(mounts) == {path for path, _ in VOLUMES.values()} | {"/updates"})
        sources = {}
        for name, (path, variable) in VOLUMES.items():
            mount = mounts[path]
            source = mount.get("Name", "")
            require(mount["Type"] == "volume" and mount["RW"] and VOLUME_NAME.fullmatch(source))
            require(source == environment.get(variable, self.project + "_" + name))
            volume = self.inspect("volume", source)
            labels = volume.get("Labels") or {}
            require(
                volume.get("Driver") == "local"
                and not volume.get("Options")
                and labels.get(PROJECT_LABEL) == self.project
                and labels.get(VOLUME_LABEL) == name
                and labels.get(state.INSTALL_ID) == owner
            )
            sources[name] = source
        updates = mounts["/updates"]
        require(
            updates.get("Type") == "volume" and updates.get("Name") == f"{self.project}_hub_updates"
        )
        configuration = self.configuration(environment["CMH_IMAGE"], access, sources)
        permissions = self.env_path.stat()
        require(stat.S_ISREG(permissions.st_mode))
        # Check the bind-mounted installation directory is writable before cutover.
        with tempfile.TemporaryFile(dir=self.directory):
            pass
        return {
            "tag": tag,
            "container": info["Id"],
            "image": current["Id"],
            "image_ids": sorted({current["Id"], info["Image"]}),
            "owner": owner,
            "env": raw,
            "mode": stat.S_IMODE(permissions.st_mode),
            "identity": [permissions.st_uid, permissions.st_gid],
            "volumes": sources,
            "access": access,
            "configuration": configuration,
        }

    @staticmethod
    def healthy(info):
        return (
            info["State"].get("Running") is True
            and (info["State"].get("Health") or {}).get("Status") == "healthy"
        )

    def prepare_image(self, tag):
        # Use the selected Hub image, even if the daemon supports emulation or
        # the updater itself is running on a different platform.
        running = self.inspect("image", self.container()["Image"])
        architecture = running.get("Architecture")
        require(running.get("Os") == "linux" and architecture in ("amd64", "arm64"))
        fetcher = _tool("install_release_fetch")
        archive_checks = _tool("install_local_docker")
        files = fetcher.release_files(tag, architecture=architecture)
        download_limit = sum(fetcher.release_bounds(name)[0] for name in files)
        require(
            shutil.disk_usage(self.work).free > download_limit + DISK_HEADROOM,
            "insufficient_copy_space",
        )
        with tempfile.TemporaryDirectory(prefix="release-", dir=self.work) as temporary:
            directory = Path(temporary)
            try:
                metadata = fetcher.fetch_release(tag, directory, architecture=architecture)
                receipt = metadata["image_arm64" if architecture == "arm64" else "image"]
                image_file = directory / receipt["artifact"]["filename"]
                valid_ids = {receipt["image_id"], receipt["config_digest"]}
                manifest = archive_checks._platform_manifest_id(
                    image_file, tag, receipt["config_digest"], architecture=architecture
                )
                if manifest:
                    valid_ids.add(manifest)
            except (OSError, RuntimeError, TypeError, ValueError, KeyError):
                raise UpdateError("release_verification_failed") from None
            self.docker("image", "load", "--input", str(image_file), timeout=600)
        image = self.inspect("image", REPOSITORY_IMAGE + tag)
        labels = image["Config"]["Labels"]
        require(
            image["Id"] in valid_ids
            and image["Os"] == "linux"
            and image["Architecture"] == architecture
            and labels.get("org.opencontainers.image.revision") == metadata["commit"],
            "candidate_image_invalid",
        )
        require(labels.get(PROTOCOL_LABEL) == state.PROTOCOL, "candidate_protocol_unsupported")
        return {"image": image["Id"], "image_ids": sorted(valid_ids)}

    def _isolated_helper(self, image, mounts, command, timeout):
        options = []
        for path, name, readonly in mounts:
            require(VOLUME_NAME.fullmatch(name))
            mount = f"type=volume,src={name},dst={path},volume-nocopy"
            options.extend(("--mount", mount + (",readonly" if readonly else "")))
        return self.docker(
            "run",
            "--rm",
            "--pull=never",
            "--network=none",
            "--read-only",
            "--user=0:0",
            "--entrypoint=/bin/sh",
            "--security-opt=no-new-privileges",
            *options,
            image,
            "-ec",
            command,
            timeout=timeout,
        )

    def probe_image(self, image):
        mounts = []
        for path, _ in VOLUMES.values():
            mounts.extend(("--tmpfs", f"{path}:uid=1000,gid=1000,mode=0700"))
        try:
            self.docker(
                "run",
                "--rm",
                "--pull=never",
                "--network=none",
                "--read-only",
                "--tmpfs",
                "/tmp",
                "--memory=2g",
                "--cpus=1",
                "--entrypoint=/opt/cmh/venv/bin/python",
                *mounts,
                image["image"],
                "-c",
                PROBE,
                timeout=145,
            )
        except UpdateError:
            raise UpdateError("candidate_probe_failed") from None

    def check_space(self, original):
        mounts = [
            (f"/old{index}", source, True)
            for index, source in enumerate(original["volumes"].values())
        ]
        result = self._isolated_helper(
            original["image"],
            mounts,
            "du -sk /old[0-3]; du -sk --apparent-size /old[0-3]; df -Pk /old0 | tail -n 1",
            180,
        ).splitlines()
        require(len(result) == 9, "copy_space_unknown")
        sizes = [int(line.split()[0]) for line in result[:8]]
        required = sum(
            max(allocated, logical) for allocated, logical in zip(sizes[:4], sizes[4:], strict=True)
        )
        available = int(result[8].split()[3])
        require(available > required + DISK_HEADROOM // 1024, "insufficient_copy_space")

    def candidate(self, original, target, image, job_id):
        env, _ = _environment(original["env"])
        names = {name: f"{self.project}_{name}_{job_id[:12]}" for name in VOLUMES}
        env["CMH_IMAGE"] = REPOSITORY_IMAGE + target
        env.update({variable: names[name] for name, (_, variable) in VOLUMES.items()})
        rewrite = dict(env)
        lines = []
        for line in original["env"].splitlines():
            key = line.split("=", 1)[0]
            if key in rewrite:
                line = f"{key}={rewrite.pop(key)}"
            lines.append(line)
        lines.extend(f"{key}={value}" for key, value in rewrite.items())
        return {
            **image,
            "volumes": names,
            "env": "\n".join(lines) + "\n",
            "access": original["access"],
        }

    def _same_mounts(self, info, target):
        mounts = {item["Destination"]: item.get("Name") for item in info["Mounts"]}
        return mounts.get("/updates") == f"{self.project}_hub_updates" and all(
            mounts.get(path) == target["volumes"][name] for name, (path, _) in VOLUMES.items()
        )

    def stop(self):
        info = self.container()
        self.docker("stop", "--time", "45", info["Id"], timeout=75)

    def copy(self, original, candidate):
        info = self.container()
        require(
            info["Id"] == original["container"]
            and not info["State"]["Running"]
            and info["State"]["ExitCode"] == 0,
            "unclean_stop",
        )
        for name, source in original["volumes"].items():
            require(not self.docker("ps", "-q", "--filter", f"volume={source}"), "data_volume_busy")
            target = candidate["volumes"][name]
            listed = self.docker("volume", "ls", "--format", "{{.Name}}").splitlines()
            require(target not in listed, "candidate_volume_conflict")
            labels = [
                "--label",
                f"{PROJECT_LABEL}={self.project}",
                "--label",
                f"{VOLUME_LABEL}={name}",
            ]
            if original["owner"]:
                labels.extend(("--label", f"{state.INSTALL_ID}={original['owner']}"))
            self.docker("volume", "create", *labels, target)
            self._isolated_helper(
                original["image"],
                [("/old", source, True), ("/new", target, False)],
                "cp -a /old/. /new/ && sync -f /new",
                1800,
            )

    def write_env(self, target, original):
        raw = target["env"].encode("ascii")
        if raw != state.read_bytes(self.env_path, 65536):
            state.write_bytes(
                self.env_path, raw, mode=original["mode"], identity=tuple(original["identity"])
            )

    def start(self, target, original, *, write_environment=True):
        configuration = deepcopy(original["configuration"])
        configuration["services"]["hub"]["image"] = target["image"]
        for name, volume in target["volumes"].items():
            configuration["volumes"][name]["name"] = volume
        if write_environment:
            self.write_env(target, original)
        self.compose(
            "up",
            "-d",
            "--no-deps",
            "--no-build",
            "--pull",
            "never",
            "--force-recreate",
            "hub",
            timeout=90,
            configuration=configuration,
        )

    def wait(self, target, *, timeout=150):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            info = self.container()
            require(
                info["Image"] in target["image_ids"]
                and self._same_mounts(info, target)
                and self._same_access(info, target["access"]),
                "unexpected_candidate",
            )
            runtime = info["State"]
            if (
                not runtime.get("Running")
                or runtime.get("Restarting")
                or (runtime.get("Health") or {}).get("Status") == "unhealthy"
            ):
                raise UpdateError("hub_health_failed")
            if self.healthy(info):
                try:
                    self.docker(
                        "exec",
                        info["Id"],
                        "/opt/cmh/venv/bin/python",
                        "-c",
                        CHECK_RUNNING,
                        timeout=10,
                    )
                    return
                except UpdateError:
                    # A readiness probe can overlap a supervised service restart.
                    pass
            time.sleep(2)
        raise UpdateError("hub_health_failed")

    def restore(self, original):
        try:
            info = self.container()
        except UpdateError:
            info = None
        if (
            info
            and info["Image"] in original["image_ids"]
            and self._same_mounts(info, original)
            and self._same_access(info, original["access"])
        ):
            if not info["State"]["Running"]:
                self.docker("start", info["Id"], timeout=60)
            elif (info["State"].get("Health") or {}).get("Status") == "unhealthy":
                self.docker("restart", "--time", "45", info["Id"], timeout=75)
        else:
            if info:
                self.stop()
            self.start(original, original, write_environment=False)
        self.wait(original)
