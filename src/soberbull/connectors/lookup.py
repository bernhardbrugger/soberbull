"""Find a stock by its name or part of its ticker with Alpha Vantage `SYMBOL_SEARCH` (your key).

One request returns the best matches worldwide: the symbol as Alpha Vantage writes it (`SAP.DEX`,
`TSCO.LON`), the name, the kind (equity, ETF), the region and the currency it is quoted in. A
request spends one of the requests of a free key, so an answer is kept for a week.

Built from the documented answer shape (`bestMatches`, a list of objects with numbered keys such as
`1. symbol`; `Information` or `Note` when the daily limit is reached) and tested on hand-made
samples in that shape; it has not yet been run against the live service.
"""

from __future__ import annotations

import re

from ..cache import JsonCache
from ..envvars import env_value
from .base import ConnectorError, get_json

BASE = "https://www.alphavantage.co/query"
CACHE_DAYS = 7
MAX_QUERY = 60
QUERY = re.compile(rf"^[\w .,&'\-]{{2,{MAX_QUERY}}}$")


def clean_query(text: str) -> str:
    """The search text as it is sent: trimmed, single spaces. Raises ValueError if unusable."""
    query = " ".join((text or "").split())
    if not QUERY.match(query):
        raise ValueError(f"search for 2 to {MAX_QUERY} letters or digits, for example 'Siemens'")
    return query


def parse_matches(payload: object) -> list[dict]:
    """A SYMBOL_SEARCH answer -> `[{"symbol", "name", "kind", "region", "currency"}]`.
    Raises ConnectorError with the provider's own words for a limit or a refusal."""
    if not isinstance(payload, dict):
        raise ConnectorError("alphavantage: the answer was not a JSON object")
    note = payload.get("Information") or payload.get("Note")
    if note and "bestMatches" not in payload:
        raise ConnectorError(f"alphavantage: {' '.join(str(note).split())[:160]}")
    if payload.get("Error Message"):
        raise ConnectorError(
            f"alphavantage: {' '.join(str(payload['Error Message']).split())[:160]}"
        )
    matches = payload.get("bestMatches")
    if not isinstance(matches, list):
        raise ConnectorError("alphavantage: the answer has no list of matches")
    out: list[dict] = []
    for row in matches:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("1. symbol") or "").strip().upper()
        if not symbol:
            continue
        out.append(
            {
                "symbol": symbol,
                "name": str(row.get("2. name") or "").strip()[:100],
                "kind": str(row.get("3. type") or "").strip()[:30],
                "region": str(row.get("4. region") or "").strip()[:40],
                "currency": str(row.get("8. currency") or "").strip()[:8],
            }
        )
    return out


class AlphaVantageSearch:
    """Best matches for a name or ticker, worldwide. Your key (ALPHAVANTAGE_API_KEY); the answer
    is cached on disk for a week."""

    name = "alphavantage-search"

    def __init__(self, api_key: str | None = None, cache: JsonCache | None = None):
        key = api_key or env_value("ALPHAVANTAGE_API_KEY")
        if not key:
            raise ConnectorError("alphavantage: set ALPHAVANTAGE_API_KEY (a free key)")
        self.api_key: str = key
        self.cache = cache if cache is not None else JsonCache(ttl_seconds=CACHE_DAYS * 86400)

    @staticmethod
    def _cache_key(query: str) -> str:
        return f"alphavantage:search:{query.lower()}"

    def cached(self, text: str) -> list[dict] | None:
        """The stored answer for this search, or None. Never makes a request."""
        try:
            payload = self.cache.get(self._cache_key(clean_query(text)))
        except ValueError:
            return None
        return None if payload is None else parse_matches(payload)

    def find(self, text: str) -> list[dict]:
        query = clean_query(text)
        key = self._cache_key(query)
        payload = self.cache.get(key)
        if payload is None:
            try:
                payload = get_json(
                    BASE,
                    {"function": "SYMBOL_SEARCH", "keywords": query, "apikey": self.api_key},
                    retries=0,
                )
            except ConnectorError as exc:
                raise ConnectorError(str(exc).replace(self.api_key, "<key>")) from None
            matches = parse_matches(payload)  # raises for a limit: not cached
            self.cache.put(key, payload)
            return matches
        return parse_matches(payload)
