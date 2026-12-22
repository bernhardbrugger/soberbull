"""Hacker News story titles that mention a name (Algolia search API, keyless): what the
technical crowd is sharing and discussing. The search is fuzzy ("Micron" also finds "Microsoft"),
so every title is checked again for the whole word before it is kept."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from .base import ConnectorError, NewsItem, get_json

HN_URL = "https://hn.algolia.com/api/v1/search_by_date"
HN_ITEM = "https://news.ycombinator.com/item?id={id}"


def parse_hn(payload: dict, query: str) -> list[NewsItem]:
    hits = payload.get("hits") if isinstance(payload, dict) else None
    if not isinstance(hits, list):
        raise ConnectorError("hackernews: unexpected answer")
    word = re.compile(rf"(?<![A-Za-z0-9]){re.escape(query)}(?![A-Za-z0-9])", re.IGNORECASE)
    out: list[NewsItem] = []
    for h in hits:
        title = str(h.get("title") or "").strip()
        if not title or not word.search(title) or h.get("created_at_i") is None:
            continue
        points, comments = h.get("points") or 0, h.get("num_comments") or 0
        out.append(
            NewsItem(
                title=title,
                source="news.ycombinator.com",
                url=str(h.get("url") or HN_ITEM.format(id=h.get("objectID", ""))),
                published=datetime.fromtimestamp(int(h["created_at_i"]), tz=UTC),
                provider="hackernews",
                publisher=f"Hacker News ({points} points, {comments} comments)",
            )
        )
    return out


class HackerNews:
    name = "hackernews"

    def search(
        self, query: str, since: datetime, until: datetime, limit: int = 15
    ) -> list[NewsItem]:
        query = (query or "").strip()
        if len(query) < 3 or len(query) > 60:
            raise ConnectorError("hackernews: the search text must be 3 to 60 characters")
        payload = get_json(
            HN_URL,
            {
                "query": query,
                "tags": "story",
                "restrictSearchableAttributes": "title",
                "numericFilters": (
                    f"created_at_i>{int(since.timestamp())},created_at_i<{int(until.timestamp())}"
                ),
                "hitsPerPage": max(1, min(limit * 4, 100)),
            },
        )
        return parse_hn(payload, query)[:limit]
