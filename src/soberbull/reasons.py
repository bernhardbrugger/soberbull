"""What fits a move: the evidence around one day's move, from the store only.

Three questions a person asks about a large move, in this order: was it unusual for this stock,
was it the market or its group or the stock alone, and what had been published by then? The answer
is a split (the part the benchmark accounts for and the rest), the peers of the same day and a
list of filings, headlines and insider reports, each with its time against the closing bell. It
never says "because": timing and co-movement are facts, a cause is not. Makes no request.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd

from . import morning, readable
from . import profile as profile_mod
from .analytics.returns import abnormal_return
from .move_report import day_move
from .readable import signed
from .store import Store

FILINGS = 3
HEADLINES = 3
UNUSUAL_Z, ORDINARY_Z = 2.0, 1.0
MOSTLY, PARTLY = 0.6, 0.25  # the share of the move the benchmark accounts for
VOLUME_DAYS = 20
INSIDER_LOOKBACK = 60  # days between a trade and a late report that are still looked through

BEFORE, AFTER, AROUND = "before the close", "after the close", "around that day"


@dataclass
class Evidence:
    kind: str  # "filing", "news" or "insider"
    text: str
    when: str  # "Mon 21 Dec, 13:05 UTC"
    timing: str  # BEFORE, AFTER or AROUND
    source: str = ""
    url: str = ""


@dataclass
class Reason:
    symbol: str
    day: str
    ret: float
    z: float | None = None
    verdict: str = ""
    market: float | None = None  # the part of the move its benchmark accounts for (a fraction)
    own: float | None = None  # what is left over
    market_name: str = ""
    market_ret: float | None = None
    beta: float | None = None
    peers: dict[str, float] = field(default_factory=dict)
    volume: float | None = None  # times its usual volume
    evidence: list[Evidence] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)


# ── the closing bell ──────────────────────────────────────────────────────────────────────────


def us_close(day: date) -> datetime:
    """16:00 in New York as UTC. Summer time runs from the second Sunday of March to the first
    Sunday of November (computed here: Windows ships no time zone data)."""

    def sunday(month: int, nth: int) -> date:
        first = date(day.year, month, 1)
        return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (nth - 1))

    summer = sunday(3, 2) <= day < sunday(11, 1)
    return datetime(day.year, day.month, day.day, 20 if summer else 21, tzinfo=UTC)


def _window(r: profile_mod.Resolved, prev: date, day: date) -> tuple[datetime, datetime, bool]:
    """(from, to, exact): what was published in between could be known when the day's price was
    made. Coins trade by UTC day; for exchanges outside the US the closing time is not known
    here, so the window is wide and nothing is called before or after the close."""
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    if r.provider == "binance":
        return midnight, midnight + timedelta(days=1), True
    if "." in r.symbol:
        start = datetime(prev.year, prev.month, prev.day, tzinfo=UTC)
        return start, midnight + timedelta(days=1), False
    return us_close(prev), us_close(day), True


def _moment(iso: str) -> datetime:
    at = datetime.fromisoformat(iso)
    return at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)


# ── the evidence ──────────────────────────────────────────────────────────────────────────────


def _closes(store: Store, provider: str, symbol: str) -> pd.Series:
    close = store.bars_as_of(provider, symbol)["close"]
    return close[close > 0]


def _published(
    store: Store, r: profile_mod.Resolved, start: datetime, end: datetime, exact: bool, now
) -> list[Evidence]:
    """Filings and headlines from the window on, those in time for the close first."""

    def timed(kind: str, text: str, item: dict, source: str) -> Evidence:
        at = _moment(item["published"])
        timing = AROUND if not exact else BEFORE if at <= end else AFTER
        when = f"{at:%a} {at.day} {at:%b}, {at:%H:%M} UTC"
        return Evidence(kind, text, when, timing, source, item.get("url") or "")

    since = start.isoformat(timespec="seconds")
    until = min(now, end + timedelta(days=2))
    out: list[Evidence] = []
    filings = [
        (i, readable.classify_filing(i["title"]))
        for i in store.items_for("filing", r.symbol, since, 50)
        if _moment(i["published"]) <= until
    ]
    for item, note in [f for f in filings if f[1].form != "Form 4"][:FILINGS]:
        form = f"{note.form} filing" if note.form else "Filing"
        out.append(timed("filing", f"{form}: {note.plain}", item, "SEC"))
    news = [
        i for i in store.items_for("news", r.symbol, since, 100)
        if _moment(i["published"]) <= until
        and morning.names_symbol(i["title"], r.symbol, r.query)
    ]  # fmt: skip
    # what was out before the close can matter for this move, so it is not crowded out by later news
    news.sort(key=lambda i: _moment(i["published"]) > end)
    for item in news[:HEADLINES]:
        out.append(timed("news", item["title"], item, item["publisher"] or item["source"] or ""))
    return sorted(out, key=lambda e: e.timing == AFTER)


def _insiders(store: Store, symbol: str, prev: date, day: date) -> list[Evidence]:
    """Open-market trades of insiders whose reports came out around the day. A report carries a
    date but no time here, so it is never called before or after the close."""
    since = (day - timedelta(days=INSIDER_LOOKBACK)).isoformat()
    rows = [
        t for t in store.insiders_for(symbol, since)
        if t["code"] in ("P", "S") and prev.isoformat() <= (t["filed"] or "") <= day.isoformat()
    ]  # fmt: skip
    out = []
    for code, verb in (("P", "bought"), ("S", "sold")):
        trades = [t for t in rows if t["code"] == code]
        if not trades:
            continue
        who = len({t["owner"] for t in trades})
        total = sum(t["value"] or 0 for t in trades)
        filed = date.fromisoformat(max(t["filed"] for t in trades))
        plan = " (all under a trading plan)" if all(t["planned"] for t in trades) else ""
        out.append(
            Evidence(
                "insider",
                f"{who} insider{'s' if who != 1 else ''} reported having {verb} "
                f"${total:,.0f} on the open market{plan}",
                f"{filed:%a} {filed.day} {filed:%b}",
                AROUND,
                "SEC Form 4",
                trades[0]["url"] or "",
            )
        )
    return out


# ── the verdict ───────────────────────────────────────────────────────────────────────────────


def moved_alike(r: Reason) -> bool:
    """Did its peers go the same way, by at least half as much?"""
    if not r.peers:
        return False
    mid = float(np.median(list(r.peers.values())))
    return mid * r.ret > 0 and abs(mid) >= 0.5 * abs(r.ret)


def _size_words(z: float | None) -> str:
    if z is None:
        return "There is too little history to say whether this is unusual."
    times = f"{abs(z):.1f} times its usual daily swing"
    if abs(z) < ORDINARY_Z:
        return f"An ordinary day ({times}): a move of this size needs no special reason."
    if abs(z) < UNUSUAL_Z:
        return f"A lively day, not a rare one ({times})."
    return f"An unusual day ({times})."


def _origin_words(r: Reason) -> str:
    """Market, group or the stock alone, as far as the stored prices can tell."""
    if r.market is None:
        if not r.peers:
            return ""
        return (
            "Its peers moved the same way."
            if moved_alike(r)
            else "Its peers did not move along."
        )  # fmt: skip
    share = r.market / r.ret if r.ret else 0.0
    if share >= MOSTLY:
        return f"Mostly the market: {r.market_name} accounts for {min(share, 1) * 100:.0f}% of it."
    lead = (
        f"Partly the market ({share * 100:.0f}% of it)"
        if share >= PARTLY
        else "Not the market"
    )  # fmt: skip
    if not r.peers:
        return f"{lead}."
    if moved_alike(r):
        return f"{lead}; its peers moved the same way, which fits a move of the whole group."
    return f"{lead}, and its peers did not move along: the rest is its own."


def _public_words(r: Reason) -> str:
    n = sum(e.timing == BEFORE for e in r.evidence)
    around = sum(e.timing == AROUND for e in r.evidence)
    if n:
        what = "item about it was" if n == 1 else "items about it were"
        return f"{n} stored {what} published before the close."
    if around:
        return f"{around} stored item{'s' if around != 1 else ''} came out around that day."
    return "Nothing stored about it was published before the close."


def build(
    store: Store, prof: profile_mod.Profile, symbol: str, day: str, now: datetime | None = None
) -> Reason | None:
    """What fits the move of `symbol` on `day` (YYYY-MM-DD), or None without a price that day."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    r = profile_mod.resolve(prof, symbol)
    bars = store.bars_as_of(r.provider, r.symbol)
    bars = bars[bars["close"] > 0]
    at = pd.Timestamp(day)
    got = day_move(bars, at)
    if got is None:
        return None
    pos = int(bars.index.searchsorted(at))
    prev = pd.Timestamp(bars.index[pos - 1]).date()
    out = Reason(r.symbol, day, got[0], got[1])

    usual = float(bars["volume"].iloc[max(0, pos - VOLUME_DAYS) : pos].median())
    traded = float(bars["volume"].iloc[pos])
    if usual > 0 and np.isfinite(traded):
        out.volume = traded / usual

    if r.benchmark and r.benchmark != r.symbol:
        out.market_name = r.benchmark
        bench = _closes(store, r.provider, r.benchmark).pct_change()
        try:
            fit = abnormal_return(bars["close"].pct_change(), bench, at)
        except ValueError:
            out.gaps.append(
                f"No split into market and the rest: too few stored prices of {r.benchmark}."
            )
        else:
            out.market, out.own = fit["expected"], fit["abnormal"]
            out.market_ret, out.beta = fit["benchmark_ret"], fit["beta"]
    else:
        out.gaps.append("No split into market and the rest: no benchmark is set in your profile.")

    for peer in r.peers:
        move = day_move(_closes(store, r.provider, peer).to_frame("close"), at)
        if move is not None:
            out.peers[peer] = move[0]
    if not out.peers:
        out.gaps.append(
            "No price of its peers is stored for that day."
            if r.peers
            else "No peers are set, so a move of its whole group cannot be told apart."
        )

    start, end, exact = _window(r, prev, at.date())
    out.evidence = _published(store, r, start, end, exact, now)
    out.evidence += _insiders(store, r.symbol, prev, at.date())
    if r.news == "none" and not any(e.kind == "news" for e in out.evidence):
        out.gaps.append("No news source is set for it, so headlines are missing here.")
    out.verdict = " ".join(
        w for w in (_size_words(out.z), _origin_words(out), _public_words(out)) if w
    )
    return out


# ── words ─────────────────────────────────────────────────────────────────────────────────────


def peers_line(r: Reason) -> str:
    return ", ".join(f"{s} {signed(v * 100, 1)}%" for s, v in r.peers.items())


def beta_words(r: Reason) -> str:
    return signed(r.beta or 0.0, 1).lstrip("+")


def lines(r: Reason) -> list[str]:
    """The same as plain text, for the terminal."""
    out = [f"{r.symbol} {signed(r.ret * 100, 1)}%: {r.verdict}"]
    if r.market is not None and r.own is not None and r.market_ret is not None:
        out.append(
            f"  split: market {signed(r.market * 100, 1)} points ({r.market_name} "
            f"{signed(r.market_ret * 100, 1)}%, beta {beta_words(r)}), "
            f"its own {signed(r.own * 100, 1)} points"
        )
    if r.peers:
        out.append(f"  peers: {peers_line(r)}")
    if r.volume is not None:
        out.append(f"  volume: {r.volume:.1f} times the usual")
    for e in r.evidence:
        source = f" [{e.source}]" if e.source else ""
        out.append(f"  {e.when} ({e.timing}): {e.text}{source}")
    return out + [f"  {g}" for g in r.gaps]
