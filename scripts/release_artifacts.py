"""R3-04/05: bind existing tags, tested artifacts and a verified draft release.

Builds remain in the existing Dockerfile and Mac builder. Only the explicit
``publish`` command writes GitHub, and it never creates tags or replaces assets.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

from scripts import build_setup_package
from scripts.check_repository import REPOSITORY
from scripts.client_distribution.install import digest
from scripts.client_distribution.install import verify as verify_client

MAX_ASSET_BYTES = 2 * 1024**3
# Creating a draft is not immediately visible to the releases list API.
RELEASE_LIST_ATTEMPTS = 10
RELEASE_LIST_DELAY_SECONDS = 3.0
TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:rc[1-9][0-9]*)?\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
IMAGE_INDEX = "application/vnd.oci.image.index.v1+json"
IMAGE_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
IMAGE_CONFIG = "application/vnd.oci.image.config.v1+json"
MAX_IMAGE_METADATA_BYTES = 2 * 1024**2
IMAGE_PLATFORMS = {
    "linux/amd64": ("linux", "amd64"),
    "linux/arm64": ("linux", "arm64"),
}


class ReleaseError(ValueError):
    """Fixed codes; raw subprocess/provider output never enters reports."""


def require(condition, code):
    if not condition:
        raise ReleaseError(code)


def command(arguments, *, cwd=None):
    result = subprocess.run(arguments, cwd=cwd, capture_output=True, text=True, check=False)
    require(result.returncode == 0, "release_command_failed")
    return result.stdout.strip()


def validate_source(root, tag, commit, ref=None, ref_type=None):
    require(isinstance(tag, str) and TAG.fullmatch(tag), "release_tag_invalid")
    require(isinstance(commit, str) and COMMIT.fullmatch(commit), "release_commit_invalid")
    require(ref is None or ref == "refs/tags/" + tag, "release_dispatch_ref_mismatch")
    require(ref_type is None or ref_type == "tag", "release_dispatch_ref_mismatch")

    def git(*args):
        return command(["git", *args], cwd=root)

    require(git("rev-parse", "HEAD") == commit, "release_checkout_mismatch")
    require(
        git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}") == commit,
        "release_tag_commit_mismatch",
    )
    require(not git("status", "--porcelain", "--untracked-files=all"), "release_source_dirty")
    version = tomllib.loads((root / "apps/hub/pyproject.toml").read_text())["project"]["version"]
    require(version == tag[1:], "release_version_mismatch")
    # RELEASE_NOTES.md is the whole CHANGELOG, so an unrenamed "## 未发布"
    # heading publishes released changes as unreleased.
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    require(
        re.search(rf"^## {re.escape(version)}(?:$|\s|（)", changelog, re.MULTILINE) is not None,
        "release_changelog_missing",
    )
    return {"tag": tag, "version": version, "commit": commit}


def names(identity):
    tag = identity["tag"]
    return {
        "source": f"cloud-memory-hub-{tag}-source.tar.gz",
        "image": f"cloud-memory-hub-{tag}-linux-amd64.tar.gz",
        "client": f"cloud-memory-hub-client-{tag}-macos-arm64.tar.gz",
        "setup": f"cloud-memory-hub-setup-{tag}-macos-arm64.zip",
        "provenance": f"cloud-memory-hub-{tag}-provenance.tar.gz",
    }


def windows_client_name(identity):
    return f"cloud-memory-hub-client-{identity['tag']}-windows-amd64.tar.gz"


def linux_client_name(identity, architecture):
    return f"cloud-memory-hub-client-{identity['tag']}-linux-{architecture}.tar.gz"


def image_arm64_name(identity):
    return f"cloud-memory-hub-{identity['tag']}-linux-arm64.tar.gz"


_CLIENT_SPECS = {
    "client": ("darwin", "arm64", "macos/arm64"),
    "windows_client": ("win32", "amd64", "windows/amd64"),
    "linux_amd64_client": ("linux", "amd64", "linux/amd64"),
    "linux_arm64_client": ("linux", "arm64", "linux/arm64"),
}


def _client_filename(identity, kind):
    if kind == "windows_client":
        return windows_client_name(identity)
    if kind == "linux_amd64_client":
        return linux_client_name(identity, "amd64")
    if kind == "linux_arm64_client":
        return linux_client_name(identity, "arm64")
    return names(identity)["client"]


def ghcr_image_ref(tag, repository=None):
    owner = (
        (repository or os.environ.get("GITHUB_REPOSITORY") or "tsou92/cloud-memory-hub")
        .split("/", 1)[0]
        .lower()
    )
    return f"ghcr.io/{owner}/cloud-memory-hub:{tag}"


def file_record(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "release_asset_not_regular")
    require(0 < info.st_size < MAX_ASSET_BYTES, "release_asset_size_invalid")
    return {"filename": path.name, "bytes": info.st_size, "sha256": digest(path)}


def write_json(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")


def read_json(path):
    require(
        path.stat().st_size <= 2 * 1024**2 and not path.is_symlink(), "release_metadata_invalid"
    )
    return json.loads(path.read_text())


def image_archive_bytes(archive, member):
    require(
        isinstance(member, str)
        and member
        and not PurePosixPath(member).is_absolute()
        and ".." not in PurePosixPath(member).parts
        and "\\" not in member,
        "release_image_archive_invalid",
    )
    matches = [item for item in archive.getmembers() if item.name == member]
    require(len(matches) == 1, "release_image_archive_invalid")
    info = matches[0]
    require(
        info.isfile() and 0 < info.size <= MAX_IMAGE_METADATA_BYTES,
        "release_image_archive_invalid",
    )
    with archive.extractfile(info) as stream:
        return stream.read()


def image_json(encoded):
    try:
        return json.loads(encoded)
    except (ValueError, UnicodeError):
        raise ReleaseError("release_image_archive_invalid") from None


def archive_json(archive, member):
    return image_json(image_archive_bytes(archive, member))


def image_descriptor(value, allowed_types):
    require(
        isinstance(value, dict)
        and isinstance(value.get("mediaType"), str)
        and value.get("mediaType") in allowed_types
        and isinstance(value.get("digest"), str)
        and re.fullmatch(r"sha256:[0-9a-f]{64}", value["digest"])
        and type(value.get("size")) is int
        and 0 < value["size"] <= MAX_IMAGE_METADATA_BYTES,
        "release_image_descriptor_invalid",
    )
    return {key: value[key] for key in ("mediaType", "digest", "size")}


def image_blob(archive, descriptor):
    encoded = image_archive_bytes(archive, "blobs/sha256/" + descriptor["digest"][7:])
    require(
        len(encoded) == descriptor["size"]
        and "sha256:" + hashlib.sha256(encoded).hexdigest() == descriptor["digest"],
        "release_image_descriptor_mismatch",
    )
    return encoded


def image_document(archive, descriptor):
    value = image_json(image_blob(archive, descriptor))
    require(
        isinstance(value, dict)
        and type(value.get("schemaVersion")) is int
        and value["schemaVersion"] == 2
        and value.get("mediaType") == descriptor["mediaType"],
        "release_image_descriptor_invalid",
    )
    return value


def bind_image_descriptor(archive, image_id, value, config_bytes, *, platform="linux/amd64"):
    require(platform in IMAGE_PLATFORMS, "release_image_platform_mismatch")
    expected_os, expected_arch = IMAGE_PLATFORMS[platform]
    descriptor = image_descriptor(value, {IMAGE_INDEX, IMAGE_MANIFEST})
    require(descriptor["digest"] == image_id, "release_image_descriptor_mismatch")
    document = image_document(archive, descriptor)
    if descriptor["mediaType"] == IMAGE_INDEX:
        manifests = document.get("manifests")
        require(isinstance(manifests, list), "release_image_descriptor_invalid")
        candidates = []
        for entry in manifests:
            child = image_descriptor(entry, {IMAGE_MANIFEST})
            entry_platform = entry.get("platform")
            require(
                isinstance(entry_platform, dict)
                and isinstance(entry_platform.get("os"), str)
                and isinstance(entry_platform.get("architecture"), str),
                "release_image_descriptor_invalid",
            )
            if (
                entry_platform["os"] == expected_os
                and entry_platform["architecture"] == expected_arch
            ):
                candidates.append(child)
        require(len(candidates) == 1, "release_image_platform_ambiguous")
        document = image_document(archive, candidates[0])
    require(isinstance(document.get("layers"), list), "release_image_descriptor_invalid")
    config = image_descriptor(document.get("config"), {IMAGE_CONFIG})
    require(image_blob(archive, config) == config_bytes, "release_image_config_mismatch")
    return descriptor


def image_receipt(directory, identity, inspection, *, platform="linux/amd64"):
    require(platform in IMAGE_PLATFORMS, "release_image_platform_mismatch")
    expected_os, expected_arch = IMAGE_PLATFORMS[platform]
    filename = image_arm64_name(identity) if platform == "linux/arm64" else names(identity)["image"]
    receipt_name = "image_arm64-receipt.json" if platform == "linux/arm64" else "image-receipt.json"
    path = directory / filename
    record = file_record(path)
    require(isinstance(inspection, list) and len(inspection) == 1, "release_image_inspect_invalid")
    image = inspection[0]
    image_ref = "cloud-memory-hub:" + identity["tag"]
    require(
        image.get("Os") == expected_os and image.get("Architecture") == expected_arch,
        "release_image_platform_mismatch",
    )
    image_id = image.get("Id", "")
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", image_id), "release_image_identity_invalid")
    require(
        image.get("Config", {}).get("Labels", {}).get("org.opencontainers.image.revision")
        == identity["commit"],
        "release_image_revision_mismatch",
    )
    # Prove docker-save contains the tested config/image, not merely a named file.
    with tarfile.open(path, "r:gz") as archive:
        manifests = archive_json(archive, "manifest.json")
        require(
            isinstance(manifests, list) and len(manifests) == 1, "release_image_archive_invalid"
        )
        manifest = manifests[0]
        require(isinstance(manifest, dict), "release_image_archive_invalid")
        require(manifest.get("RepoTags") == [image_ref], "release_image_tag_mismatch")
        encoded = image_archive_bytes(archive, manifest.get("Config"))
        config_digest = "sha256:" + hashlib.sha256(encoded).hexdigest()
        descriptor = None
        if image.get("Descriptor") is None:
            require(config_digest == image_id, "release_image_config_mismatch")
        else:
            descriptor = bind_image_descriptor(
                archive, image_id, image["Descriptor"], encoded, platform=platform
            )
        configuration = image_json(encoded)
        require(
            isinstance(configuration, dict)
            and configuration.get("os") == expected_os
            and configuration.get("architecture") == expected_arch
            and configuration.get("config", {})
            .get("Labels", {})
            .get("org.opencontainers.image.revision")
            == identity["commit"],
            "release_image_config_mismatch",
        )
    receipt = {
        **identity,
        "artifact": record,
        "image_ref": image_ref,
        "image_id": image_id,
        "config_digest": config_digest,
        "platform": platform,
    }
    if descriptor is not None:
        receipt["descriptor"] = descriptor
    write_json(directory / receipt_name, receipt)
    return receipt


def unpack_client(archive_path, target, identity, *, windows=False, kind=None):
    resolved_kind = kind or ("windows_client" if windows else "client")
    expected_platform, expected_arch, _ = _CLIENT_SPECS[resolved_kind]
    file_record(archive_path)
    require(not target.exists() and not target.is_symlink(), "release_unpack_target_exists")
    target.mkdir(mode=0o700, parents=True)
    filename = _client_filename(identity, resolved_kind)
    prefix = filename.removesuffix(".tar.gz")
    seen, total = set(), 0
    try:
        with tarfile.open(archive_path, "r:gz") as archive:
            for member in archive:
                relative = PurePosixPath(member.name)
                require(
                    not relative.is_absolute()
                    and ".." not in relative.parts
                    and "\\" not in member.name
                    and ":" not in member.name
                    and relative.parts
                    and relative.parts[0] == prefix
                    and relative.as_posix() == member.name.rstrip("/")
                    and relative.as_posix() not in seen
                    and (member.isdir() or member.isfile()),
                    "release_client_archive_unsafe",
                )
                seen.add(relative.as_posix())
                total += member.size
                require(len(seen) <= 50000 and total <= 8 * 1024**3, "release_client_archive_limit")
                destination = target / relative
                if member.isdir():
                    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    with archive.extractfile(member) as source, destination.open("xb") as output:
                        shutil.copyfileobj(source, output)
        package = target / prefix
        manifest = verify_client(package)
        require(
            manifest.get("hub_commit") == identity["commit"]
            and manifest.get("hub_worktree_dirty") is False
            and manifest.get("release") == identity["version"]
            and manifest.get("architecture") == expected_arch
            and manifest.get("platform") == expected_platform,
            "release_client_identity_mismatch",
        )
        return package
    except BaseException:
        shutil.rmtree(target)
        raise


def client_receipt(directory, target, identity, *, windows=False, kind=None):
    resolved_kind = kind or ("windows_client" if windows else "client")
    _, _, label = _CLIENT_SPECS[resolved_kind]
    path = directory / _client_filename(identity, resolved_kind)
    package = unpack_client(path, target, identity, kind=resolved_kind)
    receipt = {
        **identity,
        "artifact": file_record(path),
        "platform": label,
        "manifest_sha256": digest(package / "manifest.json"),
    }
    write_json(directory / f"{resolved_kind}-receipt.json", receipt)
    return receipt


def setup_receipt(root, directory, identity):
    package = build_setup_package
    path = directory / names(identity)["setup"]
    record = file_record(path)
    files = {relative: (root / relative).read_bytes() for relative in package.INCLUDED}
    files[package.LAUNCHER_NAME] = package.LAUNCHER.encode("utf-8")
    files[package.README_NAME] = package.setup_readme(identity["tag"]).encode("utf-8")
    # ditto records the UTF-8 README name without necessarily setting the ZIP flag.
    with zipfile.ZipFile(path, metadata_encoding="utf-8") as archive:
        members = archive.namelist()
        for relative, content in files.items():
            member = f"{package.BUNDLE_NAME}/{relative}"
            require(members.count(member) == 1, "release_setup_member_invalid")
            info = archive.getinfo(member)
            require(
                info.file_size == len(content)
                and stat.S_ISREG(info.external_attr >> 16)
                and archive.read(info) == content,
                "release_setup_source_mismatch",
            )
            if relative == package.LAUNCHER_NAME:
                require(info.external_attr >> 16 & stat.S_IXUSR, "release_setup_not_executable")
    receipt = {
        **identity,
        "artifact": record,
        "platform": "macos/arm64",
        "python": package.RUNTIME_VERSION,
    }
    write_json(directory / "setup-receipt.json", receipt)
    return receipt


def source_archive(root, output, identity):
    with (
        output.open("xb") as raw,
        gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as compressed,
    ):
        process = subprocess.Popen(
            [
                "git",
                "archive",
                "--format=tar",
                "--prefix=cloud-memory-hub-" + identity["tag"] + "/",
                identity["commit"],
            ],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            shutil.copyfileobj(process.stdout, compressed)
        finally:
            process.stdout.close()
        require(process.wait() == 0, "release_source_archive_failed")


def provenance_archive(output, files):
    with (
        output.open("xb") as raw,
        gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0) as compressed,
    ):
        with tarfile.open(fileobj=compressed, mode="w") as archive:
            for name, path in sorted(files.items()):
                require(path.is_file() and not path.is_symlink(), "release_provenance_invalid")
                info = tarfile.TarInfo(name)
                info.size, info.mode = path.stat().st_size, 0o644
                with path.open("rb") as source:
                    archive.addfile(info, source)


def verify_receipt(directory, kind, identity):
    receipt = read_json(directory / (kind + "-receipt.json"))
    require(
        all(receipt.get(key) == value for key, value in identity.items()),
        "release_receipt_identity_mismatch",
    )
    if kind in _CLIENT_SPECS:
        expected = _client_filename(identity, kind)
    elif kind == "image_arm64":
        expected = image_arm64_name(identity)
    else:
        expected = names(identity)[kind]
    require(
        receipt.get("artifact") == file_record(directory / expected),
        "release_receipt_checksum_mismatch",
    )
    require(
        {path.name for path in directory.iterdir()} == {expected, kind + "-receipt.json"},
        "release_receipt_files_mismatch",
    )
    return receipt


def assemble(root, inputs, output, identity):
    image = verify_receipt(inputs / "release-linux", "image", identity)
    image_arm64_directory = inputs / "release-linux-arm64"
    image_arm64 = (
        verify_receipt(image_arm64_directory, "image_arm64", identity)
        if image_arm64_directory.exists()
        else None
    )
    client = verify_receipt(inputs / "release-mac", "client", identity)
    setup = verify_receipt(inputs / "release-setup", "setup", identity)
    windows_directory = inputs / "release-windows"
    windows = (
        verify_receipt(windows_directory, "windows_client", identity)
        if windows_directory.exists()
        else None
    )
    linux_amd64_directory = inputs / "release-linux-amd64-client"
    linux_amd64 = (
        verify_receipt(linux_amd64_directory, "linux_amd64_client", identity)
        if linux_amd64_directory.exists()
        else None
    )
    linux_arm64_directory = inputs / "release-linux-arm64-client"
    linux_arm64 = (
        verify_receipt(linux_arm64_directory, "linux_arm64_client", identity)
        if linux_arm64_directory.exists()
        else None
    )
    require(not output.exists() and not output.is_symlink(), "release_output_exists")
    output.mkdir(mode=0o700, parents=True)
    filenames = names(identity)
    for kind, directory in (
        ("image", "release-linux"),
        ("client", "release-mac"),
        ("setup", "release-setup"),
    ):
        shutil.copyfile(inputs / directory / filenames[kind], output / filenames[kind])
    source_archive(root, output / filenames["source"], identity)
    image_arm64_file = image_arm64_name(identity)
    if image_arm64 is not None:
        shutil.copyfile(image_arm64_directory / image_arm64_file, output / image_arm64_file)
    windows_file = windows_client_name(identity)
    if windows is not None:
        shutil.copyfile(windows_directory / windows_file, output / windows_file)
    linux_amd64_file = linux_client_name(identity, "amd64")
    if linux_amd64 is not None:
        shutil.copyfile(linux_amd64_directory / linux_amd64_file, output / linux_amd64_file)
    linux_arm64_file = linux_client_name(identity, "arm64")
    if linux_arm64 is not None:
        shutil.copyfile(linux_arm64_directory / linux_arm64_file, output / linux_arm64_file)
    write_json(
        output / "release.json",
        {
            "schema_version": 1,
            **identity,
            "image": image,
            **({"image_arm64": image_arm64} if image_arm64 is not None else {}),
            "client": client,
            "setup": setup,
            **({"windows_client": windows} if windows is not None else {}),
            **({"linux_amd64_client": linux_amd64} if linux_amd64 is not None else {}),
            **({"linux_arm64_client": linux_arm64} if linux_arm64 is not None else {}),
        },
    )
    with tempfile.TemporaryDirectory(prefix="cmh-release-provenance-") as temporary:
        package = unpack_client(output / filenames["client"], Path(temporary) / "client", identity)
        provenance = {
            "LICENSE": root / "LICENSE",
            "NOTICE": root / "NOTICE",
            "release.json": output / "release.json",
        }
        provenance.update(
            {
                "client/" + path.relative_to(package / "provenance").as_posix(): path
                for path in (package / "provenance").rglob("*")
                if path.is_file()
            }
        )
        require(
            "client/upstream-manifest.json" in provenance and "client/uv.lock" in provenance,
            "release_provenance_missing",
        )
        provenance_archive(output / filenames["provenance"], provenance)
    notes = (
        f"# Cloud Memory Hub {identity['tag']}\n\n源码提交：`{identity['commit']}`。\n\n"
        "本次制品：NAS Linux amd64、Mac arm64 / Python 3.12。先核对 SHA256SUMS。\n\n"
        "镜像使用 `gzip -dc <linux-amd64.tar.gz> | docker load` 导入；在 Compose 的 .env 中将 "
        f"CMH_IMAGE 设置为 `{image['image_ref']}`。Mac 包解压后按包内 README 安装。\n\n"
        f"Apple Silicon Mac 首次部署下载 `{filenames['setup']}`。"
        "使用同名 `.sha256` 文件核对后解压，打开 `Cloud Memory Hub.command` "
        "选择本机 Docker 或 NAS。\n\n"
        "安装、升级与备份恢复请阅读源码包中的 README.md、docs/client-installation.md "
        "和 docs/backup-and-recovery.md。许可证与依赖来源见 provenance 包；其中上游 SBOM "
        "只代表复用来源，不能当作完整产品 SBOM。\n\n" + (root / "CHANGELOG.md").read_text()
    )
    if image_arm64 is not None:
        ghcr_ref = ghcr_image_ref(identity["tag"])
        notes += (
            f"\nNAS Linux arm64 镜像见 `{image_arm64_file}`，校验值记录在 release.json；"
            f"多架构（linux/amd64、linux/arm64）镜像也可从 `{ghcr_ref}` 拉取。\n"
        )
    if windows is not None:
        notes += f"\nWindows x64 自动记忆客户端见 `{windows_file}`，校验值记录在 release.json。\n"
    if linux_amd64 is not None:
        notes += f"\nLinux x64 自动记忆客户端见 `{linux_amd64_file}`，校验值记录在 release.json。\n"
    if linux_arm64 is not None:
        notes += (
            f"\nLinux arm64 自动记忆客户端见 `{linux_arm64_file}`，校验值记录在 release.json。\n"
        )
    (output / "RELEASE_NOTES.md").write_text(notes)
    # v0.1.18's updater requires exactly the six original checksum entries.
    # Setup, arm64 image, Windows and Linux client digests are bound by release.json.
    setup_file = filenames["setup"]
    excluded_from_sums = {
        setup_file,
        image_arm64_file,
        windows_file,
        linux_amd64_file,
        linux_arm64_file,
    }
    records = [
        file_record(path)
        for path in sorted(output.iterdir())
        if path.name not in excluded_from_sums
    ]
    (output / (setup_file + ".sha256")).write_text(
        f"{setup['artifact']['sha256']}  {setup_file}\n", encoding="ascii"
    )
    (output / "SHA256SUMS").write_text(
        "".join(f"{r['sha256']}  {r['filename']}\n" for r in records)
    )
    return verify_bundle(output, identity)


def verify_bundle(directory, identity):
    filenames = names(identity)
    setup_file = filenames["setup"]
    setup_checksum = setup_file + ".sha256"
    legacy_checked = {*filenames.values(), "release.json", "RELEASE_NOTES.md"} - {setup_file}
    expected = legacy_checked | {setup_file, setup_checksum}
    actual = {path.name for path in directory.iterdir()}
    image_arm64_file = image_arm64_name(identity)
    image_arm64 = image_arm64_file in actual
    windows_file = windows_client_name(identity)
    windows = windows_file in actual
    linux_amd64_file = linux_client_name(identity, "amd64")
    linux_amd64 = linux_amd64_file in actual
    linux_arm64_file = linux_client_name(identity, "arm64")
    linux_arm64 = linux_arm64_file in actual
    optional_files = (
        ({image_arm64_file} if image_arm64 else set())
        | ({windows_file} if windows else set())
        | ({linux_amd64_file} if linux_amd64 else set())
        | ({linux_arm64_file} if linux_arm64 else set())
    )
    require(
        actual == expected | {"SHA256SUMS"} | optional_files,
        "release_assets_mismatch",
    )
    records = {path.name: file_record(path) for path in directory.iterdir()}
    entries = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9_.-]+)", line)
        require(match is not None and match[2] not in entries, "release_checksums_invalid")
        entries[match[2]] = match[1]
    require(set(entries) == legacy_checked, "release_checksums_invalid")
    require(
        all(entries[name] == records[name]["sha256"] for name in legacy_checked),
        "release_checksum_mismatch",
    )
    setup_line = f"{records[setup_file]['sha256']}  {setup_file}\n".encode("ascii")
    require(
        records[setup_checksum]["bytes"] == len(setup_line)
        and (directory / setup_checksum).read_bytes() == setup_line,
        "release_setup_checksum_mismatch",
    )
    metadata = read_json(directory / "release.json")
    require(
        metadata.get("schema_version") == 1
        and all(metadata.get(k) == v for k, v in identity.items())
        and ("image_arm64" in metadata) == image_arm64
        and ("windows_client" in metadata) == windows
        and ("linux_amd64_client" in metadata) == linux_amd64
        and ("linux_arm64_client" in metadata) == linux_arm64,
        "release_bundle_identity_mismatch",
    )
    receipts = {kind: filenames[kind] for kind in ("image", "client", "setup")}
    if image_arm64:
        receipts["image_arm64"] = image_arm64_file
    if windows:
        receipts["windows_client"] = windows_file
    if linux_amd64:
        receipts["linux_amd64_client"] = linux_amd64_file
    if linux_arm64:
        receipts["linux_arm64_client"] = linux_arm64_file
    for kind, filename in receipts.items():
        receipt = metadata.get(kind)
        require(
            isinstance(receipt, dict)
            and all(receipt.get(k) == v for k, v in identity.items())
            and receipt.get("artifact") == records[filename],
            "release_receipt_checksum_mismatch",
        )
    require(metadata["image"].get("platform") == "linux/amd64", "release_image_platform_mismatch")
    if image_arm64:
        require(
            metadata["image_arm64"].get("platform") == "linux/arm64",
            "release_image_platform_mismatch",
        )
    return records


def gh_api(path):
    result = subprocess.run(
        ["gh", "api", "--include", "--method", "GET", path],
        capture_output=True,
        text=True,
        check=False,
    )
    match = re.match(r"HTTP/[0-9.]+ ([0-9]{3})[^\n]*\n", result.stdout)
    require(match is not None, "release_remote_response_unavailable")
    status = int(match[1])
    require(result.returncode == 0 and status == 200, "release_remote_request_failed")
    parts = re.split(r"\r?\n\r?\n", result.stdout, maxsplit=1)
    require(len(parts) == 2, "release_remote_response_invalid")
    return json.loads(parts[1])


def find_release(repository, tag):
    # The by-tag REST endpoint does not return drafts. A write-capable token's
    # complete list includes them; only a successful exhausted list means absent.
    found = None
    for page in range(1, 101):
        values = gh_api(f"repos/{repository}/releases?per_page=100&page={page}")
        require(isinstance(values, list), "release_remote_list_invalid")
        for value in values:
            require(isinstance(value, dict), "release_remote_list_invalid")
            if value.get("tag_name") == tag:
                require(found is None, "release_remote_tag_ambiguous")
                require(
                    type(value.get("id")) is int and value["id"] > 0, "release_remote_list_invalid"
                )
                found = value
        if len(values) < 100:
            return found
    raise ReleaseError("release_remote_list_incomplete")


def wait_for_release(repository, tag):
    """Return the release once the list endpoint shows it.

    Creating a draft and listing releases is not atomic. The 0.1.9 publish run
    created the draft and the next list still returned an empty page, which
    surfaced as release_draft_not_found. Wait a bounded time instead of failing
    on that read-after-write window.
    """
    for attempt in range(RELEASE_LIST_ATTEMPTS):
        found = find_release(repository, tag)
        if found is not None:
            return found
        if attempt + 1 < RELEASE_LIST_ATTEMPTS:
            time.sleep(RELEASE_LIST_DELAY_SECONDS)
    return None


def remote_tag(repository, identity):
    value = gh_api(f"repos/{repository}/git/ref/tags/{identity['tag']}")["object"]
    for _ in range(10):
        require(COMMIT.fullmatch(value.get("sha", "")), "release_remote_tag_invalid")
        if value.get("type") == "commit":
            require(value["sha"] == identity["commit"], "release_remote_tag_moved")
            return
        require(value.get("type") == "tag", "release_remote_tag_invalid")
        value = gh_api(f"repos/{repository}/git/tags/{value['sha']}")["object"]
    raise ReleaseError("release_remote_tag_invalid")


def remote_assets(repository, release_id, records):
    found = {}
    for page in range(1, 12):
        values = gh_api(f"repos/{repository}/releases/{release_id}/assets?per_page=100&page={page}")
        require(isinstance(values, list), "release_remote_assets_invalid")
        for value in values:
            name = value.get("name")
            require(
                name in records
                and name not in found
                and value.get("state") == "uploaded"
                and value.get("size") == records[name]["bytes"],
                "release_remote_assets_mismatch",
            )
            found[name] = value
        if len(values) < 100:
            require(set(found) == set(records), "release_remote_assets_mismatch")
            return
    raise ReleaseError("release_remote_assets_invalid")


def publish(directory, identity, repository):
    require(
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repository),
        "release_repository_invalid",
    )
    records = verify_bundle(directory, identity)
    remote_tag(repository, identity)
    require(find_release(repository, identity["tag"]) is None, "release_already_exists")
    base = ["gh", "release"]
    command(
        [
            *base,
            "create",
            identity["tag"],
            "--repo",
            repository,
            "--verify-tag",
            "--draft",
            "--target",
            identity["commit"],
            "--title",
            "Cloud Memory Hub " + identity["tag"],
            "--notes-file",
            str(directory / "RELEASE_NOTES.md"),
            "--latest=false",
            *(["--prerelease"] if "rc" in identity["version"] else []),
        ]
    )
    created = wait_for_release(repository, identity["tag"])
    require(created is not None and created.get("draft") is True, "release_draft_not_found")
    endpoint = f"repos/{repository}/releases/{created['id']}"
    release = gh_api(endpoint)
    require(
        release.get("id") == created["id"]
        and release.get("draft") is True
        and release.get("tag_name") == identity["tag"]
        and release.get("prerelease") is ("rc" in identity["version"]),
        "release_draft_identity_mismatch",
    )
    command(
        [
            *base,
            "upload",
            identity["tag"],
            "--repo",
            repository,
            *[str(directory / name) for name in sorted(records)],
        ]
    )
    remote_assets(repository, release["id"], records)
    with tempfile.TemporaryDirectory(prefix="cmh-release-download-") as temporary:
        command(
            [
                *base,
                "download",
                identity["tag"],
                "--repo",
                repository,
                "--pattern",
                "*",
                "--dir",
                temporary,
            ]
        )
        require(verify_bundle(Path(temporary), identity) == records, "release_download_mismatch")
    remote_tag(repository, identity)
    try:
        command(
            [
                *base,
                "edit",
                identity["tag"],
                "--repo",
                repository,
                "--verify-tag",
                "--draft=false",
                "--latest=false" if "rc" in identity["version"] else "--latest=true",
            ]
        )
        final = gh_api(endpoint)
        require(
            final.get("draft") is False
            and final.get("id") == release["id"]
            and final.get("tag_name") == identity["tag"]
            and final.get("prerelease") is ("rc" in identity["version"]),
            "release_publish_result_unknown",
        )
    except Exception:
        raise ReleaseError("release_publish_result_unknown") from None
    return {**identity, "state": "published", "asset_count": len(records)}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "validate",
            "image",
            "client",
            "windows-client",
            "linux-amd64-client",
            "linux-arm64-client",
            "setup",
            "assemble",
            "verify",
            "publish",
        ],
    )
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--ref")
    parser.add_argument("--ref-type")
    parser.add_argument("--github-output", type=Path)
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--inspect", type=Path)
    parser.add_argument("--platform", default="linux/amd64", choices=sorted(IMAGE_PLATFORMS))
    parser.add_argument("--unpack-to", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repository")
    args = parser.parse_args()
    try:
        identity = validate_source(REPOSITORY, args.tag, args.commit, args.ref, args.ref_type)
        if args.command == "validate":
            result = identity
            if args.github_output:
                with args.github_output.open("a") as stream:
                    stream.write("".join(f"{key}={value}\n" for key, value in identity.items()))
        elif args.command == "image":
            result = image_receipt(
                args.directory, identity, read_json(args.inspect), platform=args.platform
            )
        elif args.command in {
            "client",
            "windows-client",
            "linux-amd64-client",
            "linux-arm64-client",
        }:
            kind_map = {
                "client": "client",
                "windows-client": "windows_client",
                "linux-amd64-client": "linux_amd64_client",
                "linux-arm64-client": "linux_arm64_client",
            }
            result = client_receipt(
                args.directory, args.unpack_to, identity, kind=kind_map[args.command]
            )
        elif args.command == "setup":
            result = setup_receipt(REPOSITORY, args.directory, identity)
        elif args.command == "assemble":
            result = assemble(REPOSITORY, args.directory, args.output, identity)
        elif args.command == "verify":
            result = verify_bundle(args.directory, identity)
        else:
            result = publish(args.directory, identity, args.repository)
        print(json.dumps(result, sort_keys=True))
    except Exception as error:
        code = (
            str(error) if isinstance(error, ReleaseError) else "release_artifact_operation_failed"
        )
        print(json.dumps({"error": code}))
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
