"""Company fundamentals and the analysts' consensus from Alpha Vantage (your own key).

One `OVERVIEW` request per company returns the ratios people look at (price to earnings, margins,
growth, the 52-week range) and what the analysts that Alpha Vantage follows say: how many rate it
strong buy to strong sell, and their average price target. All of it is the provider's aggregate:
soberbull shows it as that, never as its own view. A request spends one of the 25 a day of a free
key, so an answer is kept for 24 hours.

Built from the documented answer shape (a flat object of text values, `"None"` or `"-"` where a
value is missing, `Information` or `Note` when the daily limit is reached, an empty object for a
symbol without fundamentals such as an ETF or a coin) and tested on hand-made samples in that
shape; it has not yet been run against the live service.
"""

from __future__ import annotations

import re

from ..cache import JsonCache
from ..envvars import env_value
from .base import ConnectorError, get_json

BASE = "https://www.alphavantage.co/query"
SYMBOL = re.compile(r"^[A-Za-z0-9.\-]{1,12}$")
CACHE_HOURS = 24

NUMBERS = {  # our name -> the provider's field
    "market_cap": "MarketCapitalization", "pe": "TrailingPE", "forward_pe": "ForwardPE",
    "peg": "PEGRatio", "price_to_sales": "PriceToSalesRatioTTM",
    "price_to_book": "PriceToBookRatio",
    "ev_to_ebitda": "EVToEBITDA", "eps": "EPS", "dividend_yield": "DividendYield",
    "profit_margin": "ProfitMargin", "operating_margin": "OperatingMarginTTM",
    "return_on_equity": "ReturnOnEquityTTM", "revenue": "RevenueTTM",
    "revenue_growth": "QuarterlyRevenueGrowthYOY", "earnings_growth": "QuarterlyEarningsGrowthYOY",
    "beta": "Beta", "high_52w": "52WeekHigh", "low_52w": "52WeekLow",
    "sma_50": "50DayMovingAverage", "sma_200": "200DayMovingAverage",
    "target_price": "AnalystTargetPrice", "strong_buy": "AnalystRatingStrongBuy",
    "buy": "AnalystRatingBuy", "hold": "AnalystRatingHold", "sell": "AnalystRatingSell",
    "strong_sell": "AnalystRatingStrongSell",
}  # fmt: skip
TEXTS = {
    "name": "Name",
    "sector": "Sector",
    "industry": "Industry",
    "latest_quarter": "LatestQuarter",
}


def _number(value: object) -> float | None:
    try:
        text = str(value).strip()
        if text in ("", "None", "-", "null", "N/A"):
            return None
        return float(text)
    except ValueError:
        return None


def parse_overview(payload: object, symbol: str = "") -> dict:
    """An OVERVIEW answer -> the numbers and texts above (None where the provider has none).
    Raises ConnectorError with the provider's own words for a limit or an unknown symbol."""
    if not isinstance(payload, dict):
        raise ConnectorError("alphavantage: the answer was not a JSON object")
    note = payload.get("Information") or payload.get("Note")
    if note and "Symbol" not in payload:
        raise ConnectorError(f"alphavantage: {' '.join(str(note).split())[:160]}")
    if payload.get("Error Message"):
        raise ConnectorError(
            f"alphavantage: {' '.join(str(payload['Error Message']).split())[:160]}"
        )
    if not payload.get("Symbol"):
        raise ConnectorError(
            f"alphavantage: no fundamentals for {symbol or 'that symbol'} "
            "(funds, coins and some foreign listings have none)"
        )
    out: dict = {k: _number(payload.get(v)) for k, v in NUMBERS.items()}
    out.update({k: (str(payload.get(v) or "").strip()[:80] or None) for k, v in TEXTS.items()})
    out["symbol"] = str(payload["Symbol"]).upper()
    return out


class AlphaVantageOverview:
    """Fundamentals and analyst consensus for one US-listed company. Your key
    (ALPHAVANTAGE_API_KEY); the answer is cached on disk for 24 hours."""

    name = "alphavantage-overview"

    def __init__(self, api_key: str | None = None, cache: JsonCache | None = None):
        key = api_key or env_value("ALPHAVANTAGE_API_KEY")
        if not key:
            raise ConnectorError("alphavantage: set ALPHAVANTAGE_API_KEY (a free key)")
        self.api_key: str = key
        self.cache = cache if cache is not None else JsonCache(ttl_seconds=CACHE_HOURS * 3600)

    def overview(self, symbol: str) -> dict:
        if not SYMBOL.match(symbol or ""):
            raise ConnectorError(f"alphavantage: not a ticker symbol: {symbol!r}")
        sym = symbol.upper()
        cache_key = f"alphavantage:overview:{sym}"
        payload = self.cache.get(cache_key)
        if payload is None:
            try:
                payload = get_json(
                    BASE, {"function": "OVERVIEW", "symbol": sym, "apikey": self.api_key}, retries=0
                )
            except ConnectorError as exc:
                raise ConnectorError(str(exc).replace(self.api_key, "<key>")) from None
            parsed = parse_overview(payload, sym)  # raises for a limit: not cached
            self.cache.put(cache_key, payload)
            return parsed
        return parse_overview(payload, sym)
