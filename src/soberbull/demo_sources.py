"""The demo's sources: they answer from the invented data of `demo.py` and refuse everything
live, so every page can be tried without a key, a request or a written row."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd

from .connectors.base import ConnectorError, NewsItem
from .connectors.industry import Industry, Member
from .connectors.markets import PredictionMarket
from .demo import STOCKS
from .providers import Providers
from .store import Store


class DemoMarkets:
    def search(self, query: str, limit: int = 8) -> list[PredictionMarket]:
        end = datetime.now(UTC) + timedelta(days=60)
        return [
            PredictionMarket("polymarket", "demo-acme-beats-q4", "Will Acme Robotics beat its Q4 "
                             "estimates? (invented)", 0.62, "Yes", 48000.0, 310000.0, 52000.0, 0.02,
                             end, ""),
            PredictionMarket("polymarket", "demo-quiet-market", "Will the demo index close above "
                             "125 this year? (invented)", 0.034, "Yes", 120.0, 900.0, 300.0, 0.2,
                             end, ""),
        ][:limit]  # fmt: skip


SYMBOLS_TEXT = "ACMEX, HOOLI, PIEDP or DEMOX"
EXPLAIN_NOTE = (
    "Demo: this brief is computed by the real code on invented data (prices, headlines and "
    "filings are made up). With your own sources the same question asks live data and uses "
    "your quota."
)


def _items(kind: str, symbols: list[str], needle: str = "", limit: int = 15) -> list[NewsItem]:
    """Items of the demo store as the connectors' own type (newest first)."""
    store = Store()
    try:
        rows = [r for s in symbols for r in store.items_for(kind, s, "1970-01-01T00:00:00", 50)]
    finally:
        store.close()
    rows.sort(key=lambda r: r["published"], reverse=True)
    if rows:  # the brief's window of days is not applied: the newest few days stand in for it
        newest = datetime.fromisoformat(rows[0]["published"])
        rows = [
            r for r in rows if datetime.fromisoformat(r["published"]) >= newest - timedelta(days=2)
        ]
    out = []
    for r in rows:
        if needle and needle not in r["title"].lower():
            continue
        out.append(NewsItem(
            r["title"], r["source"] or "", r["url"], datetime.fromisoformat(r["published"]),
            "demo", publisher=r["publisher"] or "", sentiment=r["sentiment"],
            sentiment_label=r["sentiment_label"] or "", relevance=r["relevance"],
        ))  # fmt: skip
    return out[:limit]


class DemoPrices:
    """The demo's own invented daily bars, as a price source, so that `why did it move?` works."""

    name = "demo (invented daily bars)"

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        store = Store()
        try:
            bars = store.bars_as_of("alphavantage", symbol)
        finally:
            store.close()
        if bars.empty:
            raise ConnectorError(
                f"demo: no invented data for {symbol.upper()}; the demo has {SYMBOLS_TEXT}"
            )
        return bars.tail(days)


class DemoNews:
    """Invented headlines that name the search text (the window of days is not applied)."""

    name = "demo (invented articles)"

    def search(self, query, since, until, limit: int = 15) -> list[NewsItem]:
        return _items("news", [*STOCKS], (query or "").lower(), limit)


class DemoFilings:
    """Invented filings of a symbol (the window of days is not applied)."""

    name = "demo (invented filings)"
    label = "invented demo filings, not SEC data"

    def search(self, symbol, since, until, limit: int = 15) -> list[NewsItem]:
        return _items("filing", [symbol.upper()], "", limit)

    def companies(self) -> list[tuple[str, str]]:
        """The invented companies, so the search has something to find in the demo."""
        return [(sym, row[0]) for sym, row in STOCKS.items()]


class DemoIndustry:
    """An invented industry list, so that similar companies can be tried out."""

    name = "demo (invented industry)"

    def known(self, ticker: str) -> bool:
        return False  # the button stays visible, as on a first visit

    def codes(self, tickers: list[str], ask: bool) -> dict[str, tuple[str, str] | None]:
        names = {"HOOLI": ("0001", "Invented cloud services")}
        return {t: names.get(t) for t in tickers} if ask else {}

    def industry(self, ticker: str) -> Industry:
        if ticker.upper() not in STOCKS:
            raise ConnectorError(f"demo: no invented industry for {ticker.upper()}")
        extra = {"ROBOX": "Roboxis Machines (demo)", "GEARX": "Gearworks (demo)",
                 "ARMSX": "Swivel Arms (demo)"}  # fmt: skip
        listed = {s: row[0] for s, row in STOCKS.items()} | extra
        members = [Member(s, n, 400 + 90 * i) for i, (s, n) in enumerate(listed.items())]
        rank = next(m.rank for m in members if m.symbol == ticker.upper())
        others = [m for m in members if m.symbol != ticker.upper()]
        return Industry("0000", "Invented industrial machines", rank, others)


class DemoProviders(Providers):
    """The dashboard's data sources for the demo. Prices, headlines and filings come from the
    demo's own invented data, so the brief answers `why did it move?` for the four invented
    symbols; every other live source is refused, and nothing is written. The profile and the
    store are the demo's own (the environment points there)."""

    def __init__(self) -> None:
        super().__init__(None)

    def _off(self, *args, **kwargs):
        raise ConnectorError("demo: live requests are switched off and the data here is invented")

    insiders = events = macro = scan = calendar = _off

    def prices(self, name: str):
        return DemoPrices()

    def news(self, name: str):
        return DemoNews()

    def filings(self):
        return DemoFilings()

    def industry(self):
        return DemoIndustry()

    def store(self):
        return None  # explaining a move must not write into the demo

    def markets(self, name: str):
        return DemoMarkets()
