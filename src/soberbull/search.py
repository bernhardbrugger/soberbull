"""Find a stock by a name or part of a ticker: which of your symbols, which US-listed companies
and which worldwide matches fit a search text, best first. Pure ranking; the sources are fetched
by the caller (the SEC list is free, the worldwide lookup spends one request).

A hit is only a name matched to a symbol. It says nothing about the company and is not a
recommendation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import profile as profile_mod

LIMIT = 10  # hits shown per source
WORDS = re.compile(r"[a-z0-9]+")
LEGAL = {"AG", "SE", "NV", "SA", "PLC", "LLC", "LP", "ADR", "ETF", "ASA", "AB", "BV", "KG", "USA"}


@dataclass(frozen=True)
class Hit:
    symbol: str
    name: str = ""
    origin: str = "sec"  # "desk" (your profile), "sec" (US-listed) or "world" (Alpha Vantage)
    note: str = ""  # for your own symbols: "10 shares" or "watchlist tech"
    kind: str = ""  # worldwide hits: Equity, ETF
    region: str = ""
    currency: str = ""

    @property
    def mine(self) -> bool:
        return self.origin == "desk"


def tidy(name: str) -> str:
    """The SEC writes names in capitals (`MICRON TECHNOLOGY INC`); show them as words."""
    if not name.isupper():
        return name
    title = re.sub(r"&(\w)", lambda m: "&" + m.group(1).upper(), name.title())
    return " ".join(w.upper() if w.upper() in LEGAL else w for w in title.split())


def words(text: str) -> list[str]:
    return WORDS.findall(text.lower())


def score(query: str, symbol: str, name: str = "") -> int:
    """How well a search text fits a symbol and its name; 0 means not at all. A whole ticker beats
    a ticker start, which beats the start of a name, then of one of its words, then any part."""
    q = " ".join(words(query))
    if not q:
        return 0
    sym = symbol.lower()
    if sym == q or sym.replace(".", "") == q.replace(" ", ""):
        return 100
    if sym.startswith(q):
        return 80
    label = " ".join(words(name))
    if label:
        if label == q:
            return 95
        if label.startswith(q):
            return 70
        if any(w.startswith(q) for w in label.split()):
            return 55
        if all(t in label for t in q.split()):
            return 40
        if q in label:
            return 30
    return 25 if len(q) >= 2 and q in sym else 0


def ranked(query: str, rows: list[tuple[str, str]], limit: int = LIMIT) -> list[tuple[str, str]]:
    """The (symbol, name) rows that fit the search text, best first, at most `limit`."""
    scored = [(score(query, s, n), s, n) for s, n in rows]
    scored = [row for row in scored if row[0] > 0]
    scored.sort(key=lambda row: (-row[0], len(row[2]) or 999, row[1]))
    return [(s, n) for _, s, n in scored[:limit]]


def mine(prof: profile_mod.Profile) -> dict[str, str]:
    """Every symbol of your profile with a short note on why it is there."""
    out: dict[str, str] = {}
    for sym, pos in prof.portfolio.positions.items():
        out[sym] = f"{pos.shares:g} shares"
    for list_name, members in prof.watchlists.items():
        for sym in members:
            out.setdefault(sym, f"watchlist {list_name}")
    for sym in prof.symbols:
        out.setdefault(sym, "in your profile")
    return out


def desk_hits(query: str, own: dict[str, str], names: dict[str, str]) -> list[Hit]:
    """Your own symbols that fit. `names` gives what is known of a company's name."""
    rows = [(sym, names.get(sym, "")) for sym in own]
    return [Hit(s, n, "desk", own[s]) for s, n in ranked(query, rows)]


def company_hits(query: str, companies: list[tuple[str, str]], skip: set[str]) -> list[Hit]:
    """US-listed companies (the SEC list) that fit and are not already among your own."""
    rows = [(s, tidy(n)) for s, n in companies if s not in skip]
    return [Hit(s, n, "sec") for s, n in ranked(query, rows)]


def world_hits(matches: list[dict], skip: set[str]) -> list[Hit]:
    """Alpha Vantage's matches in its own order (it ranks them), without those shown above."""
    return [
        Hit(
            m["symbol"], m["name"], "world", kind=m["kind"], region=m["region"],
            currency=m["currency"],
        )
        for m in matches
        if m["symbol"] not in skip
    ][:LIMIT]  # fmt: skip
