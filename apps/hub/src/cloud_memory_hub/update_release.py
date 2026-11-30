"""Read only the official GitHub stable release feed."""

import http.client
import json
import threading
import time
import urllib.error
import urllib.request

from cloud_memory_hub.update_state import TAG

REPOSITORY = "Tsou92/Cloud-Memory-Hub"
RELEASES = f"https://github.com/{REPOSITORY}/releases"
API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
MAX_METADATA = 2 * 1024**2


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_latest():
    request = urllib.request.Request(
        API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Cloud-Memory-Hub"},
    )
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=6) as reply:
            data = reply.read(MAX_METADATA + 1)
        if len(data) > MAX_METADATA:
            raise ValueError("invalid_release_metadata")
        release = json.loads(data)
        tag = release.get("tag_name") if isinstance(release, dict) else None
        if (
            not isinstance(tag, str)
            or not TAG.fullmatch(tag)
            or release.get("draft") is not False
            or release.get("prerelease") is not False
            or release.get("html_url") != f"{RELEASES}/tag/{tag}"
        ):
            raise ValueError("invalid_release_metadata")
        return tag
    except urllib.error.HTTPError as error:
        with error:
            if error.code not in {403, 429}:
                raise
    # The public latest redirect is independent of the anonymous API quota.
    request = urllib.request.Request(RELEASES + "/latest", method="HEAD")
    try:
        with opener.open(request, timeout=6):
            raise ValueError("invalid_release_metadata")
    except urllib.error.HTTPError as error:
        with error:
            prefix = RELEASES + "/tag/"
            location = error.headers.get("Location", "")
            tag = location.removeprefix(prefix)
            if (
                error.code in {301, 302, 303, 307, 308}
                and location.startswith(prefix)
                and TAG.fullmatch(tag)
            ):
                return tag
            raise ValueError("invalid_release_metadata") from None


class ReleaseCache:
    def __init__(self):
        self.lock = threading.Lock()
        self.next_check = 0.0
        self.next_manual_check = 0.0
        self.tag = None
        self.checked_at = None
        self.available = False

    def check(self, *, refresh=False):
        with self.lock:
            now = time.monotonic()
            if now >= self.next_check or (refresh and now >= self.next_manual_check):
                try:
                    self.tag = fetch_latest()
                    self.available = True
                    self.checked_at = int(time.time())
                except (OSError, ValueError, http.client.HTTPException):
                    self.available = False
                finished = time.monotonic()
                self.next_manual_check = finished + 60
                self.next_check = finished + (1800 if self.available else 60)
            return self.tag, self.checked_at, self.available
