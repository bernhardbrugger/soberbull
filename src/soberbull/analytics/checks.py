"""Descriptive checks on a price series: what the data says about the past, never what comes next.

Each check is a pure function of closing prices (and optionally a benchmark) and returns a plain
sentence plus the numbers behind it. `notable` only means "unusual against the symbol's own
recent history"; it is not a signal. Statistical tests that scan many possibilities say so.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

import numpy as np
import pandas as pd

ANNUAL_DAYS = 252
DISCLAIMER = "Describes the past; not a forecast and not a signal."

# What counts as unusual is chosen so that each check flags pure noise (independent daily returns,
# normal or fat-tailed) in about 5% of series: the 95th percentile of its statistic under noise,
# measured by `calibrate()` below. Rough thresholds tried first (t of 4, z of 3, the 90th
# percentile) flagged noise in 0.3%, 1% and 23% of series, which made the labels meaningless.
CHANCE_RATE = 0.05
CHANGE_POINT_T = 3.1
CORRELATION_Z = 2.1
VOLATILITY_EXTREME = 0.99  # at or above this percentile, or at or below one minus it


FLAGGING = ("change_point", "correlation_break", "volatility_regime")  # range_profile never flags


@dataclass(frozen=True)
class CheckResult:
    id: str
    title: str
    text: str
    notable: bool = False
    ok: bool = True  # False: not enough data to judge
    data: dict = field(default_factory=dict)


def _returns(close: pd.Series) -> pd.Series:
    return cast(pd.Series, np.log(close.astype(float))).diff().dropna()


def _short(check_id: str, title: str, need: int, have: int) -> CheckResult:
    return CheckResult(
        check_id, title, f"Not enough history: needs {need} daily returns, has {have}.", ok=False
    )


def change_point(close: pd.Series, window: int = 120, min_segment: int = 15) -> CheckResult:
    """Did the average daily return change at some point in the last `window` days? One split
    is chosen where the two halves differ most (Welch t). Because every split point is tried, a
    t of about 4 is less rare than it looks: treat it as a prompt to look at the chart."""
    title = "Change in the average return"
    r = _returns(close).tail(window)
    if len(r) < 2 * min_segment + 5:
        return _short("change_point", title, 2 * min_segment + 5, len(r))
    values = r.to_numpy()
    best_k, best_t = None, 0.0
    for k in range(min_segment, len(values) - min_segment + 1):
        a, b = values[:k], values[k:]
        se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
        t = (b.mean() - a.mean()) / se if se > 0 else 0.0
        if abs(t) > abs(best_t):
            best_k, best_t = k, t
    if best_k is None:
        return _short("change_point", title, 2 * min_segment + 5, len(r))
    when = r.index[best_k]
    before, after = values[:best_k].mean() * 100, values[best_k:].mean() * 100
    notable = abs(best_t) >= CHANGE_POINT_T
    tries = len(values) - 2 * min_segment + 1
    text = (
        f"Average daily return was {before:+.2f}% up to {when:%Y-%m-%d} and {after:+.2f}% since "
        f"(t = {best_t:+.1f}, the best of {tries} split points"
        + (
            "; pure noise gives a split this strong in about 5% of series)."
            if notable
            else "; nothing unusual)."
        )
    )
    data = {"date": f"{when:%Y-%m-%d}", "before": before, "after": after, "t": best_t}
    return CheckResult("change_point", title, text, notable, data=data)


def correlation_break(
    close: pd.Series, bench: pd.Series | None, recent: int = 20, base: int = 120, name: str = ""
) -> CheckResult:
    """Is the recent co-movement with the benchmark unlike the one before? Fisher z-test of the
    last `recent` days against the `base` days before them."""
    title = "Co-movement with the benchmark"
    if bench is None:
        return CheckResult("correlation_break", title, "No benchmark in the store.", ok=False)
    both = pd.concat([_returns(close), _returns(bench)], axis=1, join="inner").dropna()
    both.columns = ["s", "b"]
    if len(both) < recent + base // 2:
        return _short("correlation_break", title, recent + base // 2, len(both))
    last = both.tail(recent)
    prior = both.iloc[max(0, len(both) - recent - base) : len(both) - recent]
    r1, r2 = last["s"].corr(last["b"]), prior["s"].corr(prior["b"])
    if not (np.isfinite(r1) and np.isfinite(r2)):
        return CheckResult(
            "correlation_break", title, "Correlation undefined (flat prices).", ok=False
        )
    clip = lambda x: max(-0.999, min(0.999, x))  # noqa: E731
    z = (math.atanh(clip(r1)) - math.atanh(clip(r2))) / math.sqrt(
        1 / (len(last) - 3) + 1 / (len(prior) - 3)
    )
    notable = abs(z) >= CORRELATION_Z
    bench_name = name or "the benchmark"
    text = (
        f"Correlation with {bench_name}: {r1:.2f} over the last {len(last)} days against {r2:.2f} "
        f"over the {len(prior)} days before (z = {z:+.1f}"
        + ("; the link has changed noticeably)." if notable else "; about as before).")
    )
    return CheckResult(
        "correlation_break", title, text, notable, data={"recent": r1, "base": r2, "z": z}
    )


def volatility_regime(close: pd.Series, window: int = 20, history: int = 250) -> CheckResult:
    """How wild is the last `window` days against all earlier windows of the same length?"""
    title = "Volatility regime"
    r = _returns(close)
    if len(r) < window + 60:
        return _short("volatility_regime", title, window + 60, len(r))
    rolling = r.rolling(window).std(ddof=1).dropna()
    now = float(rolling.iloc[-1])
    past = rolling.iloc[max(0, len(rolling) - history) : -1]
    pct = float((past < now).mean())
    annual = now * math.sqrt(ANNUAL_DAYS) * 100
    high, low = pct >= VOLATILITY_EXTREME, pct <= 1 - VOLATILITY_EXTREME
    notable = high or low
    label = "high" if high else "low" if low else "ordinary"
    text = (
        f"{window}-day volatility is {annual:.0f}% a year, higher than {pct * 100:.0f}% of the "
        f"{len(past)} earlier {window}-day windows ({label})."
    )
    return CheckResult(
        "volatility_regime", title, text, notable, data={"annualised": annual, "percentile": pct}
    )


def range_profile(close: pd.Series, history: int = 250) -> CheckResult:
    """The past distribution of daily moves: how often it lost more than 2%, the 5th percentile
    day and the extremes. A description of what happened, not a risk forecast."""
    title = "Daily moves, past year"
    r = _returns(close).tail(history)
    if len(r) < 60:
        return _short("range_profile", title, 60, len(r))
    simple = np.expm1(r)
    worst, best = simple.idxmin(), simple.idxmax()
    p05 = -simple.quantile(0.05) * 100
    text = (
        f"Over the last {len(r)} days: 5% of days lost more than {p05:.1f}%, "
        f"{(simple < -0.02).mean() * 100:.0f}% of days lost more than 2%; worst day "
        f"{simple.min() * 100:+.1f}% ({worst:%Y-%m-%d}), best {simple.max() * 100:+.1f}% "
        f"({best:%Y-%m-%d})."
    )
    data = {
        "p05": float(simple.quantile(0.05)),
        "worst": float(simple.min()),
        "best": float(simple.max()),
    }
    return CheckResult("range_profile", title, text, False, data=data)


# id -> (title, function taking the symbol's closes and the benchmark closes)
REGISTRY: dict[str, tuple[str, Callable[..., CheckResult]]] = {
    "change_point": ("Change in the average return", lambda c, b, n: change_point(c)),
    "correlation_break": (
        "Co-movement with the benchmark",
        lambda c, b, n: correlation_break(c, b, name=n),
    ),
    "volatility_regime": ("Volatility regime", lambda c, b, n: volatility_regime(c)),
    "range_profile": ("Daily moves, past year", lambda c, b, n: range_profile(c)),
}


def run_all(
    close: pd.Series, bench: pd.Series | None = None, bench_name: str = ""
) -> list[CheckResult]:
    """Every registered check on one symbol, in a fixed order."""
    return [fn(close, bench, bench_name) for _, fn in REGISTRY.values()]


def _noise_prices(returns: np.ndarray) -> pd.Series:
    index = pd.date_range("2025-01-01", periods=len(returns) + 1, freq="D")
    return pd.Series(100 * np.exp(np.concatenate([[0.0], np.cumsum(returns)])), index=index)


def calibrate(n: int = 300, seed: int = 11, days: int = 300) -> dict[str, dict[str, float]]:
    """How often does each check flag pure noise? Draws `n` pairs of series of independent daily
    returns (normal, and fat-tailed Student-t with 4 degrees of freedom, same scale) and returns
    the share flagged per check and kind of noise. The thresholds above aim for `CHANCE_RATE`."""
    out: dict[str, dict[str, float]] = {}
    for kind in ("normal", "fat-tailed"):
        rng = np.random.default_rng(seed)

        def draw(rng=rng, kind=kind) -> np.ndarray:
            if kind == "normal":
                return rng.normal(0, 0.012, days)
            return rng.standard_t(4, days) * 0.012 / math.sqrt(2)

        flags = {"change_point": 0, "correlation_break": 0, "volatility_regime": 0}
        for _ in range(n):
            s, b = _noise_prices(draw()), _noise_prices(draw())
            flags["change_point"] += change_point(s).notable
            flags["correlation_break"] += correlation_break(s, b).notable
            flags["volatility_regime"] += volatility_regime(s).notable
        out[kind] = {k: v / n for k, v in flags.items()}
    return out
