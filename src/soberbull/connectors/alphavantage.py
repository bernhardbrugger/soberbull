from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime

import pandas as pd

from ..cache import JsonCache
from ..envvars import env_value
from .base import ConnectorError, NewsItem, get_json

BASE = "https://www.alphavantage.co/query"
_last_call = [0.0]  # shared by every Alpha Vantage client in this process (free tier: 5 per minute)


def parse_daily(payload: dict) -> pd.DataFrame:
    """Alpha Vantage TIME_SERIES_DAILY JSON -> daily bars indexed by date, oldest first."""
    if "Time Series (Daily)" not in payload:
        note = payload.get("Note") or payload.get("Information") or payload.get("Error Message")
        raise ConnectorError(f"alphavantage: no series in answer ({note or list(payload)[:3]})")
    series = payload["Time Series (Daily)"]
    df = (
        pd.DataFrame.from_dict(series, orient="index")
        .rename(
            columns={
                "1. open": "open",
                "2. high": "high",
                "3. low": "low",
                "4. close": "close",
                "5. volume": "volume",
            }
        )[["open", "high", "low", "close", "volume"]]
        .astype(float)
    )
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.sort_index()


def parse_news(payload: dict, ticker: str) -> list[NewsItem]:
    """NEWS_SENTIMENT JSON -> items with the provider's own sentiment for `ticker`."""
    feed = payload.get("feed")
    if feed is None:
        note = payload.get("Information") or payload.get("Note") or payload.get("Error Message")
        if note and "no articles" in str(note).lower():
            return []
        raise ConnectorError(f"alphavantage: no feed in answer ({note or list(payload)[:3]})")
    out: list[NewsItem] = []
    for a in feed:
        try:
            published = datetime.strptime(a["time_published"], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
        except (KeyError, ValueError):
            continue
        score, label, relevance = None, "", None
        for t in a.get("ticker_sentiment") or []:
            if str(t.get("ticker", "")).upper() == ticker.upper():
                try:
                    score = float(t["ticker_sentiment_score"])
                    relevance = float(t["relevance_score"])
                except (KeyError, ValueError):
                    score, relevance = None, None
                label = t.get("ticker_sentiment_label", "")
                break
        out.append(
            NewsItem(
                title=(a.get("title") or "").strip(),
                source=a.get("source_domain") or a.get("source", ""),
                url=a.get("url", ""),
                published=published,
                provider="alphavantage",
                publisher=a.get("source", ""),
                sentiment=score,
                sentiment_label=label,
                relevance=relevance,
            )
        )
    return out


class _Client:
    """Key from the environment, answers cached on disk, requests spaced for the free tier."""

    min_interval = 13.0

    def __init__(self, api_key: str | None = None, cache: JsonCache | None = None):
        self.api_key = api_key or env_value("ALPHAVANTAGE_API_KEY")
        if not self.api_key:
            raise ConnectorError(
                "alphavantage: set ALPHAVANTAGE_API_KEY (a free key works; see the README)"
            )
        self.cache = cache if cache is not None else JsonCache()

    def _fetch(self, cache_key: str, params: dict, valid: Callable[[dict], bool]) -> dict:
        payload = self.cache.get(cache_key)
        if payload is None:
            wait = self.min_interval - (time.monotonic() - _last_call[0])
            if _last_call[0] and wait > 0:
                time.sleep(wait)
            payload = get_json(BASE, {**params, "apikey": self.api_key})
            _last_call[0] = time.monotonic()
            if isinstance(payload, dict) and valid(payload):
                self.cache.put(cache_key, payload)
        return payload


class AlphaVantage(_Client):
    """Daily equity prices. Bring your own key (personal use under Alpha Vantage's terms).

    The free key returns the latest 100 daily bars; a premium key unlocks the full history.
    Set ALPHAVANTAGE_API_KEY. The key is read from the environment and never stored.
    """

    name = "alphavantage"

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        payload = self._fetch(
            f"alphavantage:daily:{symbol.upper()}:compact",
            {"function": "TIME_SERIES_DAILY", "symbol": symbol.upper(), "outputsize": "compact"},
            lambda p: "Time Series (Daily)" in p,
        )
        return parse_daily(payload).tail(days)


class AlphaVantageNews(_Client):
    """News with the provider's own per-ticker sentiment score (NEWS_SENTIMENT).

    The score comes from Alpha Vantage's model, not from the publisher and not from us.
    `query` is the ticker symbol. Same key and personal-use terms as the price connector."""

    name = "alphavantage-news"

    def search(
        self, query: str, since: datetime, until: datetime, limit: int = 15
    ) -> list[NewsItem]:
        ticker = query.upper()
        t_from, t_to = since.strftime("%Y%m%dT%H%M"), until.strftime("%Y%m%dT%H%M")
        payload = self._fetch(
            f"alphavantage:news:{ticker}:{t_from}:{t_to}:{limit}",
            {
                "function": "NEWS_SENTIMENT",
                "tickers": ticker,
                "time_from": t_from,
                "time_to": t_to,
                "sort": "LATEST",
                "limit": min(limit, 50),
            },
            lambda p: "feed" in p,
        )
        return [n for n in parse_news(payload, ticker) if since <= n.published < until][:limit]
