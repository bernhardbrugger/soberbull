"""Daily equity prices from Twelve Data (your own free key).

Why this source: Alpha Vantage's free key returns 100 bars and 25 requests a day, which is too
little to test an idea across many tickers. Twelve Data's free plan is described by third parties
as roughly 800 requests a day with long daily history. **Those limits and the licence are not
verified here**; read the current terms and pricing before relying on them (see the connector's
terms and limits in `soberbull connectors --verbose`).

Built from the documented answer shape (`time_series` with `values` and `status`, errors as
`code`, `message`, `status: "error"`) and tested on hand-made samples in that shape; it has not
yet been run against the live service from the machine that wrote it.

The key travels in the request address, so error messages are rebuilt without it.
"""

from __future__ import annotations

import re
import time

import pandas as pd

from ..cache import JsonCache
from ..envvars import env_value
from .base import ConnectorError, get_json

BASE = "https://api.twelvedata.com/time_series"
MAX_OUTPUT = 5000  # the documented maximum of one answer
MIN_INTERVAL = 8.0  # seconds between uncached requests (the free plan is reported as 8 a minute)
SYMBOL = re.compile(r"^[A-Za-z0-9.\-^=]{1,20}$")
_last_call = [0.0]  # shared by every client in this process, like the free-tier spacing elsewhere


def _clean(message: object) -> str:
    return re.sub(r"\s+", " ", str(message).replace("**", "")).strip()[:200]


def parse_time_series(payload: object, symbol: str = "") -> pd.DataFrame:
    """A `time_series` answer -> daily bars indexed by date, oldest first. Raises ConnectorError
    with the provider's own message for an error answer (bad key, unknown symbol, no credits)."""
    if not isinstance(payload, dict):
        raise ConnectorError("twelvedata: the answer was not a JSON object")
    if payload.get("status") == "error" or ("code" in payload and "values" not in payload):
        message = _clean(payload.get("message") or "error")
        hint = " (the plan's limit: wait, or lower the budget in [collect.budgets])" if (
            "credits" in message.lower() or payload.get("code") == 429
        ) else ""  # fmt: skip
        raise ConnectorError(f"twelvedata: {message}{hint}")
    values = payload.get("values")
    if not isinstance(values, list) or not values:
        raise ConnectorError(f"twelvedata: no values in the answer for {symbol or 'the symbol'}")
    rows = {}
    for v in values:
        try:
            day = str(v["datetime"])[:10]
            close = float(v["close"])
            op = float(v.get("open") or close)
            hi = float(v.get("high") or max(op, close))
            lo = float(v.get("low") or min(op, close))
            vol = float(v.get("volume") or 0.0)
            pd.Timestamp(day)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue  # one broken row must not hide the others
        if close > 0:
            rows[day] = (op, hi, lo, close, vol)
    if not rows:
        raise ConnectorError("twelvedata: none of the rows could be read")
    df = pd.DataFrame.from_dict(
        rows, orient="index", columns=["open", "high", "low", "close", "volume"]
    )
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.sort_index()


class TwelveData:
    """Daily equity bars. Bring your own key (TWELVEDATA_API_KEY); it is read from the vault or
    the environment and never stored. Answers are cached on disk for 6 hours and requests are
    spaced so a free plan's per-minute limit is not hit."""

    name = "twelvedata"

    def __init__(self, api_key: str | None = None, cache: JsonCache | None = None):
        key = api_key or env_value("TWELVEDATA_API_KEY")
        if not key:
            raise ConnectorError(
                "twelvedata: set TWELVEDATA_API_KEY (a free key from twelvedata.com)"
            )
        self.api_key: str = key
        self.cache = cache if cache is not None else JsonCache()

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        if not SYMBOL.match(symbol or ""):
            raise ConnectorError(f"twelvedata: not a ticker symbol: {symbol!r}")
        sym = symbol.upper()
        size = max(1, min(int(days), MAX_OUTPUT))
        cache_key = f"twelvedata:daily:{sym}:{size}"
        payload = self.cache.get(cache_key)
        if payload is None:
            wait = MIN_INTERVAL - (time.monotonic() - _last_call[0])
            if _last_call[0] and wait > 0:
                time.sleep(wait)
            try:
                payload = get_json(
                    BASE,
                    {"symbol": sym, "interval": "1day", "outputsize": size, "apikey": self.api_key},
                )
            except ConnectorError as exc:
                raise ConnectorError(str(exc).replace(self.api_key, "<key>")) from None
            finally:
                _last_call[0] = time.monotonic()
            frame = parse_time_series(payload, sym)  # raises for an error answer: not cached
            self.cache.put(cache_key, payload)
            return frame.tail(days)
        return parse_time_series(payload, sym).tail(days)
