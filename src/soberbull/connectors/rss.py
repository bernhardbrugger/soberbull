from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from .base import ConnectorError, NewsItem, get_text

NASDAQ_FEED = "https://www.nasdaq.com/feed/rssoutbound"


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def parse_rss(text: str, provider: str, since: datetime, until: datetime) -> list[NewsItem]:
    """RSS 2.0 items published in [since, until). Feeds with DTD or entity declarations are
    refused: they are not needed for news and can be used to blow up the parser."""
    head = text[:4000].upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in text.upper():
        raise ConnectorError(f"{provider}: feed refused (contains DTD or entity declarations)")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ConnectorError(f"{provider}: feed is not valid XML ({exc})") from exc
    channel = root.find("channel")
    out: list[NewsItem] = []
    for it in channel.findall("item") if channel is not None else []:
        fields = {_local(c.tag): (c.text or "").strip() for c in it}
        try:
            published = parsedate_to_datetime(fields["pubDate"]).astimezone(UTC)
        except (KeyError, TypeError, ValueError):
            continue
        if not (since <= published < until):
            continue
        link = fields.get("link", "")
        out.append(
            NewsItem(
                title=html.unescape(fields.get("title", "")),
                source=link.split("/")[2] if link.startswith("http") else "",
                url=link,
                published=published,
                provider=provider,
                publisher=fields.get("creator", ""),
            )
        )
    return out


class NasdaqRss:
    """Nasdaq.com's per-symbol RSS feed (keyless). Meant for personal use: check Nasdaq's terms
    before you build anything public on it. The feed only holds the latest ~15 items, so it
    covers today and the last day or two, not older dates."""

    name = "nasdaq-rss"

    def search(
        self, query: str, since: datetime, until: datetime, limit: int = 15
    ) -> list[NewsItem]:
        """`query` is the ticker symbol."""
        text = get_text(NASDAQ_FEED, {"symbol": query.upper()})
        return parse_rss(text, self.name, since, until)[:limit]
