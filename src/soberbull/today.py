"""Today: the questions a retail trader asks over breakfast, answered from what is stored.

How much did my portfolio move, why, did anything happen in the world, what is coming up, what
deserves attention, is there anything new to read about. One builder for the dashboard page and
the command line; it reads the store and the profile and makes no request. Everything here
describes the past or says what is scheduled; nothing is a signal, and a headline that sits near a
move in time is never called its cause.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pandas as pd

from . import (
    commands,
    glance,
    hypotheses,
    ideas,
    industry_news,
    journal,
    morning,
    outlook,
    pulse,
    reasons,
    registry,
    voices,
)
from . import profile as profile_mod
from .analytics.portfolio import RISK_RATIO
from .readable import signed
from .store import Store

AHEAD_DAYS = 30
DRIVERS = 8  # the page draws every holding up to this many; the terminal lists TEXT_DRIVERS
TEXT_DRIVERS = 3
SPARK_DAYS = 30
MARKETS = 6
REASONS = 3
INDUSTRIES = 3
HEADLINES = 4
IDEAS = 3
CHATTER = 2
BACKDROP = 4
NEWS_PER_SYMBOL = 2


@dataclass
class Headline:
    kind: str = "none"  # "portfolio", "watch" or "none"
    text: str = ""
    ret: float | None = None  # the day's move of the portfolio, as a fraction
    money: str = ""  # "-139 USD" (the day's change in money)
    day: str = ""
    story: str = ""  # who is behind the move
    note: str = ""  # e.g. the prices are older than today


@dataclass
class Driver:
    symbol: str
    ret: float
    day: str = ""
    money: str = ""  # the day's change of the position, in money
    points: float | None = None  # its part of the portfolio's move, in percentage points
    flags: list[str] = field(default_factory=list)
    market: str = ""  # "SPY -0.4% the same day"
    why: bool = False  # a large move: "Why did it move?" is one click
    weight: float | None = None  # its share of the invested value (a fraction)
    spark: list[float] = field(default_factory=list)  # its last closes, oldest first


@dataclass
class Today:
    generated: str
    headline: Headline = field(default_factory=Headline)
    pulse: pulse.Pulse = field(default_factory=pulse.Pulse)  # what matters now, three facts
    drivers: list[Driver] = field(default_factory=list)
    backdrop: list[str] = field(default_factory=list)
    headlines: list[dict] = field(default_factory=list)  # symbol, title, publisher, published, url
    ahead: list[glance.Ahead] = field(default_factory=list)
    watch: list[str] = field(default_factory=list)
    ideas: ideas.Ideas = field(default_factory=ideas.Ideas)  # new names and their checks
    chatter: list[dict] = field(default_factory=list)  # symbol, text: only talked about
    gaps: dict[str, str] = field(default_factory=dict)  # section -> what is missing, one next step
    today: str = ""  # the date of generation, for "today" and "tomorrow"
    currency: str = ""
    value: float | None = None  # invested value plus cash
    invested: float = 0.0
    cash: float = 0.0
    ret5: float | None = None  # the move over five days with today's holdings (a fraction)
    pnl_pct: float | None = None  # against what you paid (a fraction), when costs are known
    vol: float | None = None  # a year's typical swing of the portfolio (a fraction)
    history: pd.Series | None = None  # the invested value over time, with today's holdings
    markets: list[dict] = field(default_factory=list)  # label, display, change, tone, spark
    reasons: list[reasons.Reason] = field(default_factory=list)  # what fits the large moves
    outlooks: list[outlook.Outlook] = field(default_factory=list)  # and what followed such days
    industries: list[industry_news.Industry] = field(default_factory=list)  # the ones you follow
    voices: voices.Voices = field(default_factory=voices.Voices)  # what others say and trade


def _market(store: Store, prof, sym: str, day: str, now: datetime) -> str:
    """How the stock's benchmark moved on the same day, or "" when it cannot be said."""
    _, bench, name = morning.symbol_closes(store, prof, sym, now)
    if bench is None or len(bench) < 2 or not name:
        return ""
    last = pd.Timestamp(bench.index[-1]).date().isoformat()
    if last != day:
        return ""
    return f"{name} {signed((float(bench.iloc[-1] / bench.iloc[-2]) - 1) * 100, 1)}% the same day"


def _spark(store: Store, prof, sym: str, now: datetime) -> list[float]:
    """The last stored closes of a symbol, oldest first (a small line next to its name)."""
    close, _, _ = morning.symbol_closes(store, prof, sym, now)
    return [] if close is None else [float(v) for v in close.dropna().tail(SPARK_DAYS)]


def _drivers(store: Store, prof, view, flags: dict, now: datetime) -> list[Driver]:
    base = view.invested - view.day_pnl
    out = []
    ranked = sorted(view.holdings, key=lambda h: abs(h.day_pnl), reverse=True)
    for h in ranked[:DRIVERS]:
        out.append(
            Driver(
                h.symbol,
                h.day_ret,
                h.day,
                f"{signed(h.day_pnl, 0)} {prof.portfolio.currency}",
                h.day_pnl / base * 100 if base else None,
                list(dict.fromkeys(flags.get(h.symbol, []))),
                _market(store, prof, h.symbol, h.day, now),
                "large move" in flags.get(h.symbol, []),
                h.weight,
                _spark(store, prof, h.symbol, now),
            )
        )
    return out


def _watch_drivers(store: Store, prof, glances: list, rows: list, now: datetime) -> list[Driver]:
    by_symbol = {g.symbol: g for g in glances}
    out = []
    for row in sorted(rows, key=lambda r: abs(r["ret1"]), reverse=True)[:DRIVERS]:
        g = by_symbol.get(row["symbol"])
        out.append(
            Driver(
                row["symbol"],
                row["ret1"],
                row["day"],
                flags=list(g.reasons) if g else [],
                market=_market(store, prof, row["symbol"], row["day"], now),
                why=bool(g and g.why),
                spark=_spark(store, prof, row["symbol"], now),
            )
        )
    return out


def _reasons(store: Store, prof, drivers: list[Driver], now: datetime) -> list[reasons.Reason]:
    """The evidence around the large moves; on a quiet day around the one that moved most."""
    picked = [d for d in drivers if d.why][:REASONS]
    picked = picked or [d for d in drivers[:1] if round(d.ret * 100, 1)]
    found = [reasons.build(store, prof, d.symbol, d.day, now) for d in picked if d.day]
    return [r for r in found if r is not None]


def _story(view) -> str:
    """Who is behind the day's move, in one sentence."""
    if len(view.holdings) < 2 or not view.day_pnl:
        return ""
    top = max(view.holdings, key=lambda h: abs(h.day_pnl))
    share = top.day_pnl / view.day_pnl
    if share >= 0.6:
        return f"Most of it came from {top.symbol} ({signed(top.day_ret * 100, 1)}%)."
    return f"{top.symbol} moved it most ({signed(top.day_ret * 100, 1)}%)."


def _headline(view, digest, glances: list, prof, today: str) -> Headline:
    if view is not None and view.holdings:
        pct = round(view.day_ret * 100, 1)
        when = day_words(view.day, today)
        text = (
            f"Your portfolio was flat {when}."
            if pct == 0
            else f"Your portfolio {'rose' if pct > 0 else 'fell'} {abs(pct):.1f}% {when}."
        )
        money = f"{signed(view.day_pnl, 0)} {prof.portfolio.currency}"
        return Headline("portfolio", text, view.day_ret, money, view.day, _story(view))
    if digest is not None and digest.rows:
        newest = max(r["day"] for r in digest.rows)
        return Headline("watch", glance.sentence(glances), None, "", newest)
    return Headline()


def day_words(day: str, today: str) -> str:
    """`2026-12-14` -> "yesterday", or "on Fri 11 Dec" for an older day."""
    when, now = date_of(day), date_of(today)
    if when == now - timedelta(days=1):
        return "yesterday"
    if when == now:
        return "today"
    return f"on {when:%a} {when.day} {when:%b}"


def _stale_note(headline: Headline, today: str) -> str:
    """Said only when the newest price is older than a weekend explains."""
    if headline.day and (date_of(today) - date_of(headline.day)).days > 3:
        return f"Your newest stored prices are from {headline.day}. Use Refresh data to update."
    return ""


def _concentration(view) -> list[str]:
    if view is None or not view.holdings:
        return []
    heavier = [
        h for h in view.holdings
        if h.risk_share is not None and h.weight > 0 and h.risk_share / h.weight >= RISK_RATIO
        and h.risk_share >= 0.10
    ]  # fmt: skip
    if not heavier:
        return []
    top = max(heavier, key=lambda h: (h.risk_share or 0.0) / h.weight)
    return [
        f"{top.symbol} carries {(top.risk_share or 0.0) * 100:.0f}% of your portfolio's risk for "
        f"{top.weight * 100:.0f}% of its value: it moves more than its size suggests."
    ]


def _backdrop(digest) -> list[str]:
    out = []
    for m in digest.macro:
        change = m.get("change_short") or ""
        if not change or float(change.split()[0].rstrip("%")) == 0:
            continue  # no reading, or none that moved
        out.append(f"{m['label']}: {m['display']} ({m['change_short']})")
        if len(out) == BACKDROP:
            break
    return out


def _markets(store: Store, digest) -> list[dict]:
    """The market readings that moved, each with its last stored values for a small line."""
    out = []
    for m in digest.macro:
        change = m.get("change_short") or ""
        if not change or float(change.split()[0].rstrip("%")) == 0:
            continue
        source, name = registry.split_series(m["series"])
        values = [v for _, v in reversed(store.macro_latest(source, name, SPARK_DAYS))]
        out.append(
            {
                "label": m["label"],
                "display": m["display"],
                "change": change,
                "up": float(change.split()[0].rstrip("%")) > 0,
                "spark": values,
            }
        )
        if len(out) == MARKETS:
            break
    return out


def _headlines(digest, held: list[str]) -> list[dict]:
    """The newest headlines that name a stock you hold or follow, held ones first."""
    order = {s: i for i, s in enumerate(held)}
    out = []
    for sym in sorted(digest.news, key=lambda s: order.get(s, len(order))):
        for item in digest.news[sym][:NEWS_PER_SYMBOL]:
            out.append({"symbol": sym, **item})
    out.sort(key=lambda i: i.get("published", ""), reverse=True)
    return out[:HEADLINES]


def _chatter(store: Store, followed: set[str]) -> list[dict]:
    """The most discussed names you do not follow. Chatter: counted, not checked."""
    for source in ideas.BOARDS:
        rows = store.attention_latest(source, 15).get("rows", [])
        found = [
            {
                "symbol": r["symbol"],
                "text": f"{r['mentions']:,} mentions" if r.get("mentions") else "on the board",
            }
            for r in rows
            if r["symbol"] not in followed
        ]
        if found:
            return found[:CHATTER]
    return []


def build(
    store: Store, prof: profile_mod.Profile, now: datetime | None = None, schedule=None
) -> Today:
    """Everything the Today page and `soberbull today` show, from the store only."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    t = Today(generated=now.isoformat(timespec="seconds"), today=now.date().isoformat())
    digest = morning.build(store, prof, now)
    glances = glance.glances(digest)
    held = list(prof.portfolio.positions)
    view, flags = None, {}
    if held:
        view, flags = commands.portfolio_state(store, prof, now)
    t.headline = _headline(view, digest, glances, prof, t.today)
    t.currency = prof.portfolio.currency
    if view is not None and view.holdings:
        t.value, t.invested, t.cash = view.total, view.invested, view.cash
        t.ret5, t.pnl_pct, t.vol, t.history = view.ret5, view.pnl_pct, view.vol, view.history
    t.headline.note = _stale_note(t.headline, t.today)
    if t.headline.kind == "portfolio":
        t.drivers = _drivers(store, prof, view, flags, now)
    elif t.headline.kind == "watch":
        t.drivers = _watch_drivers(store, prof, glances, digest.rows, now)
    t.reasons = _reasons(store, prof, t.drivers, now)
    ahead = [
        outlook.build(store, prof, r.symbol, now, r, (outlook.MAIN,)) for r in t.reasons
    ]  # fmt: skip
    t.outlooks = [o for o in ahead if o is not None]
    followed = set(glance_symbols(prof))
    t.backdrop = _backdrop(digest)
    t.markets = _markets(store, digest)
    t.headlines = _headlines(digest, held)
    t.industries = industry_news.build(store, prof, now, view)[:INDUSTRIES]
    t.voices = voices.build(store, prof, now)
    views = journal.views(store, prof, now, "open")
    t.ahead = [
        a for a in glance.coming_up(store, prof, views, now, schedule, AHEAD_DAYS)
        if a.kind != "run"
    ]  # fmt: skip
    near = glance.watch(views)
    weights = {h.symbol: h.weight for h in view.holdings} if view is not None else {}
    t.pulse = pulse.build(digest.rows, digest.items, near, t.ahead, now.date(), weights)
    t.watch = [w.text for w in near] + _concentration(view)
    t.watch += [i["short"] for i in digest.items if i.get("kind") == "review"]
    t.watch += hypotheses.just_happened(store, prof, now)
    t.ideas = ideas.build(store, prof, now, view, record=False)
    t.chatter = _chatter(store, followed)
    _gaps(t, digest, view, held, prof, store.calendar_known())
    return t


def glance_symbols(prof) -> list[str]:
    members = [s for m in prof.watchlists.values() for s in m]
    return list(dict.fromkeys(members + list(prof.symbols) + list(prof.portfolio.positions)))


def _gaps(t: Today, digest, view, held: list[str], prof, store_has_calendar: bool) -> None:
    """What is missing, each with one next step (the page prints them where they belong)."""
    if t.headline.kind == "none":
        t.gaps["headline"] = (
            "Nothing is stored yet. Add a position or a ticker on the Portfolio page, then fetch."
            if not glance_symbols(prof)
            else "No prices are stored yet. Use Refresh data at the top of the page."
        )
    elif held and (view is None or not view.holdings):
        t.gaps["headline"] = "No prices stored yet for your positions. Use Refresh data."
    if not t.drivers and t.headline.kind != "none":
        t.gaps["drivers"] = "Nothing to split up yet."
    if not t.headlines:
        has_news = any(profile_mod.resolve(prof, s).news != "none" for s in glance_symbols(prof))
        t.gaps["world"] = (
            "No headline about your stocks in the last 48 hours."
            if has_news
            else "No news source is collecting for your stocks. Setup lists the free ones."
        )
    if not t.backdrop:
        t.gaps["backdrop"] = (
            "No market context is collected. Add series (rates, fear and greed) in your profile."
        )
    if not t.ahead:
        t.gaps["ahead"] = (
            f"Nothing of yours is due in the next {AHEAD_DAYS} days. "
            "Write a thesis with a review date on the Journal page to get reminders here."
        )
    if not store_has_calendar:
        t.gaps["calendar"] = NO_CALENDAR


# ── words ─────────────────────────────────────────────────────────────────────────────────────

NO_CALENDAR = (
    "Central-bank meetings, inflation and jobs reports are not listed: no economic calendar is "
    "stored yet. It comes with your FRED key (Setup) at the next collection."
)


def _driver_line(d: Driver) -> str:
    line = f"{d.symbol} {signed(d.ret * 100, 1)}%"
    if d.money:
        line += f" ({d.money}"
        line += (
            f", {signed(d.points, 1)} points of the portfolio's move)"
            if d.points is not None
            else ")"
        )
    if d.market:
        line += f"; {d.market}"
    if d.flags:
        line += f"; {', '.join(d.flags)}"
    return line


def text(t: Today) -> str:
    """The same page as plain text, for the terminal."""
    h = t.headline
    lines = [f"Today, {t.today}", ""]
    if h.kind == "none":
        lines.append(t.gaps.get("headline", "Nothing is stored yet."))
    else:
        lines.append(
            h.text.rstrip(".")
            + (f" ({h.money})." if h.money else ".")
            + (f" {h.story}" if h.story else "")
        )
        if h.note:
            lines.append(h.note)
    if t.pulse.facts:
        lines += ["", "What matters now", *[f"  {x}" for x in pulse.lines(t.pulse)]]
    if t.drivers:
        lines += ["", "What moved it"]
        lines += [f"  {_driver_line(d)}" for d in t.drivers[:TEXT_DRIVERS]]
    if t.reasons:
        lines += ["", "What fits the move (timing and co-movement, not proof of a cause)"]
        lines += [f"  {x}" for r in t.reasons for x in reasons.lines(r)]
    if t.outlooks:
        lines += ["", "And now? (counted from the past; more with `soberbull next SYMBOL`)"]
        lines += [f"  {outlook.headline(o)}" for o in t.outlooks]
    lines += ["", "In the world"]
    lines += [f"  {x}" for x in t.backdrop] or [f"  {t.gaps.get('backdrop', '')}"]
    for n in t.headlines:
        lines.append(f"  [{n['symbol']}] {n['title']} ({n.get('publisher') or 'news'})")
    if not t.headlines:
        lines.append(f"  {t.gaps.get('world', '')}")
    if t.industries:
        lines += ["", "Your industries (themes counted from headlines, not a forecast)"]
        now = datetime.fromisoformat(t.generated)
        lines += [f"  {x}" for i in t.industries for x in industry_news.lines(i, now)]
    if t.voices.stocks:
        lines += ["", "Others on your stocks (more with `soberbull voices`)"]
        lines += [f"  {s.symbol}: {voices.stock_words(s)}" for s in t.voices.stocks]
    lines += ["", "Coming up"]
    for a in t.ahead:
        mark = " (estimated)" if a.estimated else ""
        lines.append(
            f"  {a.when.isoformat()} {glance.when_words(a.when, date_of(t.today))}: {a.text}{mark}"
        )
    if not t.ahead:
        lines.append(f"  {t.gaps.get('ahead', '')}")
    if "calendar" in t.gaps:
        lines.append(f"  {t.gaps['calendar']}")
    lines += ["", "Keep an eye on"]
    lines += [f"  {w}" for w in t.watch] or ["  Nothing stands out."]
    lines += ["", "Ideas to read about (names you do not follow, by seven fixed checks)"]
    lines += [f"  {x}" for i in t.ideas.found[:IDEAS] for x in ideas.lines(i)]
    if not t.ideas.found:
        lines.append(f"  {ideas.empty_words(t.ideas)} See `soberbull ideas`.")
    if t.chatter:
        talk = ", ".join(f"{c['symbol']} ({c['text']})" for c in t.chatter)
        lines.append(f"  Only talked about: {talk}. Chatter, not research.")
    lines += ["", "A description of the past, not a forecast and not advice."]
    return "\n".join(lines)


def date_of(iso: str) -> date:
    return datetime.fromisoformat(iso).date()


def days_group(t: Today) -> list[tuple[str, list[glance.Ahead]]]:
    """What is ahead, grouped by how far away it is: today, the next 7 days, later."""
    today = date_of(t.today)
    week = today + timedelta(days=7)
    groups: list[tuple[str, list[glance.Ahead]]] = [
        ("Today", [a for a in t.ahead if a.when <= today]),
        ("Next 7 days", [a for a in t.ahead if today < a.when <= week]),
        ("Later", [a for a in t.ahead if a.when > week]),
    ]
    return [(name, items) for name, items in groups if items]
