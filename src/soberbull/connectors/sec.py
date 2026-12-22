from __future__ import annotations

import time
from datetime import UTC, datetime

from ..cache import JsonCache
from ..envvars import env_value
from .base import ConnectorError, NewsItem, get_json

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"

EIGHT_K_ITEMS = {
    "1.01": "entry into a material agreement",
    "1.02": "termination of a material agreement",
    "2.01": "completion of an acquisition or disposition",
    "2.02": "results of operations (earnings)",
    "2.03": "creation of a direct financial obligation",
    "3.02": "unregistered sales of equity",
    "4.02": "non-reliance on previously issued financials",
    "5.02": "departure or appointment of directors or officers",
    "5.07": "shareholder vote results",
    "7.01": "Regulation FD disclosure",
    "8.01": "other events",
    "9.01": "financial statements and exhibits",
}


def describe(form: str, items: str, doc_description: str) -> str:
    if form == "8-K":
        names = [EIGHT_K_ITEMS.get(i.strip(), f"item {i.strip()}") for i in items.split(",") if i]
        return "8-K current report: " + "; ".join(names) if names else "8-K current report"
    if form in ("4", "4/A"):
        return "Form 4 (insider transaction report)"
    if form == "144":
        return "Form 144 (notice of proposed sale of restricted stock)"
    if form in ("10-K", "10-Q"):
        return f"{form} periodic report"
    return f"{form}" + (f" ({doc_description})" if doc_description else "")


def parse_recent(sub: dict, since: datetime, until: datetime, limit: int = 15) -> list[NewsItem]:
    """Recent filings accepted in [since, until) as items that link to the filing index."""
    rec = sub.get("filings", {}).get("recent", {})
    cik = int(sub["cik"])
    out: list[NewsItem] = []
    for i, form in enumerate(rec.get("form", [])):
        try:
            accepted = datetime.strptime(
                rec["acceptanceDateTime"][i], "%Y-%m-%dT%H:%M:%S.%fZ"
            ).replace(tzinfo=UTC)
        except (KeyError, IndexError, ValueError):
            continue
        if not (since <= accepted < until):
            continue
        acc = rec["accessionNumber"][i]
        out.append(
            NewsItem(
                title=describe(
                    form,
                    rec.get("items", [""] * (i + 1))[i],
                    rec.get("primaryDocDescription", [""] * (i + 1))[i],
                ),
                source="sec.gov",
                url=f"{ARCHIVES}/{cik}/{acc.replace('-', '')}/{acc}-index.htm",
                published=accepted,
                provider="sec",
            )
        )
        if len(out) >= limit:
            break
    return out


class SecFilings:
    """Filings of one US-listed company straight from EDGAR (the primary source, keyless).

    The SEC asks every automated client to identify itself with a contact address. Set
    SOBERBULL_CONTACT (for example "Your Name you@example.com"); it is sent as the User-Agent
    and never stored or logged. The SEC allows at most 10 requests per second; this connector
    makes two requests per call and caches the ticker list for a day.
    """

    name = "sec"

    def __init__(self, contact: str | None = None, cache: JsonCache | None = None):
        self.contact = contact or env_value("SOBERBULL_CONTACT")
        if not self.contact:
            raise ConnectorError(
                "sec: set SOBERBULL_CONTACT (name and email; the SEC requires a contact in the "
                "User-Agent)"
            )
        self.cache = cache if cache is not None else JsonCache(ttl_seconds=24 * 3600)

    def _headers(self) -> dict[str, str]:
        return {"User-Agent": f"soberbull/0.0.1 {self.contact}"}

    def _tickers(self) -> dict:
        data = self.cache.get("sec:company_tickers")
        if data is None:
            data = get_json(TICKERS_URL, headers=self._headers())
            self.cache.put("sec:company_tickers", data)
            time.sleep(0.2)
        return data

    def companies(self) -> list[tuple[str, str]]:
        """Every US-listed company the SEC knows as (ticker, name): the list the filings use,
        kept for a day. Used to find a stock by its name."""
        return [
            (str(row["ticker"]).upper(), str(row.get("title") or ""))
            for row in self._tickers().values()
            if row.get("ticker")
        ]

    def cik(self, ticker: str) -> int:
        data = self._tickers()
        for row in data.values():
            if row.get("ticker", "").upper() == ticker.upper():
                return int(row["cik_str"])
        raise ConnectorError(f"sec: no US-listed company with ticker {ticker.upper()}")

    def search(
        self, query: str, since: datetime, until: datetime, limit: int = 15
    ) -> list[NewsItem]:
        """`query` is the ticker symbol."""
        sub = get_json(SUBMISSIONS_URL.format(cik=self.cik(query)), headers=self._headers())
        return parse_recent(sub, since, until, limit)
