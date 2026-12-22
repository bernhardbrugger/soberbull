"""Google Trends, through SerpApi (your own key): how much people search for a word.

Google has no stable public Trends API, so this reads SerpApi's `google_trends` engine, a paid
service with a small free allowance. A series is one search term; its value is Google's relative
interest, 0 to 100, where 100 is the term's own peak in the window asked for. It is *not* a
count of searches, it cannot be compared between two terms asked separately, and it says nothing
about later prices.

Every search uses up one of your SerpApi searches, so this connector is careful:

- an answer is cached for 20 hours, so repeated collections spend nothing;
- searches are counted per month in a small file next to the cache and stop at a limit
  (100 by default; `SERPAPI_MONTHLY_LIMIT` changes it), before SerpApi is asked;
- a failed answer is never cached, and a request is never repeated automatically.

Built from SerpApi's documented answer shape (`interest_over_time.timeline_data`, each point with
a `timestamp` and `values[].extracted_value`; errors as an `error` text) and tested on hand-made
samples in that shape. It has not been run against the live service from the machine that wrote
it, so it is marked experimental. The key travels in the request, so messages are rebuilt
without it. Your search words leave this machine and go to SerpApi and Google.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pandas as pd

from ..cache import JsonCache
from ..envvars import env_value
from .base import ConnectorError, get_json
from .spend import Ledger

URL = "https://serpapi.com/search.json"
# no comma: SerpApi reads one as "and"
TERM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+&'()\-]{0,59}$")
BROKEN_POINT = (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError, OSError)
CACHE_HOURS = 20
DEFAULT_MONTHLY_LIMIT = 100
WINDOW = "today 3-m"  # daily points for about three months


def term_from_id(series_id: str) -> str:
    """`Micron_Technology` -> `Micron Technology`; anything else is refused."""
    if not TERM.match(series_id or ""):
        raise ConnectorError(
            f"google-trends: {series_id!r} is not a search term like Micron_Technology "
            "(letters and digits, underscores for spaces, no commas)"
        )
    return series_id.replace("_", " ")


def parse_trends(payload: object, term: str = "") -> pd.DataFrame:
    """A SerpApi `google_trends` TIMESERIES answer -> one `value` column indexed by day, oldest
    first. The newest point Google marks as partial is dropped (it is still filling up). Raises
    ConnectorError with SerpApi's own message for an error answer."""
    if not isinstance(payload, dict):
        raise ConnectorError("google-trends: the answer was not a JSON object")
    error = payload.get("error")
    if error:
        text = re.sub(r"\s+", " ", str(error)).strip()[:200]
        if "hasn't returned any results" in text or "no results" in text.lower():
            raise ConnectorError(f"google-trends: Google has no data for {term or 'that term'}")
        raise ConnectorError(f"google-trends: {text}")
    over_time = payload.get("interest_over_time")
    points = over_time.get("timeline_data") if isinstance(over_time, dict) else None
    if not isinstance(points, list) or not points:
        raise ConnectorError(f"google-trends: no interest data in the answer for {term or 'it'}")
    values: dict[str, float] = {}
    for p in points:
        try:
            if not isinstance(p, dict) or p.get("partial_data"):
                continue
            day = datetime.fromtimestamp(int(str(p["timestamp"])), UTC).strftime("%Y-%m-%d")
            entry = p["values"][0]
            raw = entry.get("extracted_value", entry.get("value"))
            value = float(str(raw).replace("<", "").strip())  # "<1" is how Google shows tiny
            if not 0 <= value <= 100:
                continue
            values[day] = value
        except BROKEN_POINT:
            continue  # one broken point must not hide the others
    if not values:
        raise ConnectorError(f"google-trends: no readable points for {term or 'the term'}")
    df = pd.DataFrame({"value": pd.Series(values, dtype=float)})
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.sort_index()


# ── what has been spent this month ──────────────────────────────────────────────────────────

LEDGER = Ledger("serpapi_usage.json", "SERPAPI_MONTHLY_LIMIT", DEFAULT_MONTHLY_LIMIT)
monthly_limit = LEDGER.limit
searches_used = LEDGER.used
_count_search = LEDGER.count


class GoogleTrends:
    """Relative search interest for one term, daily for the last three months."""

    name = "google-trends"

    def __init__(self, api_key: str | None = None, cache: JsonCache | None = None):
        key = api_key or env_value("SERPAPI_API_KEY")
        if not key:
            raise ConnectorError("google-trends: set SERPAPI_API_KEY (your key from serpapi.com)")
        self.api_key: str = key
        self.cache = cache if cache is not None else JsonCache(ttl_seconds=CACHE_HOURS * 3600)

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        term = term_from_id(series_id)
        cache_key = f"serpapi:trends:{term.lower()}:{WINDOW}"
        payload = self.cache.get(cache_key)
        if payload is None:
            limit = monthly_limit()
            used = searches_used()
            if used >= limit:
                raise ConnectorError(
                    f"google-trends: this month's {limit} searches are used "
                    "(raise SERPAPI_MONTHLY_LIMIT only after checking your SerpApi plan)"
                )
            _count_search()  # counted before asking, so a failed try is not a free retry
            try:
                payload = get_json(
                    URL,
                    {
                        "engine": "google_trends",
                        "q": term,
                        "data_type": "TIMESERIES",
                        "date": WINDOW,
                        "api_key": self.api_key,
                    },
                    retries=0,
                )
            except ConnectorError as exc:
                raise ConnectorError(str(exc).replace(self.api_key, "<key>")) from None
            frame = parse_trends(payload, term)  # raises for an error answer: not cached
            self.cache.put(cache_key, payload)
            return frame.tail(days)
        return parse_trends(payload, term).tail(days)
