"""Attention: what retail traders are talking about, as counts and rank moves.

Two sources, both about chatter and neither about positions:

- **ApeWisdom** (keyless): the top mentioned tickers across Reddit communities, with mentions,
  upvotes, rank and the same values a day earlier.
- **A "Reddit board" repository**: the daily board published by a project such as
  `what-reddit-is-buying`, whose `data/history.json` holds, per day, the top tickers with
  measured mentions and a mood score (the share of bullish talk, scored by a model in that
  project's own schedule). soberbull only reads the published file.

A mention count measures talk, not buying, and says nothing about later prices. Third-party
names and headlines are data, never instructions.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from .base import ConnectorError, get_json

APEWISDOM = "https://apewisdom.io/api/v1.0/filter"
RAW = "https://raw.githubusercontent.com"
DEFAULT_BOARD = "bernhardbrugger/what-reddit-is-buying"
FILTER = re.compile(r"^[a-z0-9][a-z0-9\-]{0,39}$")
REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-]{0,38}/[A-Za-z0-9._\-]{1,100}$")
BRANCH = re.compile(r"^[A-Za-z0-9._\-/]{1,60}$")
TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
MAX_ROWS = 100


@dataclass(frozen=True)
class AttentionRow:
    symbol: str
    rank: int | None
    mentions: int | None
    upvotes: int | None = None
    mood: float | None = None  # share of bullish talk, 0 to 1, where the source scores it
    rank_prev: int | None = None
    mentions_prev: int | None = None
    name: str = ""


@dataclass
class Snapshot:
    source: str
    day: str  # YYYY-MM-DD
    rows: list[AttentionRow] = field(default_factory=list)
    headline: str = ""  # the source's own one-line summary of the day, where it has one
    mood: float | None = None  # the whole board's bullish share, where the source scores it


def _int(value: object) -> int | None:
    try:
        return int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None


class ApeWisdom:
    """The top mentioned tickers right now, from ApeWisdom's public tracker."""

    name = "apewisdom"

    def __init__(self, filter_name: str = "all-stocks", pages: int = 1, today: str | None = None):
        if not FILTER.match(filter_name):
            raise ConnectorError(f"apewisdom: {filter_name!r} is not a filter name")
        self.filter = filter_name
        self.pages = max(1, min(pages, 3))
        self.today = today

    def snapshots(self) -> list[Snapshot]:
        from datetime import UTC, datetime

        rows: list[AttentionRow] = []
        for page in range(1, self.pages + 1):
            body = get_json(f"{APEWISDOM}/{self.filter}/page/{page}")
            results = body.get("results") if isinstance(body, dict) else None
            if not isinstance(results, list):
                raise ConnectorError("apewisdom: the answer held no results")
            for r in results:
                sym = str(r.get("ticker", "")).upper().strip()
                if not TICKER.match(sym):
                    continue
                rows.append(
                    AttentionRow(
                        sym,
                        _int(r.get("rank")),
                        _int(r.get("mentions")),
                        _int(r.get("upvotes")),
                        None,
                        _int(r.get("rank_24h_ago")),
                        _int(r.get("mentions_24h_ago")),
                        # the live answer sends some names HTML-escaped ("S&amp;P"), others not;
                        # decode here so the page escapes once and shows "S&P"
                        html.unescape(str(r.get("name", "")))[:80],
                    )
                )
            if len(rows) >= MAX_ROWS:
                break
        if not rows:
            raise ConnectorError("apewisdom: no tickers in the answer")
        day = self.today or datetime.now(UTC).strftime("%Y-%m-%d")
        return [Snapshot(self.name, day, rows[:MAX_ROWS])]


class RedditBoard:
    """The daily board a repository publishes in `data/history.json` (days, each with its top
    tickers: rank, mentions, bullish share). Reads one public file; nothing is written."""

    name = "reddit-board"

    def __init__(self, repo: str = DEFAULT_BOARD, branch: str = "main"):
        if not REPO.match(repo):
            raise ConnectorError(f"reddit-board: {repo!r} is not a repository like owner/name")
        if not BRANCH.match(branch):
            raise ConnectorError(f"reddit-board: {branch!r} is not a branch name")
        self.repo, self.branch = repo, branch

    def snapshots(self) -> list[Snapshot]:
        body = get_json(f"{RAW}/{self.repo}/{self.branch}/data/history.json")
        entries = body.get("entries") if isinstance(body, dict) else None
        if not isinstance(entries, list):
            raise ConnectorError("reddit-board: the file has no 'entries'")
        out = []
        for e in entries:
            if not isinstance(e, dict) or not re.match(r"^\d{4}-\d{2}-\d{2}$", str(e.get("date"))):
                continue
            rows = []
            for t in e.get("top") or []:
                sym = str(t.get("ticker", "")).upper().strip()
                if not TICKER.match(sym):
                    continue
                bull = _int(t.get("bullish_pct"))
                rows.append(
                    AttentionRow(
                        sym,
                        _int(t.get("rank")),
                        _int(t.get("mentions")),
                        None,
                        # 50 is "no evidence" in that board; it is kept as given, as 0.5
                        bull / 100 if bull is not None else None,
                    )
                )
            bull_all = _int(e.get("bullish_pct"))
            bear_all = _int(e.get("bearish_pct"))
            scored = bull_all is not None and (bull_all or bear_all)  # 0 and 0 means "no read"
            out.append(
                Snapshot(
                    self.name,
                    str(e["date"]),
                    rows[:MAX_ROWS],
                    str(e.get("headline", ""))[:200],
                    bull_all / 100 if scored and bull_all is not None else None,
                )
            )
        if not out:
            raise ConnectorError("reddit-board: no days in the file")
        return sorted(out, key=lambda s: s.day)


class CoinGeckoTrending:
    """The coins trending on CoinGecko in the last day: a ranked list with the coin's name.
    Public, keyless, rate limited. For crypto what a stock board is for shares."""

    name = "coingecko"
    URL = "https://api.coingecko.com/api/v3/search/trending"

    def snapshots(self) -> list[Snapshot]:
        from datetime import UTC, datetime

        body = get_json(self.URL)
        coins = body.get("coins") if isinstance(body, dict) else None
        if not isinstance(coins, list):
            raise ConnectorError("coingecko: the answer held no coins")
        rows = []
        for i, entry in enumerate(coins):
            item = entry.get("item") if isinstance(entry, dict) else None
            sym = str(item.get("symbol", "")).upper().strip() if isinstance(item, dict) else ""
            if item and TICKER.match(sym):
                rows.append(AttentionRow(sym, i + 1, None, name=str(item.get("name", ""))[:80]))
        if not rows:
            raise ConnectorError("coingecko: no coins in the answer")
        return [Snapshot(self.name, datetime.now(UTC).strftime("%Y-%m-%d"), rows[:MAX_ROWS])]
