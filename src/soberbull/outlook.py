"""What could come next: what usually followed days like the last one, and an AI's reading of it.

Two things, kept apart. The first is counted here from stored prices: after the stock moved like
this before, what did it do over the next 1, 5 and 20 trading days, and is that more than luck?
Mostly the honest answer is "no clear direction", and then it says so. The second is an opinion:
an AI you chose reads the day's news and these numbers and says which way it leans, why, and what
speaks against it. It is asked only on your click, once per stock and day, and its first answer
stands: every reading is later held against what the price did and scored against a coin flip.

"Beyond the market" means the stock's move minus its benchmark's, wherever one is stored. Reads
the store, makes no request (`ai/outlook.py` asks). Not a forecast, not advice."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from math import comb

import pandas as pd

from . import hypotheses, reasons
from . import profile as profile_mod
from .analytics import hypothesis as hyp
from .hypotheses import pct
from .store import Store

HORIZONS = (1, 5, 20)
MAIN = 5  # the horizon of the one-line answer
TRIES = 2 * len(HORIZONS)  # every horizon is looked at in both directions, so luck counts for all
ALIKE = 1 / 2  # a day counts as alike when it moved at least this share as far, the same way
SMALLEST = 0.5  # percent: below this a day has no direction to compare
HISTORY = 2500  # trading days looked back, about ten years
MIN_SCORED = 20  # finished readings needed before the score says anything
LEANS = {"up": "Leans up", "down": "Leans down", "unclear": "No lean"}
US_SESSION = timedelta(hours=6, minutes=30)

NOTE = (
    "Counted from the past, and an AI's opinion where you asked for one. Neither is a forecast "
    "or advice."
)
# measured with `false_alarms` below: 2,400 invented histories of four years
FALSE_ALARMS = (
    "On 2,400 invented price histories without any pattern, about 3 in 100 were called clear."
)


@dataclass(frozen=True)
class Span:
    """What followed the days alike over one horizon."""

    horizon: int
    result: hyp.Result
    low: float = 0.0  # 8 of 10 ordinary periods of this length ended between low and high
    high: float = 0.0

    @property
    def ups(self) -> int:
        return sum(c.move > 0 for c in self.result.cases)

    @property
    def clear(self) -> bool:
        return self.result.past.verdict == "held"


@dataclass(frozen=True)
class Reading:
    """One stored AI reading and, once its days are over, what the price did."""

    id: int
    symbol: str
    at: str
    by: str
    start: str  # its days are counted from the first close on or after this date
    horizon: int
    lean: str
    confidence: str
    why: str
    priced: str
    against: str
    watch: str
    strange: str  # numbers it wrote that were not in what it was given
    market: str = ""
    move: float | None = None  # beyond the market; None while its days are not over
    ended: str = ""
    gone: int = 0  # trading days that have passed

    @property
    def right(self) -> bool | None:
        if self.move is None or self.lean == "unclear":
            return None
        return self.move > 0 if self.lean == "up" else self.move < 0


@dataclass(frozen=True)
class Score:
    done: int = 0  # finished readings that leaned somewhere
    right: int = 0
    running: int = 0
    unclear: int = 0  # finished, but it did not lean either way

    @property
    def luck(self) -> float:
        """How often a coin flipped as many times is right at least as often."""
        return sum(comb(self.done, k) for k in range(self.right, self.done + 1)) / 2**self.done


@dataclass
class Outlook:
    symbol: str
    day: str
    ret: float
    start: str  # from which day on a reading asked for now would be counted
    size: float = 0.0  # percent a day must have moved to be alike; 0 when it hardly moved
    market: str = ""
    spans: list[Span] = field(default_factory=list)
    reason: reasons.Reason | None = None
    reading: Reading | None = None  # the one already asked about this day
    earlier: list[Reading] = field(default_factory=list)


# ── what usually followed ─────────────────────────────────────────────────────────────────────


def _span(
    sym: str, kind: str, size: float, close: pd.Series, market: pd.Series | None, h: int
) -> Span:
    against = "market" if market is not None else "usual"
    g = hyp.Guess(sym, kind, "better", h, against, size, 1)
    r = hyp.test(g, close, market=market, trials=TRIES)
    if r.past.verdict == "other":
        g = hyp.Guess(sym, kind, "worse", h, against, size, 1)
        r = hyp.test(g, close, market=market, trials=TRIES)
    ahead = close.shift(-h) / close - 1
    if market is not None:
        both = pd.concat([close, market], axis=1, join="inner").dropna()
        gone = both.shift(-h) / both - 1
        ahead = gone.iloc[:, 0] - gone.iloc[:, 1]
    ahead = ahead.dropna()
    if ahead.empty:
        return Span(h, r)
    return Span(h, r, float(ahead.quantile(0.1)), float(ahead.quantile(0.9)))


def spans(
    sym: str,
    ret: float,
    close: pd.Series,
    market: pd.Series | None,
    horizons: tuple[int, ...] = HORIZONS,
) -> tuple[float, list[Span]]:
    """The size a day needs to be alike, and what followed such days. `close` ends on the day
    that is looked at, so nothing that came after it is counted."""
    size = round(abs(ret) * 100 * ALIKE, 1)
    if abs(ret) * 100 < SMALLEST:
        return 0.0, []
    size = max(size, SMALLEST)
    close = close.tail(HISTORY)
    kind = "fall" if ret < 0 else "rise"
    return size, [_span(sym, kind, size, close, market, h) for h in horizons]


def false_alarms(sims: int = 400, days: int = 1000, seed: int = 11) -> float:
    """The share of invented histories without a pattern in which any horizon is called clear."""
    import numpy as np

    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2021-01-04", periods=days)
    found = 0
    for _ in range(sims):
        steps = hyp.noise(days, rng)
        steps[-1] = rng.choice([-1, 1]) * 2 * float(np.std(steps))  # a day worth looking at
        close = pd.Series(100 * np.cumprod(1 + steps), index=index)
        found += any(s.clear for s in spans("X", float(steps[-1]), close, None)[1])
    return found / sims


# ── from when a reading counts ────────────────────────────────────────────────────────────────


def count_from(r: profile_mod.Resolved, day: str, now: datetime) -> str:
    """The date from whose close a reading asked for `now` is counted. The last stored close is
    fair only while nobody could trade on it yet; after the next opening bell the news it reads
    may already tell what the price did, so it is counted from the next close instead."""
    last = date.fromisoformat(day)
    following = last + timedelta(days=1)
    us = r.provider != "binance" and "." not in r.symbol
    while r.provider != "binance" and following.weekday() >= 5:
        following += timedelta(days=1)
    opens = datetime(following.year, following.month, following.day, tzinfo=UTC)
    if us:
        opens = reasons.us_close(following) - US_SESSION
    now = now.astimezone(UTC)
    return day if now < opens else max(now.date(), last).isoformat()


# ── readings and their score ──────────────────────────────────────────────────────────────────


def _judged(row: dict, p: hypotheses.Prices | None) -> Reading:
    r = Reading(
        row["id"], row["symbol"], row["at"], f"{row['provider']}, {row['model']}", row["start"],
        row["horizon"], row["lean"], row["confidence"], row["why"], row["priced"],
        row["against"], row["watch"], row["strange"], row["market"],
    )  # fmt: skip
    if p is None or (row["market"] and p.market is None):
        return r
    both = p.close.to_frame("own")
    if row["market"] and p.market is not None:
        both = both.join(p.market.rename("market"), how="inner")
    both = both.dropna()
    both = both[both.index >= pd.Timestamp(row["start"])]
    gone = max(len(both) - 1, 0)
    if gone < r.horizon:
        return Reading(**{**r.__dict__, "gone": gone})
    end = both.iloc[r.horizon] / both.iloc[0] - 1
    move = float(end["own"] - (end["market"] if row["market"] else 0.0))
    ended = f"{both.index[r.horizon]:%Y-%m-%d}"
    return Reading(**{**r.__dict__, "gone": r.horizon, "move": move, "ended": ended})


def readings(
    store: Store, prof: profile_mod.Profile, now: datetime, symbol: str | None = None
) -> list[Reading]:
    """Every stored reading (of one stock), newest first, held against the prices since."""
    rows = store.outlooks(symbol)
    prices = {s: hypotheses.prices(store, prof, s, now) for s in {r["symbol"] for r in rows}}
    return [_judged(r, prices[r["symbol"]]) for r in rows]


def score(found: list[Reading]) -> Score:
    over = [r for r in found if r.move is not None]
    leaned = [r for r in over if r.right is not None]
    return Score(
        len(leaned), sum(bool(r.right) for r in leaned), len(found) - len(over),
        len(over) - len(leaned),
    )  # fmt: skip


# ── one stock ─────────────────────────────────────────────────────────────────────────────────


def build(
    store: Store,
    prof: profile_mod.Profile,
    symbol: str,
    now: datetime | None = None,
    reason: reasons.Reason | None = None,
    horizons: tuple[int, ...] = HORIZONS,
) -> Outlook | None:
    """Everything about the last stored day of `symbol` (or the day of `reason`), or None when
    too few prices are stored."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    r = profile_mod.resolve(prof, symbol)
    p = hypotheses.prices(store, prof, r.symbol, now)
    if p is None:
        return None
    day = reason.day if reason else f"{p.close.index[-1]:%Y-%m-%d}"
    reason = reason or reasons.build(store, prof, r.symbol, day, now)
    if reason is None:
        return None
    end = pd.Timestamp(day)
    market = (
        None if p.market is None or r.benchmark == r.symbol else p.market[p.market.index <= end]
    )
    out = Outlook(r.symbol, day, reason.ret, count_from(r, day, now), reason=reason)
    out.market = p.market_name if market is not None else ""
    out.size, out.spans = spans(
        r.symbol, reason.ret, p.close[p.close.index <= end], market, horizons
    )
    for row in store.outlooks(r.symbol):
        found = _judged(row, p)
        if row["day"] == day:
            out.reading = found
        else:
            out.earlier.append(found)
    return out


# ── in words ──────────────────────────────────────────────────────────────────────────────────


def days_words(n: int) -> str:
    return "day" if n == 1 else f"{n} days"


def over_words(n: int) -> str:
    return "over 1 day" if n == 1 else f"over {n} days"


def alike_words(o: Outlook) -> str:
    """Which earlier days count, in words."""
    return f"it {'fell' if o.ret < 0 else 'rose'} {o.size:g}% or more in a day"


def span_words(o: Outlook, s: Span) -> str:
    """What followed, and whether that is more than luck."""
    p = s.result.past
    if p.verdict == "short":
        return "Too little price history to know what is usual."
    if not p.n:
        return "It never moved like this before in the stored history."
    times = "time" if p.n == 1 else "times"
    better, worse = (f"better than {o.market}", "worse") if o.market else ("up", "down")
    base = f"{p.n} earlier {times}: {s.ups} {better}, {p.n - s.ups} {worse}"
    if p.luck is None:
        return f"{base}. Too few to say anything (it takes {hyp.MIN_CASES})."
    base = f"{base}. {pct(p.mean)} on average, {pct(p.usual)} usually"
    if s.clear:
        return f"{base}; {hypotheses.luck_words(p.luck)}."
    return f"{base}: no clear direction."


def headline(o: Outlook) -> str:
    """The one-line answer, from the main horizon."""
    if not o.spans:
        return f"{o.symbol} hardly moved, so its last day says nothing about the next ones."
    s = next((s for s in o.spans if s.horizon == MAIN), o.spans[0])
    p = s.result.past
    if p.verdict == "short":
        return f"Too little price history of {o.symbol} to say what usually follows."
    if p.luck is None:
        n = f"only {p.n}" if p.n else "none"
        return f"Too few days like this to learn from: {n} in the stored history of {o.symbol}."
    if s.clear:
        way = "better" if s.result.guess.expect == "better" else "worse"
        return (
            f"After days like this {o.symbol} did {way} than usual over the next "
            f"{days_words(s.horizon)}, more than luck explains."
        )
    did = f"did better than {o.market}" if o.market else "went up"
    return (
        f"Days like this gave no clear direction: over the next {days_words(s.horizon)} "
        f"{o.symbol} {did} {s.ups} of {p.n} times."
    )


def range_words(o: Outlook, s: Span) -> str:
    beyond = f" beyond {o.market}" if o.market else ""
    return f"8 of 10 ordinary periods ended between {pct(s.low)} and {pct(s.high)}{beyond}"


def result_words(r: Reading) -> str:
    """What became of a reading."""
    if r.move is None:
        return (
            f"Running: {r.gone} of {r.horizon} trading {'day' if r.horizon == 1 else 'days'} over."
        )
    beyond = f" beyond {r.market}" if r.market else ""
    verdict = {True: "Right", False: "Wrong", None: "Not scored"}[r.right]
    return f"{verdict}: {pct(r.move)}{beyond} by {r.ended}."


def score_words(s: Score) -> str:
    if not s.done:
        return (
            "No reading has run its days yet, so nobody knows whether the AI is any good at this."
        )
    out = f"{s.right} of {s.done} finished readings were right; a coin gets half."
    if s.done < MIN_SCORED:
        return f"{out} It takes {MIN_SCORED} to say more."
    n = s.luck * 100
    luck = "fewer than 1" if n < 1 else f"{n:.0f}"
    tail = "That is more than luck explains so far." if s.luck <= hyp.ALPHA else "That can be luck."
    return f"{out} Out of 100 coins, {luck} would do as well. {tail}"


def reading_lines(r: Reading) -> list[str]:
    out = [
        f"{LEANS[r.lean]} {over_words(r.horizon)}, {r.confidence} confidence "
        f"({r.by}, {r.at[:10]}; an AI's opinion)",
        f"  Why: {r.why}",
    ]
    for name, words in (("In the price already?", r.priced), ("Against it:", r.against),
                        ("Watch for:", r.watch)):  # fmt: skip
        if words:
            out.append(f"  {name} {words}")
    if r.strange:
        out.append(f"  Numbers it was not given: {r.strange}. Treat them as invented.")
    return [*out, f"  {result_words(r)}"]


def lines(o: Outlook) -> list[str]:
    """What usually followed, as plain text; also what the AI is given."""
    if not o.spans:
        return [headline(o)]
    out = [f"After earlier days when {alike_words(o)}:"]
    for s in o.spans:
        out.append(f"  Next {days_words(s.horizon)}: {span_words(o, s)}")
        if s.low or s.high:
            out.append(f"    ({range_words(o, s)})")
    return out


def text(o: Outlook, found: Score) -> str:
    out = [f"What could come next: {o.symbol} after {o.day}", "", headline(o), ""]
    if o.spans:
        out += [*lines(o), ""]
    out += ["The AI's reading"]
    out += (
        [f"  {x}" for x in reading_lines(o.reading)]
        if o.reading
        else [f"  Not asked yet. `soberbull next {o.symbol} --ask` asks the provider you chose."]
    )
    out += ["", f"How its readings turned out: {score_words(found)}", "", NOTE]
    return "\n".join(out)
