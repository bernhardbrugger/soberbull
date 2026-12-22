from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import httpx
import pandas as pd

from ..cache import note_network

USER_AGENT = "soberbull/0.0.1 (+https://github.com/bernhardbrugger)"


class ConnectorError(RuntimeError):
    """A source could not deliver. The message says which source and why."""


@dataclass(frozen=True)
class NewsItem:
    title: str
    source: str
    url: str
    published: datetime
    provider: str
    fetched_at: datetime = field(default_factory=lambda: datetime.now().astimezone())
    publisher: str = ""
    sentiment: float | None = None
    sentiment_label: str = ""
    relevance: float | None = None


@dataclass(frozen=True)
class Event:
    """Something that happened somewhere: an earthquake, a storm, a wildfire."""

    id: str
    provider: str
    kind: str
    title: str
    time: datetime
    lat: float | None = None
    lon: float | None = None
    magnitude: float | None = None
    magnitude_unit: str = ""
    url: str = ""


INSIDER_KINDS = {
    "P": "buy",  # open-market purchase
    "S": "sell",  # open-market sale
    "A": "award",  # grant or award
    "M": "exercise",  # exercise or conversion of a derivative
    "F": "tax",  # shares withheld to pay tax or the exercise price
    "G": "gift",
}


@dataclass(frozen=True)
class InsiderTrade:
    """Insider transactions of one SEC Form 4, grouped by code, day and direction."""

    accession: str
    symbol: str
    owner: str
    role: str
    code: str  # the SEC transaction code: P, S, A, M, F, G, ...
    date: str  # transaction day, YYYY-MM-DD
    filed: str  # filing day, YYYY-MM-DD
    shares: float
    price: float | None  # volume-weighted over the grouped lines
    value: float | None
    acquired: bool  # True: acquired, False: disposed of
    planned: bool  # the filing says it was made under a Rule 10b5-1 plan
    shares_after: float | None
    url: str

    @property
    def kind(self) -> str:
        return INSIDER_KINDS.get(self.code, "other")

    @property
    def open_market(self) -> bool:
        """Only purchases and sales on the open market say something about a choice; awards,
        tax withholding and exercises are routine."""
        return self.code in ("P", "S")

    @property
    def delay_days(self) -> int:
        return (datetime.fromisoformat(self.filed) - datetime.fromisoformat(self.date)).days


class PriceProvider(Protocol):
    name: str

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        """Daily bars indexed by UTC date with columns open, high, low, close, volume."""


class NewsProvider(Protocol):
    name: str

    def search(
        self, query: str, since: datetime, until: datetime, limit: int = 15
    ) -> list[NewsItem]: ...


def _get(
    url: str,
    params: dict | None,
    headers: dict | None,
    retries: int,
    wait: float,
    parse: Callable[[httpx.Response], object],
    what: str,
):
    last: str = ""
    for attempt in range(retries + 1):
        note_network()
        try:
            r = httpx.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT, **(headers or {})},
                timeout=30.0,
            )
        except httpx.HTTPError as exc:
            last = f"network error: {exc}"
        else:
            if r.status_code == 200:
                try:
                    return parse(r)
                except ValueError:
                    last = f"answer was not {what} (first bytes: {r.text[:80]!r})"
            elif r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
            else:
                raise ConnectorError(f"{url}: HTTP {r.status_code}")
        if attempt < retries:
            time.sleep(wait * (attempt + 1))
    raise ConnectorError(f"{url}: gave up after {retries + 1} tries ({last})")


def get_json(
    url: str,
    params: dict | None = None,
    *,
    headers: dict | None = None,
    retries: int = 2,
    wait: float = 6.0,
):
    """GET JSON with a polite retry on 429/5xx. Never hammers: the wait grows with each retry."""
    return _get(url, params, headers, retries, wait, lambda r: r.json(), "JSON")


def get_text(
    url: str,
    params: dict | None = None,
    *,
    headers: dict | None = None,
    retries: int = 1,
    wait: float = 5.0,
) -> str:
    """GET text (for example RSS) with the same polite retry."""
    return _get(url, params, headers, retries, wait, lambda r: r.text, "text")


class EventProvider(Protocol):
    name: str

    def events(
        self,
        since: datetime,
        until: datetime,
        limit: int = 50,
        min_magnitude: float | None = None,
    ) -> list[Event]: ...


class MacroProvider(Protocol):
    name: str

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        """One `value` column indexed by period start, oldest first."""
