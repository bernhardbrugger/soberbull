"""The lab's arithmetic: take a price history apart, and test simple guesses the honest way.

Two things, both descriptive. `decompose` splits the daily movement into a slow trend, a weekday
pattern and the rest, and says what pure noise would show for each, so a pattern is never
announced that chance alone produces. `walk_forward` plays simple models through the past: each
day a model guesses the next day's change using only what came before, and is scored against
"tomorrow is like today" on days it never saw. The same test is repeated on shuffled copies of the
history (the same changes in random order, which destroys any real pattern in time), so the score
of each model comes with how often luck alone reaches it. No statistics library: numpy and pandas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import comb

import numpy as np
import pandas as pd

MIN_BARS = 250  # stored days needed before the lab says anything
TREND_DAYS = 21  # about a trading month: the window of the slow trend
DRIFT_DAYS = 60
CARRY_DAYS = 120  # days over which the pull of yesterday on today is measured
HABIT_WEEKS = 52
HABIT_MIN = 20  # same-weekday days needed before the weekday habit guesses
MAX_TEST = 750  # the most recent days that are scored
MIN_TEST = 100
SHUFFLES = 200
PERMUTATIONS = 1000
HORIZON = 5
SEED = 20261204  # fixed: the same history gives the same answer every time

MODELS = {
    "drift": "Recent average",
    "carry": "Yesterday's move",
    "habit": "Weekday habit",
}
TRIES = len(MODELS) + 2  # tried in all: three models for tomorrow, two over HORIZON days


def binomial_two_sided(hits: int, n: int) -> float:
    """Chance, for a fair coin flipped n times, of landing at least as far from n/2 as `hits`."""
    far = abs(hits - n / 2)
    return min(1.0, sum(comb(n, k) for k in range(n + 1) if abs(k - n / 2) >= far) / 2**n)


def _weekdays(index: pd.Index) -> np.ndarray:
    return pd.DatetimeIndex(index).dayofweek.to_numpy()


def log_returns(close: pd.Series) -> pd.Series:
    return np.log(close[close > 0]).diff().dropna()


# ── taking the history apart ────────────────────────────────────────────────────────────────


@dataclass
class Decomposition:
    price: pd.Series
    trend: pd.Series  # centred moving average of the log price, in price units; empty at the ends
    period: int  # 5 for markets that rest at weekends, 7 for those that do not
    weekday: dict[int, float] = field(default_factory=dict)  # mean daily change minus overall
    weekday_ci: dict[int, float] = field(default_factory=dict)  # half-width of the 95% range
    weekday_n: dict[int, int] = field(default_factory=dict)
    weekday_p: float = 1.0  # chance that shuffled weekdays show a pattern at least this strong
    shares: dict[str, float] = field(default_factory=dict)  # trend, weekday, noise
    noise_trend_share: float = 0.0  # what pure noise would show as "trend"


def _between_share(r: np.ndarray, groups: np.ndarray, n_groups: int) -> float:
    """Share of the variance of r that group means explain."""
    total = float(((r - r.mean()) ** 2).sum())
    if total <= 0:
        return 0.0
    counts = np.bincount(groups, minlength=n_groups).astype(float)
    sums = np.bincount(groups, weights=r, minlength=n_groups)
    ok = counts > 0
    means = sums[ok] / counts[ok]
    return float((counts[ok] * (means - r.mean()) ** 2).sum() / total)


def _trend_share(r: pd.Series) -> float:
    trend = r.rolling(TREND_DAYS, center=True, min_periods=TREND_DAYS).mean().dropna()
    base = r.loc[trend.index]
    return float(trend.var() / base.var()) if base.var() > 0 else 0.0


def decompose(close: pd.Series, rng: np.random.Generator | None = None) -> Decomposition:
    """Slow trend, weekday pattern and the rest, with what pure noise would show."""
    rng = rng or np.random.default_rng(SEED)
    close = close[close > 0].dropna()
    r = log_returns(close)
    weekend = (_weekdays(r.index) >= 5).mean() > 0.1
    period = 7 if weekend else 5
    log_price = np.log(close)
    trend = np.exp(log_price.rolling(TREND_DAYS, center=True, min_periods=TREND_DAYS).mean())
    out = Decomposition(close, trend.dropna(), period)

    days = _weekdays(r.index)
    values = r.to_numpy()
    overall = float(values.mean())
    for g in np.unique(days):
        v = values[days == g]
        out.weekday[int(g)] = float(v.mean() - overall)
        out.weekday_ci[int(g)] = (
            float(1.96 * v.std(ddof=1) / np.sqrt(len(v))) if len(v) > 1 else 0.0
        )
        out.weekday_n[int(g)] = int(len(v))
    observed = _between_share(values, days, 7)
    beaten = sum(
        _between_share(values, rng.permutation(days), 7) >= observed for _ in range(PERMUTATIONS)
    )
    out.weekday_p = (beaten + 1) / (PERMUTATIONS + 1)

    trend_r = r.rolling(TREND_DAYS, center=True, min_periods=TREND_DAYS).mean()
    keep = trend_r.notna()
    detrended = (r - trend_r)[keep]
    by_day = detrended.groupby(_weekdays(detrended.index)).transform("mean")
    noise = detrended - by_day
    total = float(r[keep].var())
    if total > 0:
        out.shares = {
            "trend": float(trend_r[keep].var() / total),
            "weekday": float(by_day.var() / total),
            "noise": float(noise.var() / total),
        }
    shuffled = [_trend_share(pd.Series(rng.permutation(values), index=r.index)) for _ in range(60)]
    out.noise_trend_share = float(np.median(shuffled))
    return out


# ── testing simple guesses ──────────────────────────────────────────────────────────────────


@dataclass
class ModelResult:
    key: str
    name: str
    skill: float  # 1 - squared error / that of "tomorrow is like today": above 0 beats it
    hit_rate: float  # how often the guessed direction was right
    hit_p: float  # chance that a coin does at least as far from half
    luck: float  # share of shuffled histories whose score was at least as good
    adjusted: float  # luck, scaled for the number of models tried
    beats: bool  # better than the baseline AND unlikely to be luck, counting every model tried


@dataclass
class WalkForward:
    days: int  # scored days
    first: pd.Timestamp
    last: pd.Timestamp
    results: list[ModelResult]
    shuffles: int
    horizon: int = 1  # days ahead each guess covers (the sum of that many daily changes)


def predictions(r: np.ndarray, weekday: np.ndarray) -> dict[str, np.ndarray]:
    """Each model's guess for r[t] from r[:t] only; NaN while a model has too little history."""
    n = len(r)
    cum = np.concatenate([[0.0], np.cumsum(r)])
    drift = np.full(n, np.nan)
    t = np.arange(DRIFT_DAYS, n)
    drift[t] = (cum[t] - cum[t - DRIFT_DAYS]) / DRIFT_DAYS
    carry = np.full(n, np.nan)  # how hard yesterday pulled on today, measured over CARRY_DAYS
    xy = np.concatenate([[0.0, 0.0], np.cumsum(r[:-1] * r[1:])]) if n > 1 else np.zeros(2)
    xx = np.concatenate([[0.0, 0.0], np.cumsum(r[:-1] ** 2)]) if n > 1 else np.zeros(2)
    t = np.arange(CARRY_DAYS + 1, n)
    with np.errstate(invalid="ignore", divide="ignore"):
        slope = (xy[t] - xy[t - CARRY_DAYS]) / (xx[t] - xx[t - CARRY_DAYS])
    carry[t] = slope * r[t - 1]
    habit = np.full(n, np.nan)
    for g in np.unique(weekday):
        where = np.flatnonzero(weekday == g)
        c = np.concatenate([[0.0], np.cumsum(r[where])])
        k = np.arange(len(where))
        lo = np.maximum(0, k - HABIT_WEEKS)
        count = k - lo
        with np.errstate(invalid="ignore", divide="ignore"):
            mean = (c[k] - c[lo]) / count
        mean[count < HABIT_MIN] = np.nan
        habit[where] = mean
    return {"drift": drift, "carry": carry, "habit": habit}


def _slope(r: np.ndarray) -> np.ndarray:
    """How hard yesterday pulled on today, measured over the CARRY_DAYS days before each day."""
    n = len(r)
    out = np.full(n, np.nan)
    if n <= CARRY_DAYS + 1:
        return out
    xy = np.concatenate([[0.0, 0.0], np.cumsum(r[:-1] * r[1:])])
    xx = np.concatenate([[0.0, 0.0], np.cumsum(r[:-1] ** 2)])
    t = np.arange(CARRY_DAYS + 1, n)
    with np.errstate(invalid="ignore", divide="ignore"):
        out[t] = (xy[t] - xy[t - CARRY_DAYS]) / (xx[t] - xx[t - CARRY_DAYS])
    return out


def predictions_ahead(r: np.ndarray, weekday: np.ndarray, h: int) -> dict[str, np.ndarray]:
    """Each model's guess for r[t] + ... + r[t+h-1] from r[:t] only; NaN while it has too little
    history or the days run out. With h = 1 this is the guess for the next day. The weekday habit
    only exists there: any h consecutive days of a week hold each weekday once, so its sum over
    several days says nothing about the weekday."""
    n = len(r)
    one = predictions(r, weekday)
    slope = _slope(r)
    prev = np.concatenate([[np.nan], r[:-1]])
    reach = np.zeros(n)  # yesterday's pull, carried on and fading: 1 + s + s^2 + ... over h days
    for j in range(h):
        reach += slope**j
    guesses = {"drift": one["drift"] * h, "carry": slope * prev * reach}
    if h == 1:
        guesses["habit"] = one["habit"]
    for g in guesses.values():
        g[n - h + 1 :] = np.nan
    return guesses


def _totals(r: np.ndarray, h: int) -> np.ndarray:
    """The sum of the next h changes at each day; NaN where fewer than h are left."""
    cum = np.concatenate([[0.0], np.cumsum(r)])
    out = np.full(len(r), np.nan)
    t = np.arange(len(r) - h + 1)
    out[t] = cum[t + h] - cum[t]
    return out


def _skills(r: np.ndarray, guesses: dict[str, np.ndarray], rows: np.ndarray) -> dict[str, float]:
    base = float((r[rows] ** 2).sum())
    if base <= 0:
        return {k: 0.0 for k in guesses}
    return {k: 1 - float(((r[rows] - g[rows]) ** 2).sum()) / base for k, g in guesses.items()}


def walk_forward(
    close: pd.Series,
    rng: np.random.Generator | None = None,
    horizon: int = 1,
    tried: int = len(MODELS),
) -> WalkForward | None:
    """Score each simple model on days it never saw, and on shuffled copies of the history.
    `tried` is how many guesses were tried in all (the luck figure is scaled by it)."""
    rng = rng or np.random.default_rng(SEED)
    r = log_returns(close)
    values = r.to_numpy()
    weekday = _weekdays(r.index)
    guesses = predictions_ahead(values, weekday, horizon)
    truth_all = _totals(values, horizon)
    ready = np.all([~np.isnan(g) for g in guesses.values()], axis=0)
    rows = np.flatnonzero(ready)[-MAX_TEST:]
    if len(rows) < MIN_TEST:
        return None
    real = _skills(truth_all, guesses, rows)
    ahead = {k: 0 for k in guesses}
    for _ in range(SHUFFLES):
        fake = rng.permutation(values)
        got = _skills(_totals(fake, horizon), predictions_ahead(fake, weekday, horizon), rows)
        for k in guesses:
            ahead[k] += got[k] >= real[k]
    results = []
    for k, name in MODELS.items():
        if k not in guesses:
            continue
        guess, truth = guesses[k][rows], truth_all[rows]
        moved = truth != 0
        hits = int((np.sign(guess[moved]) == np.sign(truth[moved])).sum())
        n = int(moved.sum())
        luck = (ahead[k] + 1) / (SHUFFLES + 1)
        adjusted = min(1.0, luck * tried)
        results.append(
            ModelResult(
                k, name, real[k], hits / n if n else 0.0,
                binomial_two_sided(hits, n) if n else 1.0,
                luck, adjusted, real[k] > 0 and adjusted < 0.05,
            )
        )  # fmt: skip
    return WalkForward(len(rows), r.index[rows[0]], r.index[rows[-1]], results, SHUFFLES, horizon)


def fan(close: pd.Series, horizon: int = HORIZON) -> pd.DataFrame:
    """The 10%, 50% and 90% change of history over 1..horizon days, applied to the last price.
    History's own spread, not a forecast: the centre is the price today."""
    lp = np.log(close[close > 0])
    last = float(close.iloc[-1])
    rows = []
    for k in range(1, horizon + 1):
        d = lp.diff(k).dropna().tail(MAX_TEST)
        if len(d) < 30:
            return pd.DataFrame(columns=["lo", "mid", "hi"])
        lo, hi = np.quantile(d, [0.1, 0.9])
        rows.append({"lo": last * np.exp(lo), "mid": last, "hi": last * np.exp(hi)})
    return pd.DataFrame(rows, index=range(1, horizon + 1))
