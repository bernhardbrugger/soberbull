"""A monthly count of what a paid service has been asked, kept next to the cache.

Some sources bill every request (SerpApi searches, reads on X). A connector that uses one counts
each request here before it is sent and stops at a limit you can change, so a collection that runs
every day cannot spend more than you meant to. The count is a small file; a month that has no entry
is a month with nothing spent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .. import cache as cache_mod
from ..envvars import env_value


class Ledger:
    def __init__(self, filename: str, limit_setting: str, default_limit: int):
        self.filename, self.limit_setting, self.default_limit = (
            filename,
            limit_setting,
            default_limit,
        )

    def _path(self) -> Path:
        return cache_mod.default_dir() / self.filename

    @staticmethod
    def _month(now: datetime | None = None) -> str:
        return (now or datetime.now(UTC)).strftime("%Y-%m")

    def limit(self) -> int:
        raw = env_value(self.limit_setting)
        try:
            return max(0, min(int(str(raw).strip()), 100000)) if raw else self.default_limit
        except ValueError:
            return self.default_limit

    def used(self, now: datetime | None = None) -> int:
        """Requests sent in the month of `now` (UTC), 0 when nothing is recorded."""
        try:
            data = json.loads(self._path().read_text(encoding="utf-8"))
            return max(0, int(data.get(self._month(now), 0)))
        except (OSError, ValueError, TypeError, AttributeError):
            return 0

    def count(self, now: datetime | None = None) -> None:
        """Record one more request. A file that cannot be written does not stop the request."""
        try:
            self._path().parent.mkdir(parents=True, exist_ok=True)
            self._path().write_text(
                json.dumps({self._month(now): self.used(now) + 1}), encoding="utf-8"
            )
        except OSError:
            pass

    def left(self) -> int:
        return max(0, self.limit() - self.used())
