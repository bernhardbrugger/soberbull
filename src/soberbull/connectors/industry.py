"""Which US-listed companies share an industry, from the SEC (keyless, your contact address).

Every company that files with the SEC carries an industry code (SIC, for example 3674
"Semiconductors & Related Devices"). Three public lists together answer "who else is in it":
the company's own record names its code, EDGAR's company search lists every filer with that code,
and the ticker list says which of them are listed today. The ticker list runs roughly from large
to small companies; the SEC does not document that order, so it is only used to put companies of
a similar size first.

The company search answers 100 filers a page, many of them gone from the market, so a large
industry takes some requests. The answer is kept for a month. The company record ran live
(2026-12-22, Micron: 3674); the company search answers only to a real contact address and has not
been run yet, so its parser rests on hand-made samples.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from ..cache import JsonCache
from .base import ConnectorError, get_json, get_text
from .sec import SUBMISSIONS_URL, SecFilings

BROWSE_URL = "https://www.sec.gov/cgi-bin/browse-edgar"
CACHE_DAYS = 30
PAGE_SIZE = 100
MAX_PAGES = 40  # 4,000 filers; the largest industries are cut here and say so
PAUSE = 0.15  # seconds between two pages (the SEC allows 10 requests a second)
CIK_TAG = re.compile(r"<cik>\s*0*(\d{1,10})\s*</cik>", re.IGNORECASE)
CIK_LINK = re.compile(r"[?&;]CIK=0*(\d{1,10})\b", re.IGNORECASE)


@dataclass(frozen=True)
class Member:
    symbol: str
    name: str
    rank: int  # its place in the SEC's ticker list


@dataclass(frozen=True)
class Industry:
    code: str
    name: str
    rank: int  # the place of the company that was asked about
    members: list[Member] = field(default_factory=list)  # without that company
    complete: bool = True  # False: the industry has more filers than were read


def parse_ciks(text: str) -> list[int]:
    """The company numbers on one page of EDGAR's company search, each once, in order."""
    found = CIK_TAG.findall(text) or CIK_LINK.findall(text)
    return list(dict.fromkeys(int(c) for c in found))


class SecIndustry:
    """The listed companies that share a company's SEC industry code."""

    name = "sec"

    def __init__(self, contact: str | None = None, cache: JsonCache | None = None):
        self.sec = SecFilings(contact, cache)
        self.cache = cache if cache is not None else JsonCache(ttl_seconds=CACHE_DAYS * 86400)

    def _code(self, ticker: str, ask: bool) -> dict | None:
        key = f"sec:industry-of:{ticker.upper()}"
        row = self.cache.get(key)
        if row is None and ask:
            url = SUBMISSIONS_URL.format(cik=self.sec.cik(ticker))
            sub = get_json(url, headers=self.sec._headers())
            row = {
                "code": str(sub.get("sic") or "").strip(),
                "name": str(sub.get("sicDescription") or "").strip()[:80],
            }
            self.cache.put(key, row)
        return row

    def codes(self, tickers: list[str], ask: bool) -> dict[str, tuple[str, str] | None]:
        """The industry (code, name) of each ticker; None for one that has none (a fund, a stock
        the SEC does not list). With `ask` False only what is stored, and the rest is left out."""
        out: dict[str, tuple[str, str] | None] = {}
        if ask:
            self.sec._tickers()  # fails here, once, when the SEC cannot be reached
        for t in tickers:
            row = self._code(t, ask=False)
            if row is None and ask:
                try:
                    self.sec.cik(t)
                except ConnectorError:  # not on the SEC's list
                    out[t] = None
                    continue
                row = self._code(t, ask=True)
                time.sleep(PAUSE)
            if row is not None:
                code = str(row["code"])
                out[t] = (code, row["name"] or f"SIC {code}") if code.strip("0") else None
        return out

    def _filers(self, code: str, ask: bool) -> dict | None:
        key = f"sec:industry-filers:{code}"
        row = self.cache.get(key)
        if row is None and ask:
            ciks: dict[int, None] = {}
            complete = False
            for page in range(MAX_PAGES):
                if page:
                    time.sleep(PAUSE)
                text = get_text(
                    BROWSE_URL,
                    {
                        "action": "getcompany",
                        "SIC": code,
                        "owner": "exclude",
                        "count": PAGE_SIZE,
                        "start": page * PAGE_SIZE,
                        "output": "atom",
                    },
                    headers=self.sec._headers(),
                )
                found = parse_ciks(text)
                new = [c for c in found if c not in ciks]
                ciks.update(dict.fromkeys(new))
                if len(found) < PAGE_SIZE or not new:
                    complete = True
                    break
            if not ciks:
                raise ConnectorError(f"sec: the company list of industry {code} could not be read")
            row = {"ciks": list(ciks), "complete": complete}
            self.cache.put(key, row)
        return row

    def known(self, ticker: str) -> bool:
        """Is the answer stored, so that asking costs (almost) nothing?"""
        row = self._code(ticker, ask=False)
        return bool(row and row["code"] and self._filers(row["code"], ask=False))

    def industry(self, ticker: str) -> Industry:
        row = self._code(ticker, ask=True) or {}
        code = row.get("code") or ""
        if not code.strip("0"):
            raise ConnectorError(
                f"sec: no industry is listed for {ticker.upper()} (funds usually have none)"
            )
        filers = self._filers(code, ask=True) or {}
        wanted = set(filers.get("ciks") or [])
        own, rank = self.sec.cik(ticker), 0
        members: dict[int, Member] = {}
        for place, item in enumerate(self.sec._tickers().values(), 1):
            cik = int(item.get("cik_str") or 0)
            if cik == own:
                rank = rank or place
            elif cik in wanted and cik not in members and item.get("ticker"):
                # a company with several share classes counts once, by its first ticker
                symbol = str(item["ticker"]).upper()
                members[cik] = Member(symbol, str(item.get("title") or ""), place)
        name = row.get("name") or f"SIC {code}"
        return Industry(code, name, rank, list(members.values()), bool(filers.get("complete")))
