"""The overview at a glance: one verdict per symbol, what is coming up, a verdict per context line.

The morning digest holds every finding as a list of items. A person wants three to five answers
at the top: "look at this one, look at that one, the rest are ordinary". This module turns the
digest into that, and adds what is *coming up* from things the store can actually know: the review
dates you wrote into your theses, and the next quarterly results *estimated* from a company's own
past reports (clearly marked as an estimate, never as an announcement). It forecasts no prices.
Everything here describes; nothing is a signal.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from .morning import Digest
from .readable import classify_filing

EARNINGS_PHRASE = "reported quarterly results (earnings)"
QUARTER_DAYS = 91
GAP_RANGE = (60, 130)  # days between two reports that still look like a reporting cycle
LOOKAHEAD_DAYS = 60


@dataclass
class Glance:
    symbol: str
    status: str  # "look", "check" or "fine"
    reasons: list[str] = field(default_factory=list)
    why: bool = False  # a large move: "Why did it move?" is worth one click
    close: float | None = None
    ret1: float | None = None
    ret5: float | None = None
    spark: list[float] = field(default_factory=list)  # its last closes, oldest first


def _strip(symbol: str, text: str) -> str:
    """`ACMEX: insider purchase` and `ACMEX fell 5.2%` -> `insider purchase`, `fell 5.2%`."""
    for prefix in (f"{symbol}: ", f"{symbol} "):
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    return text[:1].upper() + text[1:] if text else text


def _phrases(items: list[dict], symbol: str) -> list[str]:
    counts: dict[str, int] = {}
    for i in items:
        phrase = _strip(symbol, i["short"])
        counts[phrase] = counts.get(phrase, 0) + 1
    return [k if c == 1 else f"{k} ({c}×)" for k, c in counts.items()]


def glances(digest: Digest) -> list[Glance]:
    """One entry per symbol with a price row: look first, then check, then fine."""
    out = []
    for row in digest.rows:
        sym = row["symbol"]
        mine = [i for i in digest.items if i["symbol"] == sym]
        attention = [i for i in mine if i["tier"] == "attention"]
        info = [i for i in mine if i["tier"] == "info"]
        status = "look" if attention else "check" if info else "fine"
        out.append(
            Glance(
                sym,
                status,
                _phrases(attention + info, sym),
                any(i.get("why") for i in mine),
                row.get("close"),
                row.get("ret1"),
                row.get("ret5"),
                row.get("spark") or [],
            )
        )
    order = {"look": 0, "check": 1, "fine": 2}
    return sorted(out, key=lambda g: order[g.status])  # stable: the watchlist order within a status


def sentence(items: list[Glance]) -> str:
    """The whole watchlist in one line."""
    if not items:
        return ""
    look = [g.symbol for g in items if g.status == "look"]
    check = [g.symbol for g in items if g.status == "check"]
    fine = [g.symbol for g in items if g.status == "fine"]

    def names(syms: list[str]) -> str:
        return ", ".join(syms[:4]) + (f" and {len(syms) - 4} more" if len(syms) > 4 else "")

    parts = []
    if look:
        verb = "needs" if len(look) == 1 else "need"
        parts.append(f"{len(look)} of {len(items)} {verb} a look: {names(look)}.")
    if check:
        parts.append(f"Worth a glance: {names(check)}.")
    if fine:
        verb = "looks" if len(fine) == 1 else "look"
        parts.append(
            f"{names(fine)} {verb} ordinary." if look or check else "Everything looks ordinary."
        )
    return " ".join(parts)


# ── coming up ───────────────────────────────────────────────────────────────────────────────


@dataclass
class Ahead:
    when: date
    text: str
    kind: str  # "review", "earnings", "release" (a scheduled economic release) or "run"
    estimated: bool = False
    link: str = ""


def _day(text: str) -> date | None:
    try:
        return datetime.fromisoformat(text[:19]).date()
    except ValueError:
        return None


def expected_results(dates: list[date], today: date) -> date | None:
    """The next quarterly results, estimated from a company's own earlier ones: the latest one
    plus its usual gap (the middle of the gaps that look like a cycle, else 91 days). None when
    there is no earlier report, or the latest is too old to say anything."""
    if not dates:
        return None
    ordered = sorted(set(dates))
    gaps = [
        (b - a).days
        for a, b in zip(ordered, ordered[1:], strict=False)
        if GAP_RANGE[0] <= (b - a).days <= GAP_RANGE[1]
    ]
    gap = round(statistics.median(gaps)) if gaps else QUARTER_DAYS
    nxt = ordered[-1] + timedelta(days=gap)
    if (today - nxt).days > gap:  # the pattern is more than a cycle out of date
        return None
    while nxt < today:
        nxt += timedelta(days=gap)
    return nxt


def coming_up(
    store, prof, views, now: datetime | None = None, schedule=None, days: int = LOOKAHEAD_DAYS
) -> list[Ahead]:
    """What is ahead in the next `days` days, soonest first: thesis reviews you set, quarterly
    results estimated from past reports, scheduled economic releases (the Fed, jobs, inflation)
    and the next scheduled collection."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    today = now.date()
    horizon = today + timedelta(days=days)
    out: list[Ahead] = []
    for v in views:
        if v.status == "open" and v.review_by:
            when = _day(v.review_by)
            if when and when <= horizon:
                late = " (overdue)" if when < today else ""
                out.append(
                    Ahead(when, f"Review your {v.symbol} thesis{late}", "review", False, "/journal")
                )
    symbols = list(
        dict.fromkeys([s for m in prof.watchlists.values() for s in m] + list(prof.symbols))
    )
    since = (now - timedelta(days=500)).isoformat(timespec="seconds")
    for sym in symbols:
        filings = store.items_for("filing", sym, since, 200)
        dates = []
        for f in filings:
            if classify_filing(f["title"]).plain == EARNINGS_PHRASE:
                d = _day(f["published"])
                if d:
                    dates.append(d)
        nxt = expected_results(dates, today)
        if nxt and nxt <= horizon:
            out.append(
                Ahead(
                    nxt,
                    f"{sym}: next quarterly results around this date",
                    "earnings",
                    True,
                    f"/s/{sym}",
                )
            )
    for row in store.calendar_between(today.isoformat(), horizon.isoformat()):
        when = _day(row["day"])
        if when:
            out.append(Ahead(when, row["plain"], "release"))
    if schedule is not None:
        try:
            nxt_run = schedule.next_run()
            out.append(
                Ahead(
                    nxt_run.date(),
                    f"Next scheduled collection, {nxt_run:%H:%M}",
                    "run",
                    False,
                    "/runs",
                )
            )
        except Exception:  # a schedule object that cannot say is simply left out
            pass
    return sorted(out, key=lambda a: (a.when, a.kind))


@dataclass
class Watch:
    symbol: str
    gap: float  # how far the price is from the line, as a share of the price
    text: str


def watch(views, limit: int = 3, max_gap: float = 0.30) -> list[Watch]:
    """The tripwires closest to being tripped: price lines of open theses that have not fired,
    with how far the last close is from each. Only lines within `max_gap` are worth a mention."""
    out = []
    for v in views:
        if v.status != "open":
            continue
        for r in v.rules:
            if r.fired is not False or r.line is None or not r.last:
                continue
            if r.kind in ("below", "loss"):
                gap, way = (r.last - r.line) / r.last, "a further fall"
            else:
                gap, way = (r.line - r.last) / r.last, "a rise"
            if 0 < gap <= max_gap:
                out.append(
                    Watch(
                        v.symbol,
                        gap,
                        f"{v.symbol}: {way} of {gap * 100:.1f}% would trip your tripwire at "
                        f"{r.line:,.2f} (last close {r.last:,.2f})",
                    )
                )
    return sorted(out, key=lambda w: w.gap)[:limit]


def when_words(when: date, today: date) -> str:
    days = (when - today).days
    if days < 0:
        return f"{-days} day{'s' if days != -1 else ''} ago"
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    return f"in {days} days"


# ── a verdict for each line of the context ─────────────────────────────────────────────────


def _sign(change_text: str | None) -> float | None:
    found = re.match(r"\s*([+\-−])\s*([\d.]+)", change_text or "")
    if not found:
        return None
    value = float(found.group(2))
    return -value if found.group(1) in "-−" else value


def verdict(m: dict) -> tuple[str, str] | None:
    """A short reading for one context line, with a chip kind: `("inverted", "bad")`. Only where
    the data carry a clear one; the rest get none. A description, not a forecast."""
    sid = m.get("series", "")
    unit, value = m.get("unit", ""), m.get("value")
    if value is None:
        return None
    source, _, name = sid.partition(":")
    if source == "treasury" and "-" in name:
        return ("inverted", "bad") if value < 0 else ("normal shape", "ok")
    if source == "fng":  # the value already names its band: "41 of 100 (fear)"
        return None
    if unit == "% chance of Yes":
        if value >= 70:
            return "likely", ""
        if value <= 30:
            return "unlikely", ""
        return "uncertain", ""
    if source == "cftc" and "net_" in name and "pct" not in name:
        return ("net long", "") if value > 0 else ("net short", "") if value < 0 else None
    if unit == "%" and m.get("group") == "Interest rates":
        step = _sign(m.get("change_text"))
        if step is None:
            return None
        if abs(step) < 0.005:
            return "unchanged", ""
        return ("higher than before", "") if step > 0 else ("lower than before", "")
    return None
