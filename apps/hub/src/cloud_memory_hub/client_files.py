"""Read client-owned state with native permission checks on each platform."""

import os
import stat

from cloud_memory_hub.onboarding.connect import ConnectError, checked_path, read_file, windows_acl


def read_private_client_file(path, *, limit=4096, missing_ok=False):
    if os.name == "nt":
        try:
            check_windows_private_path(path)
            raw = read_file(path)
        except ConnectError:
            raise ValueError("unsafe_client_file") from None
        except FileNotFoundError:
            if missing_ok:
                return None
            raise
    else:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_mode & 0o077
                or info.st_uid != os.getuid()
                or info.st_nlink != 1
            ):
                raise ValueError("unsafe_client_file")
            raw = stream.read(limit + 1)
    if raw is None or len(raw) > limit:
        raise ValueError("invalid_client_file")
    return raw


def check_windows_private_path(path, *, directory=False):
    try:
        path = checked_path(path)
        info = path.lstat()
        if directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("unsafe_client_directory")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unsafe_client_file")
        windows_acl(path)
    except ConnectError:
        raise ValueError("unsafe_client_file") from None
