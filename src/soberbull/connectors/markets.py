"""Prediction markets as data: what traders currently pay for "this will happen".

A price between 0 and 1 is read as a probability, but it is only what the people trading it put at
stake. A market with little money, a wide spread or few trades says little, so every answer
carries its liquidity and spread and flags the thin ones. Read-only public endpoints, no key.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pandas as pd

from .base import ConnectorError, get_json

GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com/prices-history"
KALSHI_URL = "https://api.elections.kalshi.com/trade-api/v2"
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,198}$")
KALSHI_TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.-]{2,60}$")
KALSHI_SERIES = re.compile(r"^KX[A-Z0-9]{2,40}$")
THIN_LIQUIDITY = 25_000.0  # dollars on the order book
THIN_VOLUME_24H = 1_000.0
WIDE_SPREAD = 0.10  # ten points of probability


@dataclass(frozen=True)
class PredictionMarket:
    source: str  # polymarket or kalshi
    market_id: str  # the slug (polymarket) or the ticker (kalshi): the series id after "source:"
    question: str
    probability: float | None  # 0..1, of the named outcome
    label: str  # which outcome the probability belongs to
    volume_24h: float
    volume: float
    liquidity: float | None
    spread: float | None
    ends: datetime | None
    url: str

    @property
    def series_id(self) -> str:
        return f"{self.source}:{self.market_id}"

    @property
    def thin(self) -> list[str]:
        """Why this price deserves little trust, in words; empty when nothing stands out."""
        why = []
        if self.liquidity is not None and self.liquidity < THIN_LIQUIDITY:
            why.append(f"only ${self.liquidity:,.0f} on the order book")
        if self.volume_24h < THIN_VOLUME_24H:
            why.append(f"${self.volume_24h:,.0f} traded in 24 hours")
        if self.spread is not None and self.spread > WIDE_SPREAD:
            why.append(f"bid and ask {self.spread * 100:.0f} points apart")
        return why


def _json_list(value: object) -> list:
    if isinstance(value, list):
        return value
    try:
        out = json.loads(value) if isinstance(value, str) else []
    except ValueError:
        return []
    return out if isinstance(out, list) else []


def _float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _when(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def parse_polymarket_market(m: dict, event_slug: str = "") -> PredictionMarket | None:
    """One Polymarket market (gamma API) or None when it is closed or unreadable."""
    if not m.get("active") or m.get("closed") or not m.get("slug"):
        return None
    outcomes = [str(o) for o in _json_list(m.get("outcomes"))]
    prices = [_float(p) for p in _json_list(m.get("outcomePrices"))]
    if not outcomes or len(outcomes) != len(prices):
        return None
    if outcomes[:2] == ["Yes", "No"] and prices[0] is not None:
        label, prob = "Yes", prices[0]
    else:  # several outcomes: report the one the crowd favours
        known = [(p, o) for p, o in zip(prices, outcomes, strict=True) if p is not None]
        if not known:
            return None
        prob, label = max(known)
    bid, ask = _float(m.get("bestBid")), _float(m.get("bestAsk"))
    events = m.get("events") or [{}]
    slug = event_slug or str(events[0].get("slug") or m["slug"])
    return PredictionMarket(
        source="polymarket",
        market_id=str(m["slug"]),
        question=str(m.get("question") or "").strip(),
        probability=prob,
        label=label,
        volume_24h=_float(m.get("volume24hr")) or 0.0,
        volume=_float(m.get("volume")) or 0.0,
        liquidity=_float(
            m.get("liquidityNum") if m.get("liquidityNum") is not None else m.get("liquidity")
        ),
        spread=(ask - bid) if bid is not None and ask is not None else None,
        ends=_when(m.get("endDate")),
        url=f"https://polymarket.com/event/{slug}",
    )


def parse_polymarket_search(payload: dict, limit: int) -> list[PredictionMarket]:
    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        raise ConnectorError("polymarket: unexpected answer")
    found = []
    for ev in events:
        for m in ev.get("markets") or []:
            market = parse_polymarket_market(m, str(ev.get("slug") or ""))
            if market:
                found.append(market)
    found.sort(key=lambda x: x.volume_24h, reverse=True)
    return found[:limit]


class PolymarketMarkets:
    """Polymarket public data (gamma API), keyless: search by words."""

    name = "polymarket"

    def search(self, query: str, limit: int = 8) -> list[PredictionMarket]:
        query = (query or "").strip()
        if not 2 <= len(query) <= 80:
            raise ConnectorError("polymarket: the search text must be 2 to 80 characters")
        payload = get_json(
            f"{GAMMA_URL}/public-search",
            {"q": query, "limit_per_type": max(1, min(limit, 20)), "events_status": "active"},
        )
        return parse_polymarket_search(payload, limit)


def parse_polymarket_history(payload: dict, slug: str) -> pd.DataFrame:
    rows = payload.get("history") if isinstance(payload, dict) else None
    values = {}
    for r in rows or []:
        try:
            day = datetime.fromtimestamp(int(r["t"]), tz=UTC).strftime("%Y-%m-%d")
            values[day] = float(r["p"]) * 100  # percent, the last quote of each day
        except (KeyError, TypeError, ValueError):
            continue
    if not values:
        raise ConnectorError(f"polymarket: {slug}: no price history")
    df = pd.DataFrame({"value": pd.Series(values, dtype=float)})
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.sort_index()


class PolymarketOdds:
    """Probability of the Yes outcome of one Polymarket market over time, in percent. Series id:
    the market slug, for example polymarket:another-fed-rate-hike-in-2026."""

    name = "polymarket"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if not SLUG.match(series_id or ""):
            raise ConnectorError(f"polymarket: {series_id!r} is not a market slug")
        rows = get_json(f"{GAMMA_URL}/markets", {"slug": series_id})
        if not isinstance(rows, list) or not rows:
            raise ConnectorError(f"polymarket: no market with the slug {series_id!r}")
        tokens = _json_list(rows[0].get("clobTokenIds"))
        if not tokens:
            raise ConnectorError(f"polymarket: {series_id}: the market has no tradable outcomes")
        payload = get_json(CLOB_URL, {"market": tokens[0], "interval": "max", "fidelity": 1440})
        return parse_polymarket_history(payload, series_id).tail(max(2, min(days, 1000)))


def _dollars(value: object) -> float | None:
    got = _float(value)
    return got if got is not None else None


def parse_kalshi_market(m: dict) -> PredictionMarket | None:
    """One Kalshi market (a single yes/no contract) or None when it is not open or unreadable."""
    if m.get("status") not in ("active", "open") or not m.get("ticker"):
        return None
    bid, ask = _dollars(m.get("yes_bid_dollars")), _dollars(m.get("yes_ask_dollars"))
    last = _dollars(m.get("last_price_dollars"))
    prob = last if last else (((bid or 0) + ask) / 2 if ask else None)
    event = str(m.get("event_ticker") or m["ticker"])
    return PredictionMarket(
        source="kalshi",
        market_id=str(m["ticker"]),
        question=str(m.get("title") or "").strip(),
        probability=prob,
        label=str(m.get("yes_sub_title") or "Yes"),
        volume_24h=_float(m.get("volume_24h_fp")) or 0.0,
        volume=_float(m.get("volume_fp")) or 0.0,
        liquidity=None,
        spread=(ask - bid) if bid is not None and ask is not None else None,
        ends=_when(m.get("close_time")),
        url=f"https://kalshi.com/markets/{event.split('-')[0].lower()}",
    )


class KalshiMarkets:
    """Kalshi public market data, keyless. There is no keyword search here: ask for a series, for
    example KXFED (federal funds rate after each meeting), KXCPI (inflation), KXRECSSNBER
    (recession). Series tickers are on kalshi.com."""

    name = "kalshi"

    def search(self, query: str, limit: int = 8) -> list[PredictionMarket]:
        series = (query or "").strip().upper()
        if not KALSHI_SERIES.match(series):
            raise ConnectorError(
                "kalshi: give a series ticker such as KXFED, KXCPI or KXRECSSNBER "
                "(there is no keyword search; find tickers on kalshi.com)"
            )
        payload = get_json(
            f"{KALSHI_URL}/markets",
            {"series_ticker": series, "status": "open", "limit": max(1, min(limit * 3, 100))},
        )
        markets = payload.get("markets") if isinstance(payload, dict) else None
        if not isinstance(markets, list):
            raise ConnectorError("kalshi: unexpected answer")
        found = [x for x in (parse_kalshi_market(m) for m in markets) if x]
        found.sort(key=lambda x: (x.volume_24h, x.volume), reverse=True)
        return found[:limit]


def parse_kalshi_candles(payload: dict, ticker: str) -> pd.DataFrame:
    """Daily candles -> probability in percent: the last trade of the day, else the bid/ask mid
    when the quotes are within ten points of each other, else no value for that day."""
    rows = payload.get("candlesticks") if isinstance(payload, dict) else None
    values = {}
    for r in rows or []:
        try:
            day = datetime.fromtimestamp(int(r["end_period_ts"]), tz=UTC).strftime("%Y-%m-%d")
        except (KeyError, TypeError, ValueError):
            continue
        price = _float((r.get("price") or {}).get("close_dollars"))
        bid = _float((r.get("yes_bid") or {}).get("close_dollars"))
        ask = _float((r.get("yes_ask") or {}).get("close_dollars"))
        prob = price if price else None
        # With no trade that day, the middle of the quotes counts only when they are close
        # together: a bid of 1 cent and an ask of 93 cents say nothing about a probability.
        if prob is None and bid is not None and ask is not None and ask - bid <= WIDE_SPREAD:
            prob = (bid + ask) / 2
        if prob is not None:
            values[day] = prob * 100
    if not values:
        raise ConnectorError(
            f"kalshi: {ticker}: no usable price history (no trades, or quotes too far apart)"
        )
    df = pd.DataFrame({"value": pd.Series(values, dtype=float)})
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.sort_index()


class KalshiOdds:
    """Probability of one Kalshi contract over time, in percent. Series id: the market ticker, for
    example kalshi:KXFED-27APR-T6.00. Three requests: the market, its event, the candles."""

    name = "kalshi"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if not KALSHI_TICKER.match(series_id or ""):
            raise ConnectorError(f"kalshi: {series_id!r} is not a market ticker")
        try:
            market = get_json(f"{KALSHI_URL}/markets/{series_id}").get("market") or {}
        except ConnectorError as exc:
            if "HTTP 404" in str(exc):
                raise ConnectorError(f"kalshi: no market with the ticker {series_id!r}") from None
            raise
        event_ticker = market.get("event_ticker")
        if not event_ticker:
            raise ConnectorError(f"kalshi: no market with the ticker {series_id!r}")
        event = get_json(f"{KALSHI_URL}/events/{event_ticker}").get("event") or {}
        series = event.get("series_ticker")
        if not series:
            raise ConnectorError(f"kalshi: {series_id}: the event names no series")
        now = int(time.time())
        start = now - int(timedelta(days=max(2, min(days, 800))).total_seconds())
        payload = get_json(
            f"{KALSHI_URL}/series/{series}/markets/{series_id}/candlesticks",
            {"start_ts": start, "end_ts": now, "period_interval": 1440},
        )
        return parse_kalshi_candles(payload, series_id)
