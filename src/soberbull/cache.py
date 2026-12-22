from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

_traffic = threading.local()  # per thread: answers served from disk, real requests made


def note_network() -> None:
    """A connector is about to make a real request (called by the shared HTTP helper)."""
    _traffic.network = getattr(_traffic, "network", 0) + 1


def traffic() -> tuple[int, int]:
    """(cache hits, real requests) so far in this thread; the difference around a fetch tells
    whether it spent any of a provider's quota."""
    return getattr(_traffic, "hits", 0), getattr(_traffic, "network", 0)


def default_dir() -> Path:
    return Path(os.environ.get("SOBERBULL_CACHE") or Path.home() / ".soberbull" / "cache")


class JsonCache:
    """Small on-disk cache for API answers, so repeated questions do not use up a free quota.

    Keys are hashed, so API keys that appear in a URL never end up in a file name. Only the
    answer body is stored, never the request."""

    def __init__(self, folder: Path | None = None, ttl_seconds: float = 6 * 3600):
        self.folder = Path(folder) if folder else default_dir()
        self.ttl = ttl_seconds

    def _path(self, key: str) -> Path:
        return self.folder / (hashlib.sha256(key.encode()).hexdigest()[:32] + ".json")

    def get(self, key: str):
        p = self._path(key)
        try:
            if time.time() - p.stat().st_mtime > self.ttl:
                return None
            value = json.loads(p.read_text(encoding="utf-8"))
            _traffic.hits = getattr(_traffic, "hits", 0) + 1
            return value
        except (OSError, ValueError):
            return None

    def put(self, key: str, value) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self._path(key).write_text(json.dumps(value), encoding="utf-8")
        except OSError:
            pass
