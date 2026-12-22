"""Insider transactions from SEC Form 4 (EDGAR, keyless), read as data, not as headlines.

A Form 4 lists what directors, officers and 10% owners did with their company's shares. Most of
it is routine (awards, shares withheld for tax, option exercises). Only open-market purchases
(code P) and sales (code S) show a choice, and sales are often scheduled long ahead under a
Rule 10b5-1 plan, which the filing says. The filing day minus the trade day is the disclosure delay.
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from datetime import UTC, datetime

from .base import ConnectorError, InsiderTrade, get_json, get_text
from .sec import ARCHIVES, SUBMISSIONS_URL, SecFilings

MAX_XML_BYTES = 400_000


def _text(node: ET.Element | None, path: str) -> str:
    found = node.find(path) if node is not None else None
    return (found.text or "").strip() if found is not None else ""


def _flag(value: str) -> bool:
    return value.strip().lower() in ("1", "true")


def _number(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def _role(owner: ET.Element) -> str:
    rel = owner.find("reportingOwnerRelationship")
    parts = []
    if rel is not None:
        if _flag(_text(rel, "isOfficer")):
            parts.append(_text(rel, "officerTitle") or "Officer")
        if _flag(_text(rel, "isDirector")):
            parts.append("Director")
        if _flag(_text(rel, "isTenPercentOwner")):
            parts.append("10% owner")
    return ", ".join(parts) or "Other insider"


def parse_form4(
    xml_text: str, symbol: str, accession: str, filed: str, url: str = ""
) -> list[InsiderTrade]:
    """One Form 4 document -> trades grouped by (code, day, direction). Raises ConnectorError for
    a document that is not a readable Form 4. Documents declaring entities or a DTD are refused:
    the file comes from outside."""
    if len(xml_text) > MAX_XML_BYTES or "<!DOCTYPE" in xml_text or "<!ENTITY" in xml_text:
        raise ConnectorError("sec: the Form 4 document is too large or declares entities")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ConnectorError("sec: the Form 4 document is not valid XML") from exc
    if root.tag != "ownershipDocument":
        raise ConnectorError("sec: not an ownership document")
    owner = root.find("reportingOwner")
    name = _text(owner, "reportingOwnerId/rptOwnerName") or "unknown"
    role = _role(owner) if owner is not None else "Other insider"
    planned = _flag(_text(root, "aff10b5One"))
    groups: dict[tuple[str, str, bool], dict] = {}
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        code = _text(tx, "transactionCoding/transactionCode")
        day = _text(tx, "transactionDate/value")
        shares = _number(_text(tx, "transactionAmounts/transactionShares/value"))
        if not code or not day or shares is None or shares <= 0:
            continue
        price = _number(_text(tx, "transactionAmounts/transactionPricePerShare/value"))
        acquired = _text(tx, "transactionAmounts/transactionAcquiredDisposedCode/value") == "A"
        g = groups.setdefault(
            (code, day, acquired), {"shares": 0.0, "priced": 0.0, "value": 0.0, "after": None}
        )
        g["shares"] += shares
        if price:
            g["priced"] += shares
            g["value"] += shares * price
        g["after"] = _number(
            _text(tx, "postTransactionAmounts/sharesOwnedFollowingTransaction/value")
        )
    out = []
    for (code, day, acquired), g in groups.items():
        out.append(
            InsiderTrade(
                accession=accession,
                symbol=symbol.upper(),
                owner=name,
                role=role,
                code=code,
                date=day,
                filed=filed,
                shares=g["shares"],
                price=g["value"] / g["priced"] if g["priced"] else None,
                value=g["value"] if g["priced"] else None,
                acquired=acquired,
                planned=planned,
                shares_after=g["after"],
                url=url,
            )
        )
    return out


class SecInsiders(SecFilings):
    """Form 4 insider transactions of one US-listed company. Needs SOBERBULL_CONTACT like the
    filings source. Each filing costs one request, so filings already stored are skipped (`known`)
    and the number per call is capped; the SEC allows 10 requests a second, this uses about 6."""

    name = "sec"

    def trades(
        self,
        symbol: str,
        since: datetime,
        until: datetime,
        known: Iterable[str] = (),
        max_filings: int = 40,
    ) -> list[InsiderTrade]:
        cik = self.cik(symbol)
        sub = get_json(SUBMISSIONS_URL.format(cik=cik), headers=self._headers())
        rec = sub.get("filings", {}).get("recent", {})
        seen = set(known)
        out: list[InsiderTrade] = []
        fetched = 0
        for i, form in enumerate(rec.get("form", [])):
            if form not in ("4", "4/A"):
                continue
            try:
                filed = rec["filingDate"][i]
                when = datetime.strptime(filed, "%Y-%m-%d").replace(tzinfo=UTC)
                acc, doc = rec["accessionNumber"][i], rec["primaryDocument"][i].split("/")[-1]
            except (KeyError, IndexError, ValueError):
                continue
            if not (since <= when < until) or acc in seen:
                continue
            if fetched >= max_filings:
                break
            fetched += 1
            time.sleep(0.15)
            base = f"{ARCHIVES}/{cik}/{acc.replace('-', '')}"
            try:
                xml = get_text(f"{base}/{doc}", headers=self._headers(), retries=1)
                out += parse_form4(xml, symbol, acc, filed, f"{base}/{acc}-index.htm")
            except ConnectorError:
                continue  # one unreadable filing must not hide the others
        return out
