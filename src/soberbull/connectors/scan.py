"""Market-wide insider filings from the EDGAR daily index (keyless, primary source).

EDGAR publishes, for every business day, a list of everything filed that day
(`daily-index/YYYY/QTRn/form.YYYYMMDD.idx`). The Form 4 lines of that list are the insider
transactions of the whole US market. Each Form 4 appears twice (once under the company, once under
the person), so filings are deduplicated by accession number. The complete submission text of one
filing holds the ownership document, which `parse_form4` already reads.

Built from the documented index format and tested on a hand-made sample in that format; it has not
yet been run against the live service from the machine that wrote it.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date

from ..cache import JsonCache
from .base import ConnectorError, InsiderTrade, get_text
from .insiders import MAX_XML_BYTES, _text, parse_form4
from .sec import SecFilings

INDEX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{year}/QTR{quarter}/form.{day}.idx"
FILES = "https://www.sec.gov/Archives"
LINE = re.compile(
    r"^(?P<form>4)\s+(?P<name>.+?)\s+(?P<cik>\d{1,10})\s+(?P<date>\d{8})\s+"
    r"(?P<path>edgar/data/\d+/(?P<acc>\d{10}-\d{2}-\d{6})\.txt)\s*$"
)
OWNERSHIP = re.compile(r"<ownershipDocument>.*?</ownershipDocument>", re.S)
TICKER = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


@dataclass(frozen=True)
class IndexEntry:
    """One Form 4 filing named by the daily index."""

    accession: str
    filed: str  # YYYY-MM-DD
    path: str  # edgar/data/<cik>/<accession>.txt, relative to the archive root
    company: str  # the filer on this line: the company or the person


@dataclass(frozen=True)
class Issuer:
    symbol: str
    name: str
    cik: int


def index_url(day: date) -> str:
    return INDEX_URL.format(
        year=day.year, quarter=(day.month - 1) // 3 + 1, day=day.strftime("%Y%m%d")
    )


def parse_daily_index(text: str) -> list[IndexEntry]:
    """The Form 4 filings of one daily index, one entry per accession number. Amendments (4/A)
    are left out: they repeat trades already reported and would count them twice."""
    seen: dict[str, IndexEntry] = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if not m or m["acc"] in seen:
            continue
        d = m["date"]
        seen[m["acc"]] = IndexEntry(
            accession=m["acc"],
            filed=f"{d[:4]}-{d[4:6]}-{d[6:]}",
            path=m["path"],
            company=m["name"].strip(),
        )
    return list(seen.values())


def extract_ownership(submission: str) -> str:
    """The ownership document inside a complete submission text file."""
    m = OWNERSHIP.search(submission)
    if not m:
        raise ConnectorError("sec: no ownership document in this submission")
    return m.group(0)


def parse_issuer(xml_text: str) -> Issuer | None:
    """Who the shares are of. None for a filing without a usable ticker (a private company, a
    fund, a symbol of 'NONE')."""
    if len(xml_text) > MAX_XML_BYTES or "<!DOCTYPE" in xml_text or "<!ENTITY" in xml_text:
        raise ConnectorError("sec: the Form 4 document is too large or declares entities")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ConnectorError("sec: the Form 4 document is not valid XML") from exc
    issuer = root.find("issuer")
    symbol = _text(issuer, "issuerTradingSymbol").upper()
    if not TICKER.match(symbol) or symbol == "NONE":
        return None
    try:
        cik = int(_text(issuer, "issuerCik"))
    except ValueError:
        cik = 0
    return Issuer(symbol, _text(issuer, "issuerName")[:80] or symbol, cik)


class SecMarketScan(SecFilings):
    """Every Form 4 of a business day, from the EDGAR daily index. Needs SOBERBULL_CONTACT like
    the other SEC sources. One request for the day's list, then one per filing that is read."""

    name = "sec"

    def __init__(self, contact: str | None = None, cache: JsonCache | None = None):
        super().__init__(contact, cache)

    def filings_on(self, day: date) -> list[IndexEntry]:
        """The Form 4 filings of one day. A holiday, a weekend and a day not yet published
        answer 404, which raises ConnectorError."""
        return parse_daily_index(get_text(index_url(day), headers=self._headers(), retries=1))

    def read(self, entry: IndexEntry) -> tuple[Issuer | None, list[InsiderTrade]]:
        """One filing: its issuer, and its open-market purchases and sales (routine lines such as
        awards and tax withholding are not kept)."""
        raw = get_text(f"{FILES}/{entry.path}", headers=self._headers(), retries=1)
        xml = extract_ownership(raw)
        issuer = parse_issuer(xml)
        if issuer is None:
            return None, []
        url = f"{FILES}/{entry.path}"
        trades = [
            t
            for t in parse_form4(xml, issuer.symbol, entry.accession, entry.filed, url)
            if t.code in ("P", "S")
        ]
        return issuer, trades
