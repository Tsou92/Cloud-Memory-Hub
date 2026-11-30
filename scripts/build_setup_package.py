"""Build an Apple Silicon setup zip with a pinned, relocatable Python runtime."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_VERSION = "3.12.13"
CONNECTOR = "apps/hub/src/cloud_memory_hub/onboarding/connect.py"
INCLUDED = (
    "LICENSE",
    "NOTICE",
    "scripts/setup_wizard.py",
    "scripts/install_hub.py",
    "scripts/install_local_docker.py",
    "scripts/install_nas.sh",
    "scripts/install_release_fetch.py",
    "scripts/install_first_device.py",
    "scripts/admin_entry.py",
    CONNECTOR,
)
LAUNCHER = """#!/bin/sh
set -eu
case "$0" in
    */*) cmh_dir=${0%/*} ;;
    *) cmh_dir=. ;;
esac
cmh_dir=$(CDPATH='' cd -- "$cmh_dir" && pwd -P)
exec "$cmh_dir/runtime/bin/python3.12" -I -B "$cmh_dir/scripts/setup_wizard.py" "$@"
"""


def build(runtime, output):
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise ValueError("此安装包需要在 Apple Silicon Mac 上构建。")
    runtime = runtime.resolve(strict=True)
    probe = subprocess.check_output(
        [
            str(runtime / "bin/python3.12"),
            "-I",
            "-c",
            "import platform, ssl, venv; print(platform.python_version(), platform.machine())",
        ],
        text=True,
    ).strip()
    if probe != RUNTIME_VERSION + " arm64":
        raise ValueError("运行时必须是固定的 macOS arm64 Python " + RUNTIME_VERSION)
    manifest = tomllib.loads((ROOT / "apps/hub/pyproject.toml").read_text(encoding="utf-8"))
    tag = "v" + manifest["project"]["version"]
    output = output.absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".setup-package-", dir=output.parent) as temporary:
        stage = Path(temporary)
        bundle = stage / "Cloud Memory Hub Setup"
        bundle.mkdir()
        for relative in INCLUDED:
            target = bundle / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        connector = bundle / CONNECTOR
        source = connector.read_text(encoding="utf-8")
        placeholder = "CLIENT_RELEASE_TAG = None  # CMH_RELEASE_TAG_PLACEHOLDER"
        if source.count(placeholder) != 1:
            raise ValueError("连接器缺少发行版本标记。")
        connector.write_text(
            source.replace(placeholder, f"CLIENT_RELEASE_TAG = {tag!r}"), encoding="utf-8"
        )
        shutil.copytree(
            runtime,
            bundle / "runtime",
            symlinks=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        # The runtime's generated pip entry scripts refer to its build path. Its
        # embedded pip module and ensurepip wheels remain usable through Python.
        for path in (bundle / "runtime/bin").glob("pip*"):
            path.unlink()
        launcher = bundle / "Cloud Memory Hub.command"
        launcher.write_text(LAUNCHER, encoding="utf-8")
        launcher.chmod(0o755)
        (bundle / "开始使用.txt").write_text(
            "打开 Cloud Memory Hub.command，选择连接已有 Hub、本机部署或 NAS 部署。\n"
            f"此预览安装包使用 Cloud Memory Hub {tag} 发行制品。\n",
            encoding="utf-8",
        )
        artifact = stage / output.name
        subprocess.run(
            ["/usr/bin/ditto", "-c", "-k", "--norsrc", "--keepParent", str(bundle), str(artifact)],
            check=True,
        )
        os.replace(artifact, output)
    with output.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    output.with_suffix(output.suffix + ".sha256").write_text(
        f"{checksum}  {output.name}\n", encoding="ascii"
    )
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.runtime, args.output)


if __name__ == "__main__":
    main()
