from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta

from .base import ConnectorError, NewsItem, get_json

BASE = "https://api.gdeltproject.org/api/v2/doc/doc"
MIN_INTERVAL = 5.5  # seconds between two questions; the service asks for one every five
LONG_WINDOW = timedelta(days=3)
MAX_RECORDS = 250  # the most the service returns for one question


def tidy(title: str) -> str:
    """GDELT puts spaces around punctuation: "$22 . 6 billion , says" -> "$22.6 billion, says".
    A hyphen is left alone, since a dash looks the same there."""
    title = re.sub(r"(\d) ([.,]) (\d)", r"\1\2\3", " ".join(title.split()))
    return re.sub(r" ([.,;:?!%)])", r"\1", title)


def any_of(terms: tuple[str, ...]) -> str:
    """The question for articles that hold at least one of the words or phrases."""
    quoted = [f'"{t}"' if " " in t else t for t in terms]
    return quoted[0] if len(quoted) == 1 else f"({' OR '.join(quoted)})"


def names_one(title: str, terms: tuple[str, ...]) -> bool:
    """Does the headline itself name one of the words (whole words, a plural counts too)?"""
    words = "|".join(re.escape(t) for t in terms)
    return re.search(rf"\b(?:{words})(?:s|es)?\b", title, re.IGNORECASE) is not None


def parse_articles(payload: dict) -> list[NewsItem]:
    items = []
    for a in payload.get("articles", []) or []:
        try:
            seen = datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        except (KeyError, ValueError):
            continue
        items.append(
            NewsItem(
                title=tidy(a.get("title") or ""),
                source=a.get("domain", ""),
                url=a.get("url", ""),
                published=seen,
                provider="gdelt",
            )
        )
    return items


class GdeltDoc:
    """GDELT DOC 2.0 article search. Keyless. The service asks for one request per 5 seconds,
    so this connector waits between two questions and backs off when it is told to slow down.
    Over a window of several days the most fitting articles are asked for: the newest ones would
    all be from the last hours."""

    name = "gdelt"
    _last = 0.0  # shared by every instance: the limit counts per address, not per object

    def search(
        self, query: str, since: datetime, until: datetime, limit: int = 15
    ) -> list[NewsItem]:
        wait = GdeltDoc._last + MIN_INTERVAL - time.monotonic()
        if GdeltDoc._last and wait > 0:
            time.sleep(wait)
        GdeltDoc._last = time.monotonic()
        payload = get_json(
            BASE,
            {
                "query": f"{query} sourcelang:eng",
                "mode": "artlist",
                "format": "json",
                "maxrecords": min(limit, MAX_RECORDS),
                "startdatetime": since.astimezone(UTC).strftime("%Y%m%d%H%M%S"),
                "enddatetime": until.astimezone(UTC).strftime("%Y%m%d%H%M%S"),
                "sort": "hybridrel" if until - since > LONG_WINDOW else "datedesc",
            },
            retries=1,
            wait=6.0,
        )
        if not isinstance(payload, dict):
            raise ConnectorError("gdelt: unexpected answer")
        return parse_articles(payload)
