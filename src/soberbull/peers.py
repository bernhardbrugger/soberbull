"""Similar companies: who else is in the industry, and which of them make sensible peers.

Peers tell a move of the whole group from a move of one stock ("What fits the move"). This module
turns the SEC's industry list into a short proposal: companies whose prices you already collect
first (they cost no request), then those of a similar size, each with how closely the two moved
together as far as prices are stored. It proposes; you choose, and only then is it written.
A shared industry code is a rough label, not proof that two companies are alike.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from . import collector, readable, search
from . import profile as profile_mod
from .connectors.industry import Industry
from .store import Store

SHOWN = 10
PICKED = 3  # ticked in advance; a median of three is not decided by a single company
WINDOW, ENOUGH = 120, 30  # days compared; fewer than ENOUGH say nothing


@dataclass
class Candidate:
    symbol: str
    name: str = ""
    collected: bool = False  # its prices are fetched already, so it costs no extra request
    picked: bool = False
    together: float | None = None  # correlation of daily moves, where both have stored prices
    days: int = 0


@dataclass
class Suggestion:
    symbol: str
    provider: str
    industry: str = ""  # "Semiconductors (SIC 3674)"
    listed: int = 0  # how many other listed companies share it
    complete: bool = True
    candidates: list[Candidate] = field(default_factory=list)
    current: tuple[str, ...] = ()
    planned: int = 0  # price requests of one collection at this provider, as it is now
    budget: int | None = None  # the most requests a day you allow there


def _together(store: Store | None, provider: str, one: str, two: str) -> tuple[float | None, int]:
    """How closely two stocks moved together: the correlation of their daily moves."""
    if store is None:
        return None, 0
    moves = [store.bars_as_of(provider, s)["close"].pct_change().dropna() for s in (one, two)]
    both = pd.concat(moves, axis=1, join="inner").tail(WINDOW)
    if len(both) < ENOUGH:
        return None, len(both)
    value = float(both.iloc[:, 0].corr(both.iloc[:, 1]))
    return (value if math.isfinite(value) else None), len(both)


def suggest(
    store: Store | None, prof: profile_mod.Profile, symbol: str, industry: Industry | None = None
) -> Suggestion:
    """The peers a symbol has now and, with the SEC's answer, the ones it could have."""
    r = profile_mod.resolve(prof, symbol)
    prices = [
        t.key for t in collector.plan(prof, what=("prices",)) if t.source == r.provider
    ]  # fmt: skip
    out = Suggestion(
        r.symbol,
        r.provider,
        current=tuple(r.peers),
        planned=len(prices),
        budget=prof.collect.budgets.get(r.provider),
    )
    names: dict[str, str] = dict.fromkeys(r.peers, "")
    if industry is not None:
        out.industry = f"{industry.name} (SIC {industry.code})"
        out.listed, out.complete = len(industry.members), industry.complete

        def order(m) -> tuple[bool, float]:
            return m.symbol not in prices, abs(math.log(m.rank / max(industry.rank, 1)))

        members = sorted(industry.members, key=order)
        names.update({m.symbol: search.tidy(m.name) for m in members if m.symbol in names})
        for m in members[:SHOWN]:
            names.setdefault(m.symbol, search.tidy(m.name))
    picked = r.peers or tuple(names)[:PICKED]
    for sym, name in names.items():
        value, days = _together(store, r.provider, r.symbol, sym)
        out.candidates.append(Candidate(sym, name, sym in prices, sym in picked, value, days))
    return out


# ── words ─────────────────────────────────────────────────────────────────────────────────────


def facts(c: Candidate) -> str:
    parts = ["prices already collected" if c.collected else "adds 1 price request"]
    if c.together is not None:
        value = readable.signed(c.together, 2).lstrip("+")
        parts.append(f"moved together {value} of 1 over {c.days} days")
    return ", ".join(parts)


def cost_words(s: Suggestion) -> str:
    """What more peers mean for the provider's daily limit."""
    who = readable.source_name(s.provider)
    now = f"One collection asks {who} for {s.planned} price{'s' if s.planned != 1 else ''} now"
    if s.budget is None:
        return f"{now}."
    return (
        f"{now}; your limit there is {s.budget} requests a day, news included. Your own stocks "
        "are fetched first, peers last."
    )


def origin_words(s: Suggestion) -> str:
    cut = "" if s.complete else " The industry is very large, so its list was cut."
    return (
        f"The SEC files {s.symbol} under {s.industry}, with {s.listed} other listed "
        f"compan{'y' if s.listed == 1 else 'ies'}.{cut} Shown first: those you already collect, "
        "then similar size (from the order of the SEC's ticker list, a rough guide)."
    )


def text(s: Suggestion) -> str:
    """The proposal as plain text, for the terminal."""
    now = ", ".join(s.current) if s.current else "none set"
    lines = [f"Similar companies of {s.symbol}: {now}"]
    if s.industry:
        lines += ["", origin_words(s), ""]
        for c in s.candidates:
            lines.append(f"  {'*' if c.picked else ' '} {c.symbol:<8} {c.name[:34]:<34} {facts(c)}")
        chosen = ",".join(c.symbol for c in s.candidates if c.picked)
        if chosen and not s.current:
            lines += ["", f"To use the marked ones: soberbull peers {s.symbol} --set {chosen}"]
    return "\n".join([*lines, "", cost_words(s)])
