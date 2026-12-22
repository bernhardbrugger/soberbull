"""One guess about a stock, tested on its past and then on the days after it was written.

A guess has a fixed form: when this happens (a fall of 3%, an insider purchase, ...), the stock
does better (or worse) than usual over the next days. The list of things that can happen is fixed
here, so a guess is always something a computer can check. A case starts at the close of the day
it happened, when it could be known, and ends some trading days later; cases never overlap. Their
average is compared with the stock's usual move over as many days, and with the same number of
days picked at random: when random days often do as well, the guess found nothing.

Two periods are judged apart. The past, up to the day the guess was written, is where it came
from, so it proves little. The days after it are the real test: nobody had seen them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from .technicals import rsi_series

MIN_CASES = 8  # fewer than this are shown but never judged
MIN_POOL = 60  # days needed before "usual" means anything
DRAWS = 2000
ALPHA = 0.05
SEED = 20261222
MAX_HORIZON = 60
EXPECT = ("better", "worse")
AGAINST = ("usual", "market")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class Num:
    label: str
    default: float
    low: float
    high: float


_SIZE = Num("Percent", 3, 0.5, 50)
_OVER = Num("Days", 1, 1, 60)


@dataclass(frozen=True)
class Kind:
    id: str
    menu: str  # how it reads in the list to pick from
    plain: str  # how it reads in the sentence, with {x} and {n}
    x: Num | None = None
    n: Num | None = None
    needs: str = "close"  # "volume", "market" or "events": what must be stored


KINDS = {
    k.id: k
    for k in (
        Kind("fall", "It falls by X% or more over N days", "falls by {x}% or more {over}",
             _SIZE, _OVER),
        Kind("rise", "It rises by X% or more over N days", "rises by {x}% or more {over}",
             _SIZE, _OVER),
        Kind("down_days", "It falls N days in a row", "falls {n} days in a row",
             n=Num("Days", 3, 2, 10)),
        Kind("up_days", "It rises N days in a row", "rises {n} days in a row",
             n=Num("Days", 3, 2, 10)),
        Kind("high", "It closes higher than in the N days before",
             "closes higher than in the {n} days before",
             n=Num("Days", 60, 10, 250)),
        Kind("low", "It closes lower than in the N days before",
             "closes lower than in the {n} days before",
             n=Num("Days", 60, 10, 250)),
        Kind("above", "It climbs above its N-day average", "climbs above its {n}-day average",
             n=Num("Days", 50, 5, 200)),
        Kind("below", "It drops below its N-day average", "drops below its {n}-day average",
             n=Num("Days", 50, 5, 200)),
        Kind("rsi_low", "Its RSI drops under X", "has an RSI that drops under {x}",
             Num("Level", 30, 5, 50)),
        Kind("rsi_high", "Its RSI climbs over X", "has an RSI that climbs over {x}",
             Num("Level", 70, 50, 95)),
        Kind("volume", "It trades at least X times its usual volume",
             "trades at least {x} times its usual volume", Num("Times", 2, 1.2, 20),
             needs="volume"),
        Kind("weekday", "The day is weekday N (1 is Monday)", "ends a {day}",
             n=Num("Weekday, 1 is Monday", 1, 1, 7)),
        Kind("market_fall", "The market falls by X% or more over N days",
             "sees its market fall by {x}% or more {over}", Num("Percent", 1.5, 0.5, 50), _OVER,
             needs="market"),
        Kind("market_rise", "The market rises by X% or more over N days",
             "sees its market rise by {x}% or more {over}", Num("Percent", 1.5, 0.5, 50), _OVER,
             needs="market"),
        Kind("insider_buy", "Insiders report a purchase", "has insiders reporting a purchase",
             needs="events"),
        Kind("insider_sell", "Insiders report a sale", "has insiders reporting a sale",
             needs="events"),
        Kind("earnings", "It reports quarterly results", "reports quarterly results",
             needs="events"),
        Kind("filing", "It files anything with the SEC", "files anything with the SEC",
             needs="events"),
    )
}  # fmt: skip


def _short(v: float) -> str:
    return f"{v:g}"


@dataclass(frozen=True)
class Guess:
    symbol: str
    kind: str
    expect: str = "better"
    horizon: int = 5
    against: str = "usual"
    x: float | None = None
    n: int | None = None

    @property
    def when(self) -> str:
        k = KINDS[self.kind]
        n = self.n or 1
        over = "in a day" if n == 1 else f"over {n} days"
        day = WEEKDAYS[(n - 1) % 7]
        return k.plain.format(x=_short(self.x or 0), n=n, over=over, day=day)

    @property
    def sentence(self) -> str:
        days = "day" if self.horizon == 1 else f"{self.horizon} days"
        than = "usual" if self.against == "usual" else "usual against its market"
        return (
            f"When {self.symbol} {self.when}, it does {self.expect} than {than} over the "
            f"next {days}."
        )

    @property
    def key(self) -> str:
        """The same guess always has the same key; any changed number is another guess."""
        x = "" if self.x is None else _short(self.x)
        n = "" if self.n is None else str(self.n)
        return f"guess:{self.symbol}:{self.kind}:{x}:{n}:{self.expect}:{self.against}"


def make(symbol: str, kind: str, x: object = None, n: object = None, expect: str = "better",
         horizon: object = 5, against: str = "usual") -> Guess:  # fmt: skip
    """A checked guess. An empty number takes the usual value; anything outside its range is
    refused with the reason, never bent into it."""
    if kind not in KINDS:
        raise ValueError("Pick one of the listed events.")
    if expect not in EXPECT:
        raise ValueError("Say whether you expect it to do better or worse than usual.")
    if against not in AGAINST:
        raise ValueError("Compare with its usual move or with the market.")
    k = KINDS[kind]
    size = _number(x, k.x)
    span = _number(n, k.n, whole=True)
    days = _number(horizon, Num("Days afterwards", 5, 1, MAX_HORIZON), whole=True)
    return Guess(symbol, kind, expect, int(days or 5), against, size,
                 None if span is None else int(span))  # fmt: skip


def _number(value: object, allowed: Num | None, whole: bool = False) -> float | None:
    if allowed is None:
        return None
    if value is None or str(value).strip() == "":
        return float(allowed.default)
    try:
        v = float(str(value).strip().replace(",", ".").rstrip("%"))
    except ValueError:
        raise ValueError(f"{allowed.label}: {str(value)[:20]!r} is not a number.") from None
    if not allowed.low <= v <= allowed.high or (whole and v != int(v)):
        what = "a whole number " if whole else ""
        raise ValueError(
            f"{allowed.label}: use {what}from {_short(allowed.low)} to {_short(allowed.high)}."
        )
    return round(v, 2)


# ── when did it happen ────────────────────────────────────────────────────────────────────────


def happened(
    g: Guess,
    close: pd.Series,
    volume: pd.Series | None = None,
    market: pd.Series | None = None,
    dates: Iterable[str] = (),
) -> tuple[np.ndarray, int]:
    """For each close, whether the event happened that day (known at that close), and the first
    position from which it could have been seen at all."""
    c = close.to_numpy(dtype=float)
    size, n = (g.x or 0.0) / 100, int(g.n or 1)
    none = np.zeros(len(c), dtype=bool)

    def moved(s: pd.Series) -> np.ndarray:
        return (s / s.shift(n) - 1).to_numpy(dtype=float)

    def crossed(now: np.ndarray, start: int) -> tuple[np.ndarray, int]:
        out = now.copy()
        out[1:] &= ~now[:-1]
        out[: start + 1] = False
        return out, start + 1

    with np.errstate(invalid="ignore"):
        if g.kind == "fall":
            return moved(close) <= -size + 1e-12, n
        if g.kind == "rise":
            return moved(close) >= size - 1e-12, n
        if g.kind in ("down_days", "up_days"):
            step = close.diff()
            right = (step < 0) if g.kind == "down_days" else (step > 0)
            return (right.astype(float).rolling(n).sum() == n).to_numpy(), n
        if g.kind == "high":
            return (close > close.shift(1).rolling(n).max()).to_numpy(), n
        if g.kind == "low":
            return (close < close.shift(1).rolling(n).min()).to_numpy(), n
        if g.kind in ("above", "below"):
            mean = close.rolling(n).mean().to_numpy()
            return crossed(c > mean if g.kind == "above" else c < mean, n - 1)
        if g.kind in ("rsi_low", "rsi_high"):
            rsi = rsi_series(close).reindex(close.index).to_numpy()
            return crossed(rsi < g.x if g.kind == "rsi_low" else rsi > g.x, 14)
        if g.kind == "volume":
            if volume is None:
                return none, len(c)
            v = volume.reindex(close.index).astype(float)
            usual = v.shift(1).rolling(60).median()
            return ((v >= (g.x or 0) * usual) & (usual > 0)).to_numpy(), 60
        if g.kind == "weekday":
            return np.asarray(pd.DatetimeIndex(close.index).dayofweek == n - 1), 0
        if g.kind in ("market_fall", "market_rise"):
            if market is None:
                return none, len(c)
            m = moved(market.reindex(close.index))
            hit = m <= -size + 1e-12 if g.kind == "market_fall" else m >= size - 1e-12
            seen = np.flatnonzero(~np.isnan(m))
            return hit, int(seen[0]) if len(seen) else len(c)
    out = none  # dated events: the first trading day on or after the date
    index = pd.DatetimeIndex(close.index)
    for d in dates:
        day = pd.Timestamp(d)
        at = int(index.searchsorted(day))
        if day >= index[0] and at < len(index) and (index[at] - day).days <= 7:
            out[at] = True
    first = np.flatnonzero(out)
    return out, int(first[0]) if len(first) else len(c)


# ── what came after ───────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Case:
    day: str  # the day it happened
    move: float  # what the stock did afterwards (minus the market, when compared with it)
    beyond: float  # the same minus its usual move
    since: bool  # after the guess was written


@dataclass(frozen=True)
class Period:
    """One period judged on its own."""

    days: int = 0  # days a case could have started on
    n: int = 0
    mean: float = 0.0
    usual: float = 0.0
    right: int = 0  # cases that went the expected way, beyond the usual move
    luck: float | None = None  # share of random picks that did at least as well
    halves: bool = False  # the expected way in the earlier and in the later half
    verdict: str = "few"  # "short", "few", "other", "luck" or "held"


@dataclass
class Result:
    guess: Guess
    past: Period = field(default_factory=Period)
    since: Period = field(default_factory=Period)
    cases: list[Case] = field(default_factory=list)
    first: str = ""
    written: str = ""  # the last close that was known when it was written
    last: str = ""
    trials: int = 1
    adjusted: float | None = None  # the past's luck, scaled by the number of guesses tried
    running: int = 0  # happened, but the days afterwards are not over


def _apart(positions: np.ndarray, gap: int) -> list[int]:
    out: list[int] = []
    for p in positions:
        if not out or p - out[-1] >= gap:
            out.append(int(p))
    return out


def _strength(rows: np.ndarray) -> np.ndarray:
    """Average over its own spread, per row: a wild few days are no stronger than calm ones."""
    spread = rows.std(axis=-1, ddof=1)
    return rows.mean(axis=-1) / np.maximum(spread, 1e-12)


def _luck(pool: np.ndarray, picked: np.ndarray, gap: int) -> float:
    """How often the same number of random days, as far apart, look at least as strong."""
    k, room = len(picked), len(pool) - (len(picked) - 1) * (gap - 1)
    rng = np.random.default_rng(SEED)
    order = np.argpartition(rng.random((DRAWS, room)), k - 1, axis=1)[:, :k]
    order.sort(axis=1)
    rows = pool[order + np.arange(k) * (gap - 1)]
    real = _strength(picked[None, :])[0]
    return (int((_strength(rows) >= real - 1e-12).sum()) + 1) / (DRAWS + 1)


def _judge(pool: np.ndarray, at: list[int], sign: int, gap: int, usual: float | None) -> Period:
    """`pool` holds the move that followed each day of the period; `at` the days that count."""
    if usual is None:
        if len(pool) < MIN_POOL:
            return Period(len(pool), len(at), verdict="short")
        usual = float(pool.mean())
    n = len(at)
    if not n:
        return Period(len(pool), 0, usual=usual)
    beyond = sign * (pool[at] - usual)
    base = Period(len(pool), n, float(pool[at].mean()), usual, int((beyond > 0).sum()))
    if n < MIN_CASES:
        return base
    half = n // 2
    halves = bool(beyond[:half].mean() > 0 and beyond[half:].mean() > 0)
    luck = _luck(sign * (pool - usual), beyond, gap)
    return replace(base, luck=luck, halves=halves,
                   verdict="other" if beyond.mean() <= 0 else "luck")  # fmt: skip


def _passes(p: Period, luck: float) -> Period:
    ok = p.verdict == "luck" and p.halves and luck <= ALPHA
    return replace(p, verdict="held") if ok else p


def test(
    g: Guess,
    close: pd.Series,
    written: str = "",
    volume: pd.Series | None = None,
    market: pd.Series | None = None,
    dates: Iterable[str] = (),
    trials: int = 1,
) -> Result:
    """Judge one guess. `written` is the last day known when it was written (empty: today, so
    everything is past). `trials` is how many guesses were tried on this stock in all."""
    close = close[close > 0].dropna().astype(float)
    h = g.horizon
    if g.against == "market" or KINDS[g.kind].needs == "market":
        if market is None:
            return Result(g, Period(verdict="nomarket"), trials=trials)
        both = pd.concat([close, market.dropna().astype(float)], axis=1, join="inner").dropna()
        close, market = both.iloc[:, 0], both.iloc[:, 1]
    if len(close) <= h + 1:
        return Result(g, Period(verdict="short"), trials=trials)
    index = pd.DatetimeIndex(close.index)
    hit, first = happened(g, close, volume, market, dates)
    move = (close.shift(-h) / close - 1).to_numpy()[: len(close) - h]
    if g.against == "market" and market is not None:
        move = move - (market.shift(-h) / market - 1).to_numpy()[: len(close) - h]
    known = index[index <= pd.Timestamp(written)] if written else index
    at = max(len(known) - 1, 0)  # the last close known when it was written
    sign = 1 if g.expect == "better" else -1
    all_days = np.flatnonzero(hit)

    end = max(at - h + 1, 0)  # a past case had ended by then
    first = min(first, end)
    old = _apart(all_days[(all_days >= first) & (all_days < end)], h)
    past = _judge(move[first:end], [p - first for p in old], sign, h, None)
    adjusted = None if past.luck is None else min(1.0, past.luck * max(trials, 1))
    if adjusted is not None:
        past = _passes(past, adjusted)

    later = _apart(all_days[(all_days >= at) & (all_days < len(move))], h) if written else []
    fresh = move[at:]
    usual = past.usual if len(fresh) < MIN_POOL else None
    since = _judge(fresh, [p - at for p in later], sign, h, usual) if written else Period()
    if since.luck is not None:
        since = _passes(since, since.luck)  # one guess, fixed before these days: nothing to scale

    def case(p: int, base: float, new: bool) -> Case:
        return Case(f"{index[p]:%Y-%m-%d}", float(move[p]), float(move[p] - base), new)

    cases = [case(p, past.usual, False) for p in old] + [case(p, since.usual, True) for p in later]
    open_days = all_days[all_days >= len(move)]
    return Result(
        g, past, since, cases, f"{index[0]:%Y-%m-%d}", f"{index[at]:%Y-%m-%d}",
        f"{index[-1]:%Y-%m-%d}", max(trials, 1), adjusted, len(_apart(open_days, h)),
    )  # fmt: skip


def noise(n: int, rng: np.random.Generator, calm: bool = False) -> np.ndarray:
    """Daily changes without any pattern; unless `calm`, with fat tails and wild phases."""
    if calm:
        return rng.normal(0.0004, 0.012, n)
    vol, out = 0.012, np.empty(n)
    shocks = rng.standard_t(5, n) / np.sqrt(5 / 3)
    for i in range(n):
        out[i] = 0.0004 + vol * shocks[i]
        vol = np.sqrt(0.0000022 + 0.10 * (out[i] - 0.0004) ** 2 + 0.885 * vol**2)
    return np.clip(out, -0.4, 0.4)


def calibrate(guesses: list[Guess], sims: int = 200, days: int = 750, seed: int = 5) -> dict:
    """How often pure noise looks like a find: per guess, the share of random price histories
    whose luck figure is at most `ALPHA`, and the share that is called "held"."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2022-01-03", periods=days)
    low, held, judged = (dict.fromkeys(guesses, 0) for _ in range(3))
    for _ in range(sims):
        close = pd.Series(100 * np.cumprod(1 + noise(days, rng)), index=index)
        for g in guesses:
            r = test(g, close)
            if r.past.luck is not None:
                judged[g] += 1
                low[g] += r.past.luck <= ALPHA
                held[g] += r.past.verdict == "held"
    return {
        g: (judged[g], low[g] / max(judged[g], 1), held[g] / max(judged[g], 1)) for g in guesses
    }
