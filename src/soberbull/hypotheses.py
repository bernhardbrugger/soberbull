"""Hypotheses: guesses about your stocks, written down first and then tested.

You (or an AI you asked) write a guess in a fixed form, see `analytics/hypothesis.py`. The day it
is written is kept, the past up to that day is judged once, and every case after it is judged
apart, by itself, whenever prices arrive. Each guess counts as a try and goes into the ledger of
looks: the more you try on a stock, the harder it gets to pass. An AI may word a guess, but it
never computes a number and is never shown a result. Reads the store, makes no request."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

import pandas as pd

from . import commands
from . import profile as profile_mod
from .analytics import hypothesis as hyp
from .readable import signed
from .store import Store

MAX_WORDS = 500
AUTHORS = {"you": "", "ai": "set up by the AI", "idea": "the AI's idea"}
NOTE = (
    "A guess that held up describes what happened, not what comes next. Costs and taxes are "
    "not included."
)
# measured with `analytics.hypothesis.calibrate`: 600 histories, 42 guesses each
FALSE_ALARMS = (
    "Tried on 600 invented price histories without any pattern, about 4 in 100 tests were "
    "still called “held up”."
)

PAST = {
    "held": "Held up in the past",
    "luck": "Could be luck",
    "other": "Went the other way",
    "few": "Too few cases",
    "short": "Too little history",
    "nomarket": "Market prices missing",
}
SINCE = {
    "held": "Holding up since",
    "luck": "Could be luck so far",
    "other": "Went the other way since",
    "few": "Too early to say",
    "short": "Too early to say",
}


@dataclass
class Prices:
    close: pd.Series
    volume: pd.Series
    market: pd.Series | None
    market_name: str


@dataclass
class Judged:
    id: int
    created: str
    words: str
    author: str
    guess: hyp.Guess
    result: hyp.Result | None  # None: no prices of the stock are stored
    market: str = ""


@dataclass
class Board:
    found: list[Judged] = field(default_factory=list)
    away: int = 0


@dataclass(frozen=True)
class Fact:
    """What the desk holds about one stock: enough to word a testable guess, no result."""

    symbol: str
    days: int
    first: str
    last: str
    market: str
    events: dict[str, int]


def symbols(prof: profile_mod.Profile) -> list[str]:
    """The stocks you follow or hold, in the order of your profile."""
    held = list(prof.portfolio.positions)
    listed = [s for w in prof.watchlists.values() for s in w]
    return list(dict.fromkeys(s.upper() for s in [*held, *listed]))


def prices(store: Store, prof: profile_mod.Profile, sym: str, now: datetime) -> Prices | None:
    r = profile_mod.resolve(prof, sym)

    def bars(symbol: str) -> pd.DataFrame:
        found = store.bars_as_of(r.provider, symbol)
        found = found[pd.DatetimeIndex(found.index).date < now.astimezone(UTC).date()]
        return found[found["close"] > 0]

    own = bars(sym)
    if len(own) < 2:
        return None
    market = bars(r.benchmark)["close"] if r.benchmark else None
    if market is not None and market.empty:
        market = None
    return Prices(own["close"], own["volume"], market, r.benchmark or "")


def event_dates(store: Store, sym: str, kind: str) -> list[str]:
    """The days the public could first know: filing days, never the day of the trade itself."""
    what, match = {
        "insider_buy": ("insiders", None),
        "insider_sell": ("sales", None),
        "earnings": ("filings", "(earnings)"),
        "filing": ("filings", None),
    }.get(kind, ("", None))
    return commands.study_events(store, sym, what, match)[1] if what else []


def facts(store: Store, prof: profile_mod.Profile, now: datetime) -> list[Fact]:
    out = []
    for sym in symbols(prof):
        p = prices(store, prof, sym, now)
        if p is None:
            continue
        counts = {
            k.id: len(set(event_dates(store, sym, k.id)))
            for k in hyp.KINDS.values()
            if k.needs == "events"
        }
        out.append(
            Fact(sym, len(p.close), f"{p.close.index[0]:%Y-%m-%d}", f"{p.close.index[-1]:%Y-%m-%d}",
                 p.market_name if p.market is not None else "", counts)
        )  # fmt: skip
    return out


def tried(store: Store, sym: str) -> int:
    """How many different guesses about this stock were ever tested, put away or not."""
    start = f"guess:{sym}:"
    return sum(r["key"].startswith(start) for r in store.hypotheses_since("2000-01-01"))


def _run(
    store: Store, prof: profile_mod.Profile, g: hyp.Guess, written: str, now: datetime
) -> tuple[hyp.Result | None, str]:
    p = prices(store, prof, g.symbol, now)
    if p is None:
        return None, ""
    dates = event_dates(store, g.symbol, g.kind)
    trials = max(tried(store, g.symbol), 1)
    return hyp.test(g, p.close, written, p.volume, p.market, dates, trials), p.market_name


def _record(store: Store, g: hyp.Guess, r: hyp.Result, now: datetime) -> None:
    """Every guess is a look, also one with too few cases to judge."""
    store.log_hypotheses(
        [{
            "key": g.key, "symbol": g.symbol, "label": f"a guess: {g.when}, then {g.expect}",
            "horizon": g.horizon, "n": r.past.n, "mean": r.past.mean - r.past.usual,
            "p_value": 1.0 if r.past.luck is None else r.past.luck, "data_through": r.written,
        }],
        now.astimezone(UTC).isoformat(timespec="seconds"),
    )  # fmt: skip


def try_once(
    store: Store, prof: profile_mod.Profile, g: hyp.Guess, now: datetime | None = None
) -> Judged:
    """Test a guess without keeping it. It counts as a try all the same."""
    now = now or datetime.now(UTC)
    result, _ = _run(store, prof, g, "", now)
    if result is None:
        raise ValueError(f"No prices of {g.symbol} are stored yet. Refresh data first.")
    _record(store, g, result, now)
    result, market = _run(store, prof, g, "", now)  # counted, with this try among them
    return Judged(0, "", "", "you", g, result, market)


def add(
    store: Store,
    prof: profile_mod.Profile,
    g: hyp.Guess,
    words: str = "",
    author: str = "you",
    now: datetime | None = None,
) -> tuple[int, bool]:
    """Write a guess down and test it. Returns its id and whether it is new."""
    now = now or datetime.now(UTC)
    p = prices(store, prof, g.symbol, now)
    if p is None:
        raise ValueError(f"No prices of {g.symbol} are stored yet. Refresh data first.")
    text = " ".join(words.split())
    if len(text) > MAX_WORDS:
        raise ValueError(f"Keep your guess under {MAX_WORDS} characters.")
    guess_id, new = store.guess_add(
        {
            "key": g.key, "symbol": g.symbol, "kind": g.kind, "x": g.x, "n": g.n,
            "expect": g.expect, "horizon": g.horizon, "against": g.against, "words": text,
            "author": author if author in AUTHORS else "you",
            "written": f"{p.close.index[-1]:%Y-%m-%d}",
        },
        now.astimezone(UTC).isoformat(timespec="seconds"),
    )  # fmt: skip
    if new:
        result, _ = _run(store, prof, g, f"{p.close.index[-1]:%Y-%m-%d}", now)
        if result is not None:
            _record(store, g, result, now)
    return guess_id, new


def guess_of(row: dict) -> hyp.Guess:
    return hyp.Guess(row["symbol"], row["kind"], row["expect"], row["horizon"], row["against"],
                     row["x"], row["n"])  # fmt: skip


def build(store: Store, prof: profile_mod.Profile, now: datetime | None = None) -> Board:
    """Every guess you keep, newest first, judged with the prices stored now."""
    now = now or datetime.now(UTC)
    out = Board(away=len(store.guesses("away")))
    for row in store.guesses():
        g = guess_of(row)
        if g.kind not in hyp.KINDS:  # written by a newer version
            continue
        result, market = _run(store, prof, g, row["written"], now)
        out.found.append(
            Judged(row["id"], row["created"], row["words"], row["author"], g, result, market)
        )
    return out


def just_happened(
    store: Store, prof: profile_mod.Profile, now: datetime | None = None
) -> list[str]:
    """One line per guess whose event happened at the last stored close: a new case has begun."""
    now = now or datetime.now(UTC)
    out = []
    for row in store.guesses():
        g = guess_of(row)
        p = prices(store, prof, g.symbol, now) if g.kind in hyp.KINDS else None
        if p is None or (now.date() - p.close.index[-1].date()).days > 5:
            continue
        dates = event_dates(store, g.symbol, g.kind)
        hit, _ = hyp.happened(g, p.close, p.volume, p.market, dates)
        if hit[-1]:
            days = "day" if g.horizon == 1 else "days"
            out.append(
                f"{g.symbol} {g.when} ({p.close.index[-1]:%Y-%m-%d}): a new case for guess "
                f"#{row['id']}, checked after {g.horizon} trading {days}. Not a signal."
            )
    return out


# ── in words ──────────────────────────────────────────────────────────────────────────────────


def pct(v: float) -> str:
    return f"{signed(v * 100, 1)}%"


def _cases(n: int) -> str:
    return f"{n} {'case' if n == 1 else 'cases'}"


def luck_words(luck: float) -> str:
    if luck >= 0.995:
        return "random days practically always showed as much"
    if luck < 0.01:
        return "random days showed as much in fewer than 1 of 100 tries"
    return f"random days showed as much in {luck * 100:.0f} of 100 tries"


def past_words(j: Judged) -> str:
    """What the past says, in one or two sentences."""
    r, days = j.result, "day" if j.guess.horizon == 1 else "days"
    if r is None:
        return f"No prices of {j.guess.symbol} are stored."
    p = r.past
    if p.verdict == "nomarket":
        return f"This guess needs the prices of {j.market or 'a benchmark'}, and none are stored."
    if p.verdict == "short":
        return f"Too little price history to know what is usual: it needs {hyp.MIN_POOL} days."
    if not p.n:
        return "It never happened in the stored history before you wrote it."
    what = (
        f"{_cases(p.n)}: {pct(p.mean)} on average over the next {j.guess.horizon} {days}, "
        f"against {pct(p.usual)} usually."
    )
    if p.luck is None:
        return f"{what} It takes {hyp.MIN_CASES} to judge."
    if p.verdict == "other":
        return f"{what} So it did not do {j.guess.expect} than usual."
    out = f"{what} {luck_words(p.luck)[0].upper()}{luck_words(p.luck)[1:]}."
    if p.verdict == "held":
        return out
    if p.luck <= hyp.ALPHA and (r.adjusted or 0) > hyp.ALPHA:
        return (
            f"{out} That would pass on its own, but not after counting all {r.trials} guesses "
            f"tried on {j.guess.symbol}."
        )
    if p.luck <= hyp.ALPHA:
        return f"{out} But it did not hold in both halves of the period."
    return out


def since_words(j: Judged) -> str:
    """What the days after it was written say: the part nobody could have fitted."""
    r = j.result
    if r is None or r.past.verdict in ("nomarket", "short"):
        return ""
    p = r.since
    more = ""
    if r.running:
        more = " One more is running." if r.running == 1 else f" {r.running} more are running."
    if not p.n:
        return f"No finished case yet.{more}"
    base = (
        f"{_cases(p.n)}: {pct(p.mean)} on average, against {pct(p.usual)} usually; "
        f"{p.right} of {p.n} went as expected."
    )
    if p.luck is None:
        return f"{base}{more} It takes {hyp.MIN_CASES} to judge."
    return f"{base} {luck_words(p.luck)[0].upper()}{luck_words(p.luck)[1:]}.{more}"


def summary(b: Board) -> str:
    """The first line of the page: how many guesses, and how many are worth anything so far."""
    if not b.found:
        return "No guess written down yet."
    held = sum(bool(j.result and j.result.past.verdict == "held") for j in b.found)
    ripe = [j.result.since for j in b.found if j.result and j.result.since.luck is not None]
    n = len(b.found)
    out = f"{n} {'guess' if n == 1 else 'guesses'}, {held or 'none'} held up in the past."
    if not ripe:
        return f"{out} None has enough cases since it was written, and that is the real test."
    good = sum(p.verdict == "held" for p in ripe)
    return f"{out} {len(ripe)} had enough cases since, {good or 'none'} of them held up there."


def lines(j: Judged) -> list[str]:
    r = j.result
    out = [f"{j.guess.sentence}"]
    if j.words:
        out.append(f"  In {'your' if j.author != 'idea' else 'the AI’s'} words: {j.words}")
    verdict = PAST[r.past.verdict] if r else "No prices"
    out.append(f"  {verdict}. {past_words(j)}")
    since = since_words(j)
    if since and r and j.created:
        out.append(f"  {SINCE[r.since.verdict]}, written {r.written}. {since}")
    return out


def text(b: Board) -> str:
    out = ["Hypotheses: guesses written down first, then tested", "", summary(b), ""]
    for j in b.found:
        first, *rest = lines(j)
        out += [f"#{j.id} {first}", *rest, ""]
    if b.away:
        out += [f"{b.away} put away; they still count as tries.", ""]
    out.append(f"{NOTE} {FALSE_ALARMS}")
    return "\n".join(out)
