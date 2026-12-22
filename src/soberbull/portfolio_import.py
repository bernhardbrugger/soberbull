"""Reading the positions out of a broker's export, so a portfolio is not typed in by hand.

Brokers export a table (a CSV, or something that pastes like one) with a column for the symbol, one
for the number of shares and often one for the average price paid. The columns are named in many
ways and in several languages, the separator may be a comma, a semicolon or a tab, and the numbers
may use a decimal comma. This module finds the table, recognises the columns by their names,
reads the numbers either way, merges a symbol that appears twice, and says what it did not take
and why, so that the person sees exactly what would be imported before anything is written.

It reads text and returns data. It writes nothing and knows nothing of the profile: the page shows
the result and asks first. A currency column is read when there is one (a position keeps it only
when it differs from what the symbol's exchange suggests). A row with an ISIN or a name but no
ticker is not dropped: it comes back as a row that still needs its ticker, with what the file
said about it, so the page can send the person to the search with the numbers attached.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from . import fx
from .profile import SYMBOL

MAX_CHARS = 500_000
MAX_POSITIONS = 100
HEADER_SCAN_LINES = 20  # a broker may put a few lines before the table

# Column names, lower case with everything but letters and digits removed.
SYMBOL_NAMES = {
    "symbol", "ticker", "tickersymbol", "instrument", "kuerzel", "kürzel", "symbole",
    "symbolisin", "tickerkuerzel", "wertpapierkuerzel",
}  # fmt: skip
SHARES_NAMES = {
    "shares", "quantity", "qty", "position", "positions", "nosofshares", "noofshares",
    "numberofshares", "units", "anzahl", "stueck", "stück", "menge", "bestand", "holdings",
    "sharesheld",
}  # fmt: skip
COST_NAMES = {  # the average price paid for one share
    "averagecost", "avgcost", "averageprice", "avgprice", "costbasispershare",
    "costbasisprice", "averagecostbasis", "avgcostbasis", "pricepaid", "buyprice",
    "purchaseprice", "entryprice", "costpershare", "averageopenprice", "avgentryprice",
    "costprice", "unitcost", "einstandskurs", "einstandspreis", "kaufkurs", "durchschnittskurs",
    "averagebuyprice", "avgbuyprice",
}  # fmt: skip
TOTAL_COST_NAMES = {  # what was paid in all for the position
    "costbasis", "costbasistotal", "totalcost", "bookcost", "investedamount", "invested",
    "kostenbasis", "einstandswert", "gesamtkosten", "totalcostbasis", "cost",
}  # fmt: skip
ISIN_NAMES = {"isin"}
NAME_NAMES = {
    "name", "bezeichnung", "produkt", "product", "wertpapier", "wertpapiername", "description",
    "beschreibung", "security", "securityname", "titel", "instrumentname",
}  # fmt: skip
CURRENCY_NAMES = {
    "currency", "waehrung", "währung", "kurswaehrung", "kurswährung", "ccy", "curr",
    "handelswaehrung", "handelswährung", "currencyprimary",
}  # fmt: skip
CASH_WORDS = {"cash", "usd", "eur", "gbp", "chf", "jpy", "cad", "aud", "total", "totals", "gesamt"}
COINS = {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "LTC", "BNB", "DOT", "AVAX", "LINK", "MATIC"}
ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


@dataclass
class Position:
    symbol: str
    shares: float
    cost: float | None = None  # the average price paid for one share
    currency: str | None = None  # only when the file's currency differs from the symbol's usual
    lines: list[int] = field(default_factory=list)  # where in the text it came from
    notes: list[str] = field(default_factory=list)


@dataclass
class Pending:
    """A row without a ticker: the file gave an ISIN and/or a name. It is looked up by hand."""

    line: int
    name: str
    isin: str
    shares: float
    cost: float | None = None
    currency: str | None = None  # a supported currency, as the file said it

    @property
    def query(self) -> str:
        """What to type into the search: the name when there is one, else the ISIN."""
        return self.name or self.isin


@dataclass
class Skipped:
    line: int
    text: str
    reason: str


@dataclass
class Preview:
    positions: list[Position] = field(default_factory=list)
    pending: list[Pending] = field(default_factory=list)  # rows that still need a ticker
    skipped: list[Skipped] = field(default_factory=list)
    columns: dict[str, str] = field(default_factory=dict)  # what was found: role -> header text
    warnings: list[str] = field(default_factory=list)
    problem: str = ""  # why nothing could be read at all


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]", "", name.lower())


def number(text: str) -> float | None:
    """`1,234.56`, `1.234,56`, `12,5`, `$ 1 234,5`, `(5)` -> a float; None when it is not one.
    With both a comma and a dot the last one is the decimal mark; a lone comma is a decimal mark
    unless it groups thousands (`1,234`); a lone dot is always a decimal mark."""
    s = re.sub(r"[^\d,.\-()+]", "", str(text or "").replace("−", "-"))
    if not s or not re.search(r"\d", s):
        return None
    negative = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("()+-")
    if "," in s and "." in s:
        s = (
            s.replace(",", "")
            if s.rfind(".") > s.rfind(",")
            else s.replace(".", "").replace(",", ".")
        )
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    try:
        value = float(s)
    except ValueError:
        return None
    return -value if negative else value


def _delimiter(lines: list[str]) -> str:
    best, score = ",", 0
    for d in (",", ";", "\t", "|"):
        counts = [ln.count(d) for ln in lines[: HEADER_SCAN_LINES + 10] if ln.strip()]
        if counts and min(counts) >= 1 and sum(counts) > score:
            best, score = d, sum(counts)
    return best


def _roles(header: list[str]) -> dict[str, int]:
    """Which column plays which role, by name; the first match of each role wins."""
    found: dict[str, int] = {}
    for i, name in enumerate(header):
        k = _key(name)
        for role, names in (
            ("symbol", SYMBOL_NAMES),
            ("isin", ISIN_NAMES),
            ("name", NAME_NAMES),
            ("currency", CURRENCY_NAMES),
            ("shares", SHARES_NAMES),
            ("cost", COST_NAMES),
            ("total", TOTAL_COST_NAMES),
        ):
            if k in names and role not in found:
                found[role] = i
                break
    return found


def _clean_symbol(raw: str) -> tuple[str | None, str]:
    """The ticker in a cell, or why it is not one."""
    text = str(raw or "").strip().strip('"').upper()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None, "no symbol"
    if _key(text) in CASH_WORDS or text.startswith(("CASH", "TOTAL", "GESAMT")):
        return None, "a cash or total line, not a position"
    if ISIN.match(text.replace(" ", "")):
        return None, "an ISIN, not a ticker: look up its ticker and add it by hand"
    if not SYMBOL.match(text):  # a cell with spaces is a name ("APPLE INC"), never a ticker
        return None, "not a ticker symbol"
    return text, ""


def _isin(raw: str) -> str:
    text = re.sub(r"\s+", "", str(raw or "")).upper()
    return text if ISIN.match(text) else ""


def _is_cash(name: str) -> bool:
    return bool(name) and (_key(name) in CASH_WORDS or name.upper().startswith(("CASH ", "GESAMT")))


def _currency(raw: str) -> str | None:
    """A currency soberbull can convert, from a cell (`GBp` and `GBX` are pence), else None."""
    text = raw.strip()
    if text == "GBp":
        return "GBX"
    return text.upper() if text.upper() in fx.CHOICES else None


def parse(text: str) -> Preview:
    """Read a broker's export. Never raises: a text that cannot be read says why in `problem`."""
    out = Preview()
    text = (text or "").replace("﻿", "")
    if not text.strip():
        out.problem = "Nothing to read: paste the export or choose the file."
        return out
    if len(text) > MAX_CHARS:
        out.problem = f"That is too much text for a positions list (over {MAX_CHARS:,} characters)."
        return out
    lines = text.splitlines()
    delim = _delimiter(lines)
    rows = list(csv.reader(io.StringIO("\n".join(lines)), delimiter=delim))
    header_at, roles = None, {}
    for i, row in enumerate(rows[:HEADER_SCAN_LINES]):
        r = _roles(row)
        if "shares" in r and r.keys() & {"symbol", "isin", "name"}:
            header_at, roles = i, r
            break
    if header_at is None:
        out.problem = (
            "No table found: the first lines need a column named like Symbol (or Ticker, ISIN, "
            "Name) and one named like Quantity (or Shares, Anzahl). Paste the whole export, "
            "header line included."
        )
        return out
    header = rows[header_at]
    out.columns = {role: header[i].strip() for role, i in roles.items()}
    merged: dict[str, Position] = {}
    unknown: set[str] = set()
    for n, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        if not any(c.strip() for c in row):
            continue
        shown = delim.join(c.strip() for c in row)[:90]
        if len(row) <= max(roles.values()):
            out.skipped.append(Skipped(n, shown, "a short line (not part of the table)"))
            continue
        cells = {role: row[i].strip() for role, i in roles.items()}
        symbol, why = _clean_symbol(cells.get("symbol", ""))
        isin = _isin(cells.get("isin", "")) or _isin(cells.get("symbol", ""))
        name = re.sub(r"\s+", " ", cells.get("name", ""))
        if symbol is None:
            if why.startswith("a cash") or _is_cash(name):
                out.skipped.append(Skipped(n, shown, "a cash or total line, not a position"))
                continue
            if not (isin or name):
                if why != "no symbol":
                    out.skipped.append(Skipped(n, shown, why))
                continue
        shares = number(cells["shares"])
        if shares is None:
            out.skipped.append(Skipped(n, shown, "no number of shares"))
            continue
        if shares <= 0:
            out.skipped.append(Skipped(n, shown, "zero or short: only long positions are read"))
            continue
        cost = number(cells["cost"]) if "cost" in roles else None
        note = ""
        if (cost is None or cost <= 0) and "total" in roles:
            total = number(cells["total"])
            if total and total > 0:
                cost, note = total / shares, "average price worked out from the total cost"
        if cost is not None and cost <= 0:
            cost = None
        quoted = _currency(cells.get("currency", ""))
        if cells.get("currency") and quoted is None:
            unknown.add(cells["currency"].upper()[:8])
        if symbol is None:  # no ticker in the row: keep what the file said, to look it up
            out.pending.append(Pending(n, name, isin, shares, cost, quoted))
            continue
        pos = merged.get(symbol)
        if pos is None:
            usual = fx.guess(symbol)
            keep = quoted if quoted and quoted != usual else None
            merged[symbol] = Position(symbol, shares, cost, keep, [n], [note] if note else [])
        elif quoted and quoted != (pos.currency or fx.guess(symbol)):
            why = f"{symbol} again, but in {quoted}: not merged with the other line"
            out.skipped.append(Skipped(n, shown, why))
        else:  # the same symbol twice (two lots, two accounts): shares add, cost is weighted
            had = pos.shares * pos.cost if pos.cost else None
            add = shares * cost if cost else None
            pos.cost = (had + add) / (pos.shares + shares) if had and add else pos.cost or cost
            pos.shares += shares
            pos.lines.append(n)
            pos.notes.append("lines merged: shares added, average price weighted")
    out.positions = list(merged.values())[:MAX_POSITIONS]
    if len(merged) > MAX_POSITIONS:
        out.warnings.append(f"Only the first {MAX_POSITIONS} positions are taken.")
    if not out.positions and not out.pending:
        out.problem = "The table was found, but no row held a symbol with a number of shares."
    if unknown:
        out.warnings.append(
            f"Currency not known to soberbull: {', '.join(sorted(unknown))}. Those rows use the "
            "currency their symbol usually has; change it on the Portfolio page afterwards."
        )
    if "cost" not in roles and "total" not in roles and out.positions:
        out.warnings.append(
            "No column for the price you paid was found: the positions come without a cost, so "
            "there is no gain against cost until you add one."
        )
    coins = sorted(p.symbol for p in out.positions if p.symbol in COINS)
    if coins:
        out.warnings.append(
            f"{', '.join(coins)} look like coins: soberbull reads crypto as Binance pairs "
            "(BTCUSDT, ETHUSDT). Rename them in the file if you hold coins."
        )
    return out
