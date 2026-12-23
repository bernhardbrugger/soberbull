"""What matters now: at most three facts about what you follow, picked by fixed rules, and where
every stock's last day sits against its own usual day.

The digest already holds everything notable. A person with ten seconds wants the few things that
come first *for them*: a tripwire they wrote, a stock they hold that left its usual range, a date
that is days away. The order is a plain table (`RANK`) plus the share of the portfolio, so the same
data always give the same answer; no model, no score to tune, and nothing here is a signal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from .glance import Ahead, Watch, _strip, when_words
from .readable import signed

LIMIT = 3
RANK = {"tripwire": 100, "move": 80, "insider": 60, "filing": 50, "review": 45}
OTHER, NEAR = 30, 40
WEIGHT_BONUS = 15  # a stock that is all of the portfolio moves up by this much
NEAR_GAP = 0.10  # a tripwire this close to the price is worth a mention
LATER_DAYS = 7
DETAILS = 3  # what else is said about one fact
SWINGS = 12  # stocks on the scale; the calmest beyond that are only counted


@dataclass
class Fact:
    kind: str  # a key of RANK, or "near", "date"
    title: str
    detail: str = ""
    symbol: str = ""
    ret: float | None = None
    link: str = ""
    action: str = ""
    urgent: bool = False
    score: float = 0.0


@dataclass
class Swing:
    symbol: str
    times: float  # the last day's move in usual days of this stock (signed)
    ret: float

    @property
    def words(self) -> str:
        way = "rose" if self.ret > 0 else "fell" if self.ret < 0 else "did not move"
        size = f" {abs(self.ret) * 100:.1f}%" if self.ret else ""
        return f"{self.symbol} {way}{size}, {abs(self.times):.1f} times its usual day"


@dataclass
class Pulse:
    facts: list[Fact] = field(default_factory=list)
    more: int = 0  # facts of the same kinds that did not fit
    swings: list[Swing] = field(default_factory=list)
    calmer: int = 0  # stocks left off the scale because the others moved more
    followed: int = 0


def _action(kind: str, symbol: str, why: bool) -> tuple[str, str]:
    if why:
        return f"/explore?symbol={symbol}&run=1#result", "Why did it move?"
    if kind in ("tripwire", "review"):
        return "/journal", "Open the journal"
    return f"/s/{symbol}", f"Open {symbol}"


def _stock_facts(rows: dict[str, dict], items: list[dict], weights: dict[str, float]) -> list[Fact]:
    """One fact per stock: its first item by RANK is the title, the others follow in the detail.
    A stock with nothing that needs a look can still be named by what is good to know."""
    found: dict[str, list[dict]] = {}
    for i in items:
        if i["symbol"] and (i["tier"] == "attention" or i["tier"] == "info" and i["kind"] in RANK):
            found.setdefault(i["symbol"], []).append(i)
    out = []
    for sym, every in found.items():
        urgent = [i for i in every if i["tier"] == "attention"]
        mine = sorted(urgent or every, key=lambda i: -RANK.get(i["kind"], OTHER))
        top = mine[0]["kind"]
        phrases = list(dict.fromkeys(_strip(sym, i["short"]) for i in mine))
        row = rows.get(sym, {})
        z = row.get("z")
        # the move itself is the figure on the card, so the words say how unusual it was
        parts = [
            f"{abs(z):.1f} times its usual day" if i["kind"] == "move" and z is not None else p
            for i, p in ((i, _strip(sym, i["short"])) for i in mine)
            if p != phrases[0] or i["kind"] == "move"
        ]
        link, action = _action(top, sym, any(i.get("why") for i in mine))
        score = RANK.get(top, OTHER) + WEIGHT_BONUS * weights.get(sym, 0.0)
        out.append(
            Fact(
                kind=top,
                title=phrases[0],
                detail=" · ".join(list(dict.fromkeys(parts))[:DETAILS]),
                symbol=sym,
                ret=row.get("ret1"),
                link=link,
                action=action,
                urgent=bool(urgent),
                score=score if urgent else score / 10,
            )
        )
    return out


def _near_facts(near: list[Watch], taken: set[str]) -> list[Fact]:
    out = []
    for w in near:
        if w.gap <= NEAR_GAP and w.symbol not in taken:
            taken.add(w.symbol)
            text = _strip(w.symbol, w.text)
            out.append(
                Fact("near", "Close to your tripwire", text, w.symbol, None,
                     "/journal", "Open the journal", score=NEAR)
            )  # fmt: skip
    return out


def _date_fact(ahead: list[Ahead], today: date) -> Fact | None:
    """The next dates of this week as one fact: the first is the title, the others follow."""
    due = [a for a in ahead if a.kind != "run" and (a.when - today).days <= LATER_DAYS]
    if not due:
        return None

    def words(a: Ahead) -> str:
        return a.text + (" (estimate)" if a.estimated else "")

    first, rest = due[0], due[1 : 1 + DETAILS - 1]
    when = when_words(first.when, today)
    return Fact(
        "date",
        f"{when[:1].upper()}{when[1:]}: {words(first)}",
        " · ".join(f"{when_words(a.when, today)}: {words(a)}" for a in rest),
        link=first.link or "#w-coming_up",
        action="Open" if first.link else "All dates",
    )


def build(
    rows: list[dict],
    items: list[dict],
    near: list[Watch],
    ahead: list[Ahead],
    today: date,
    weights: dict[str, float] | None = None,
) -> Pulse:
    """The facts and the scale. `rows` and `items` come from the digest, `weights` is each held
    symbol's share of the invested value."""
    by_symbol = {r["symbol"]: r for r in rows}
    stocks = _stock_facts(by_symbol, items, weights or {})
    stocks += _near_facts(near, {f.symbol for f in stocks})
    stocks.sort(key=lambda f: -f.score)
    coming = _date_fact(ahead, today)
    # a date this week keeps the last place, so the row says what happened and what is next
    shown = stocks[: LIMIT - 1 if coming else LIMIT]
    facts = [*shown, coming] if coming else shown
    measured = [Swing(r["symbol"], r["z"], r["ret1"]) for r in rows if r.get("z") is not None]
    measured.sort(key=lambda s: -abs(s.times))
    scale = sorted(measured[:SWINGS], key=lambda s: s.times)
    return Pulse(
        facts=facts,
        more=len(stocks) - len(shown),
        swings=scale,
        calmer=len(measured) - len(scale),
        followed=len(rows),
    )


def lines(p: Pulse) -> list[str]:
    """The facts as plain text, for the command line."""
    out = []
    for f in p.facts:
        move = f" {signed(f.ret * 100, 1)}%" if f.ret is not None else ""
        head = f"{f.symbol}{move}: {f.title}" if f.symbol else f.title
        out.append(head + (f" ({f.detail})" if f.detail else ""))
    return out
