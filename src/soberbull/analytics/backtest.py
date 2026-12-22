"""Backtests of simple rules on one stored price history, with luck and the buy-and-hold baseline.

Six rules, fixed in advance and never tuned on the stock they are shown for: each says, at the
close of a day and from the days up to it, whether to hold the stock (1) or stay out (0). The
position decided at one close earns the next day's change, so nothing looks ahead. Every switch
costs a small fee. Each rule is judged against buying and holding, and against random timing:
the same pattern of days in and out, moved to a random place in the history. A rule that earns
what random timing earns found nothing; it was only invested while the market rose. Numbers
describe one history, once; they are not a promise.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

COST = 0.001  # per switch in or out, as a share of the position
WARMUP = 126  # days every rule needs before it can say anything (the longest looks back this far)
MIN_DAYS = 150  # scored days needed after the warm-up
SHIFTS = 1000  # random placements for the luck figure
SEED = 20261209

RULES = {
    "sma100": ("Above the 100-day average", "hold while the price is above its 100-day average"),
    "sma50": ("Above the 50-day average", "hold while the price is above its 50-day average"),
    "cross": (
        "Fast average above slow",
        "hold while the 20-day average is above the 50-day average",
    ),
    "momentum": ("Rose over six months", "hold while the price is above where it was 126 days ago"),
    "breakout": (
        "Breakout",
        "buy a close above the 100-day high, sell a close below the 50-day low",
    ),
    "oversold": (
        "Oversold bounce",
        "buy when the RSI falls under 30, sell when it is back above 50",
    ),
}


@dataclass
class Outcome:
    key: str
    name: str
    plain: str
    total: float  # total return over the scored days, after costs
    yearly: float  # the same as a yearly rate
    worst_fall: float  # deepest fall from a peak, as a negative share
    time_in: float  # share of days held
    switches: int
    equity: pd.Series  # growth of 100
    luck: float | None = None  # share of random placements that earned at least as much
    adjusted: float | None = None  # luck scaled for the number of rules tried
    halves: tuple[bool, bool] = (False, False)  # ahead of buy-and-hold in each half
    holds: bool = False


@dataclass
class Backtest:
    first: pd.Timestamp
    last: pd.Timestamp
    days: int
    hold: Outcome
    rules: list[Outcome] = field(default_factory=list)
    cost: float = COST


def _rsi(close: pd.Series, days: int = 14) -> np.ndarray:
    change = close.diff()
    gain = change.clip(lower=0).ewm(alpha=1 / days, adjust=False).mean()
    loss = (-change.clip(upper=0)).ewm(alpha=1 / days, adjust=False).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        return (100 - 100 / (1 + gain / loss)).to_numpy()


def signals(close: pd.Series) -> dict[str, np.ndarray]:
    """For each rule, 1.0 where it says hold at that day's close and 0.0 where it says stay out.
    Each value uses only the closes up to and including that day."""
    c = close.to_numpy(dtype=float)
    n = len(c)

    def above(mean: pd.Series) -> np.ndarray:
        return (close.to_numpy() > mean.to_numpy()).astype(float)

    out = {
        "sma100": above(close.rolling(100).mean()),
        "sma50": above(close.rolling(50).mean()),
        "cross": (close.rolling(20).mean().to_numpy() > close.rolling(50).mean().to_numpy()).astype(
            float
        ),
        "momentum": (c > close.shift(126).to_numpy()).astype(float),
    }
    breakout, oversold = np.zeros(n), np.zeros(n)
    rsi = _rsi(close)
    held_b = held_o = 0.0
    for t in range(n):
        if t >= 100:
            if held_b == 0.0 and c[t] > c[t - 100 : t].max():
                held_b = 1.0
            elif held_b == 1.0 and t >= 50 and c[t] < c[t - 50 : t].min():
                held_b = 0.0
        breakout[t] = held_b
        if not np.isnan(rsi[t]):
            if held_o == 0.0 and rsi[t] < 30:
                held_o = 1.0
            elif held_o == 1.0 and rsi[t] > 50:
                held_o = 0.0
        oversold[t] = held_o
    out["breakout"], out["oversold"] = breakout, oversold
    return out


def _log_growth(held: np.ndarray, r: np.ndarray, cost: float) -> np.ndarray:
    """Log growth of holding `held` (1 or 0 per day, last axis) through the day changes r, with
    a cost on each switch. Works on one series or on a stack of them."""
    before = np.concatenate([np.zeros(held.shape[:-1] + (1,)), held[..., :-1]], axis=-1)
    return np.log1p(held * r - cost * np.abs(held - before)).sum(axis=-1)


def _outcome(key: str, name: str, plain: str, held, r, index, cost, ppy) -> Outcome:
    before = np.concatenate([[0.0], held[:-1]])
    net = held * r - cost * np.abs(held - before)
    equity = pd.Series(100 * np.cumprod(1 + net), index=index)
    total = float(equity.iloc[-1] / 100 - 1)
    years = len(r) / ppy
    peak = equity.cummax()
    return Outcome(
        key, name, plain, total,
        float((1 + total) ** (1 / years) - 1) if total > -1 else -1.0,
        float((equity / peak - 1).min()), float(held.mean()), int(np.abs(held - before).sum()),
        equity,
    )  # fmt: skip


def run(
    close: pd.Series,
    periods_per_year: int = 252,
    cost: float = COST,
    rng: np.random.Generator | None = None,
    own: dict[str, tuple[str, str, np.ndarray]] | None = None,
    trials: int | None = None,
) -> Backtest | None:
    """Every rule and buy-and-hold over the same days; None when the history is too short.

    `own` replaces the six rules with positions you bring: key -> (name, plain words, 1 or 0 for
    each close of `close`, decided at that close). `trials` is how many things were tried in all
    (the luck figure is scaled by it); it defaults to the number judged here."""
    rng = rng or np.random.default_rng(SEED)
    close = close[close > 0].dropna()
    if own is None:
        pos = signals(close)
        candidates = {k: (n, p, pos[k]) for k, (n, p) in RULES.items()}
    else:
        candidates = own
    count = trials or len(candidates)
    start = WARMUP + 1  # the first day whose position was decided by a rule that could speak
    r_all = close.pct_change().to_numpy()
    r = r_all[start:]
    index = close.index[start:]
    if len(r) < MIN_DAYS:
        return None
    hold = _outcome("hold", "Buy and hold", "stay invested the whole time", np.ones(len(r)), r,
                    index, cost, periods_per_year)  # fmt: skip
    result = Backtest(index[0], index[-1], len(r), hold, [], cost)
    n = len(r)
    shifts = rng.integers(20, n - 20, SHIFTS)
    where = (np.arange(n)[None, :] - shifts[:, None]) % n
    half = n // 2
    for key, (name, plain, positions) in candidates.items():
        held = positions[WARMUP : len(close) - 1]  # decided at the previous close
        out = _outcome(key, name, plain, held, r, index, cost, periods_per_year)
        real = float(_log_growth(held, r, cost))
        random = _log_growth(held[where], r, cost)
        out.luck = (int((random >= real).sum()) + 1) / (SHIFTS + 1)
        out.adjusted = min(1.0, out.luck * count)
        out.halves = (
            float(_log_growth(held[:half], r[:half], cost))
            > float(_log_growth(np.ones(half), r[:half], cost)),
            float(_log_growth(held[half:], r[half:], cost))
            > float(_log_growth(np.ones(n - half), r[half:], cost)),
        )
        out.holds = out.total > hold.total and out.adjusted < 0.05 and all(out.halves)
        result.rules.append(out)
    return result
