"""Who else is in it: what people said and members of Congress traded in your stocks, and
whether such voices have been worth listening to.

Every voice is measured the same way: from the first close after the day the public could know it,
over 20 trading days, against the stock's benchmark. So nobody is credited for a move that came
before you could have acted. Only stocks whose prices you store can be measured, which is a part
of what these people said, not their whole record. Reads the store, makes no request. A
description of the past, not a forecast and not advice."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from math import comb

import pandas as pd

from . import hypotheses
from . import profile as profile_mod
from .hypotheses import pct
from .readable import source_name
from .store import Store

HORIZON = 20  # trading days, about a month
RECENT_DAYS = 90
MIN_SCORED = 20  # finished calls before a record says more than "too early"
MAX_LUCK = 0.05
NEW_NAMES = 6

NOTE = "What other people said or did. Not a forecast and not advice."
WEIGHTS = {
    "position": "says they own or trade it",
    "watchlist": "is considering it",
    "mention": "an opinion",
}


@dataclass(frozen=True)
class Call:
    """One voice and, once its days are over, what the price did."""

    source: str
    symbol: str
    who: str
    place: str
    lean: str
    day: str
    acted: str = ""
    weight: str = ""
    text: str = ""
    against: str = ""
    title: str = ""
    url: str = ""
    market: str = ""
    move: float | None = None  # beyond the market since the first close after `day`
    gone: int = 0  # trading days behind `move`, at most HORIZON

    @property
    def done(self) -> bool:
        return self.move is not None and self.gone >= HORIZON

    @property
    def right(self) -> bool | None:
        if not self.done or self.lean == "none" or self.move is None:
            return None
        return self.move > 0 if self.lean == "up" else self.move < 0

    @property
    def group(self) -> str:
        """Whose record this counts for."""
        if self.source != "capitol-street-bets":
            return self.place
        return "Congress, purchases" if self.lean == "up" else "Congress, sales"


@dataclass(frozen=True)
class Record:
    """How the finished calls of one show, or of Congress, turned out."""

    name: str
    done: int
    right: int
    running: int
    tries: int = 1  # how many records are shown side by side

    @property
    def luck(self) -> float:
        """How often a coin does at least as well, corrected for the records looked at."""
        ways = sum(comb(self.done, k) for k in range(self.right, self.done + 1))
        return min(1.0, ways / 2**self.done * self.tries)


@dataclass
class Stock:
    symbol: str
    held: bool
    calls: list[Call] = field(default_factory=list)  # newest first

    @property
    def leans(self) -> Counter[str]:
        """People, not calls: somebody who sold five times is one person."""
        return Counter(lean for _, lean in {(c.who, c.lean) for c in self.calls})


@dataclass(frozen=True)
class Name:
    """A stock others spoke about that you do not follow."""

    symbol: str
    up: int
    down: int
    who: tuple[str, ...]


@dataclass
class Voices:
    sources: tuple[str, ...] = ()  # switched on in the profile
    stored: int = 0
    stocks: list[Stock] = field(default_factory=list)
    names: list[Name] = field(default_factory=list)
    records: list[Record] = field(default_factory=list)


def _measured(row: dict, p: hypotheses.Prices | None) -> Call:
    call = Call(**{k: row[k] for k in Call.__dataclass_fields__ if k in row})
    if p is None:
        return call
    both = p.close.to_frame("own")
    if p.market is not None:
        both = both.join(p.market.rename("market"), how="inner")
    both = both.dropna()
    both = both[both.index > pd.Timestamp(row["day"]) + timedelta(hours=23, minutes=59)]
    market = p.market_name if p.market is not None else ""
    if len(both) < 2:
        return replace(call, market=market)
    gone = min(len(both) - 1, HORIZON)
    change = both.iloc[gone] / both.iloc[0] - 1
    move = float(change["own"] - (change["market"] if p.market is not None else 0.0))
    return replace(call, market=market, move=move, gone=gone)


def _once(calls: Iterable[Call]) -> list[Call]:
    """One call per person, stock, direction and day: ten trades of one report are one decision."""
    seen: dict[tuple, Call] = {}
    for c in calls:
        seen.setdefault((c.source, c.place, c.who, c.symbol, c.lean, c.day), c)
    return list(seen.values())


def records(calls: list[Call]) -> list[Record]:
    """One record per show and for what Congress bought and sold, most calls first."""
    groups: dict[str, list[Call]] = {}
    for c in _once(calls):
        if c.lean != "none" and (c.move is not None or c.market):
            groups.setdefault(c.group, []).append(c)
    judged = sum(1 for found in groups.values() if any(c.done for c in found))
    out = []
    for name, found in groups.items():
        over = [c for c in found if c.done]
        out.append(
            Record(
                name, len(over), sum(bool(c.right) for c in over), len(found) - len(over),
                max(judged, 1),
            )
        )  # fmt: skip
    return sorted(out, key=lambda r: (-r.done, -r.running, r.name))


def _names(rows: list[dict], known: set[str]) -> list[Name]:
    by: dict[str, dict[str, set[str]]] = {}
    for r in rows:
        if r["symbol"] not in known and r["lean"] != "none":
            by.setdefault(r["symbol"], {"up": set(), "down": set()})[r["lean"]].add(r["who"])
    out = [
        Name(sym, len(v["up"]), len(v["down"]), tuple(sorted(v["up"] | v["down"])))
        for sym, v in by.items()
    ]
    out = [n for n in out if len(n.who) > 1]  # one person alone is not worth a line
    return sorted(out, key=lambda n: (-len(n.who), n.symbol))[:NEW_NAMES]


def build(
    store: Store,
    prof: profile_mod.Profile,
    now: datetime | None = None,
    symbol: str | None = None,
) -> Voices:
    """The voices of the last 90 days on your stocks (or on `symbol`), and every record."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    rows = store.voices()
    held = {s.upper() for s in prof.portfolio.positions}
    mine = hypotheses.symbols(prof)
    out = Voices(prof.collect.voices, len(rows))
    wanted = {r["symbol"] for r in rows} & {*mine, *([symbol.upper()] if symbol else [])}
    prices = {s: hypotheses.prices(store, prof, s, now) for s in wanted}
    calls = [_measured(r, prices[r["symbol"]]) for r in rows if r["symbol"] in wanted]
    out.records = records(calls)
    since = f"{now - timedelta(days=RECENT_DAYS):%Y-%m-%d}"
    stocks: dict[str, Stock] = {}
    for c in _once(calls):
        if c.day >= since and (symbol is None or c.symbol == symbol.upper()):
            stocks.setdefault(c.symbol, Stock(c.symbol, c.symbol in held)).calls.append(c)
    out.stocks = sorted(
        stocks.values(), key=lambda s: (s.held, s.calls[0].day, len(s.calls)), reverse=True
    )
    if symbol is None:
        out.names = _names([r for r in rows if r["day"] >= since], set(mine))
    return out


# ── in words ──────────────────────────────────────────────────────────────────────────────────


def did_words(c: Call) -> str:
    """What the person did or thinks: `sold $1K–$15K`, `expects a rise`."""
    if c.source == "capitol-street-bets":
        verb = "bought" if c.lean == "up" else "sold"
        return f"{verb} {c.weight}".strip()
    return {"up": "expects a rise", "down": "expects a fall"}.get(c.lean, "takes no side")


def since_words(c: Call) -> str:
    """What the price did since the public could know."""
    if c.move is None:
        return "too new to measure" if c.market else "no prices stored to measure it"
    days = "1 day" if c.gone == 1 else f"{c.gone} days"
    beyond = f" beyond {c.market}" if c.market else ""
    return f"{pct(c.move)}{beyond} in {days}"


def stock_words(s: Stock) -> str:
    """How many people are on which side. Trades and opinions are both counted, and named."""
    traded = {(c.who, c.lean) for c in s.calls if c.source == "capitol-street-bets"}
    said = {(c.who, c.lean) for c in s.calls if c.source != "capitol-street-bets"}
    parts = []
    for people, up, down, none in (
        (said, "expects a rise|expect a rise", "expects a fall|expect a fall",
         "takes no side|take no side"),
        (traded, "bought|bought", "sold|sold", ""),
    ):  # fmt: skip
        for lean, words in (("up", up), ("down", down), ("none", none)):
            n = sum(1 for _, x in people if x == lean)
            if n:
                parts.append(f"{n} {words.split('|')[0 if n == 1 else 1]}")
    return ", ".join(parts)


def name_words(n: Name) -> str:
    parts = [
        f"{count} {words}"
        for count, words in ((n.up, "bought or like it"), (n.down, "sold or doubt it"))
        if count
    ]
    return ", ".join(parts)


def record_words(r: Record) -> str:
    if not r.done:
        return f"{r.running} running, none is {HORIZON} trading days old yet."
    base = f"{r.right} of {r.done} right"
    if r.done < MIN_SCORED:
        return f"{base}. Too early: it takes {MIN_SCORED} to say more."
    if r.right * 2 > r.done and r.luck <= MAX_LUCK:
        return f"{base}, more than a coin explains."
    return f"{base}, no better than a coin."


def headline(v: Voices) -> str:
    if not v.stocks:
        return f"Nobody spoke about or traded your stocks in the last {RECENT_DAYS} days."
    names = [s.symbol for s in v.stocks]
    shown = ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")
    n = len(names)
    return (
        f"{n} of your stocks came up in the last {RECENT_DAYS} days: {shown}."
        if n > 1
        else f"One of your stocks came up in the last {RECENT_DAYS} days: {shown}."
    )


def lines(s: Stock, limit: int = 5) -> list[str]:
    out = [f"{s.symbol}: {stock_words(s)}"]
    for c in s.calls[:limit]:
        where = f" ({c.place})" if c.place and c.place != c.who else ""
        out.append(f"  {c.day} {c.who}{where} {did_words(c)}; since then {since_words(c)}")
        if c.text:
            out.append(f'    "{c.text}"')
        if c.against:
            out.append(f"    Against it: {c.against}")
    if len(s.calls) > limit:
        out.append(f"  and {len(s.calls) - limit} more")
    return out


def empty_words(v: Voices) -> str:
    """Why there is nothing, and the one next step; empty when there is something."""
    if v.stored:
        return ""
    if not v.sources:
        return (
            'No source is switched on. Add voices = ["capitol-street-bets"] under '
            "[collect] in your profile, or use the Voices page."
        )
    names = " and ".join(source_name(s) for s in v.sources)
    return f"Nothing from {names} is stored yet. Run a collection."


def text(v: Voices, symbol: str | None = None) -> str:
    empty = empty_words(v)
    if empty:
        return empty
    if symbol:
        out = [] if v.stocks else [
            f"Nobody spoke about or traded {symbol.upper()} in the last {RECENT_DAYS} days."
        ]  # fmt: skip
    else:
        out = [headline(v)]
    for s in v.stocks:
        out += ["", *lines(s)]
    if v.names:
        out += ["", "Named by several people, but not on your lists"]
        out += [f"  {n.symbol}: {name_words(n)}" for n in v.names]
    if v.records:
        out += ["", f"Have they been right? ({HORIZON} trading days, on stocks you store)"]
        out += [f"  {r.name}: {record_words(r)}" for r in v.records]
    return "\n".join([*out, "", NOTE]).strip()
