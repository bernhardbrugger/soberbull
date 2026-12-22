"""Event study: what did a stock do, beyond what the market explains, around past events?

Descriptive, like the checks: it reports what happened after earlier events (filings, insider
purchases) and how often a result this strong comes out of chance. It never says what the next
event will do. Pure functions of closing prices and event dates; numpy and pandas only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HORIZONS = (1, 5)  # trading days, counted from the first bar on or after the event date
FIT_WINDOW = 120  # days before the event used to fit the market model
MIN_FIT = 30
MIN_EVENTS = 8  # fewer usable events than this are shown but never called unusual
ALPHA = 0.05  # shared across the horizons looked at (Bonferroni)
EXACT_UP_TO = 14  # exhaustive sign flips (2^14 = 16384) up to this many events
FLIPS = 20_000


@dataclass(frozen=True)
class HorizonResult:
    horizon: int
    n: int
    mean: float
    median: float
    share_positive: float
    p_value: float
    notable: bool


@dataclass(frozen=True)
class EventStudy:
    events: int  # distinct event dates given
    used: int  # events that entered at least the first horizon
    skipped: dict[str, int] = field(default_factory=dict)
    horizons: list[HorizonResult] = field(default_factory=list)
    threshold: float = ALPHA
    market_model: bool = True  # False: no benchmark, so returns are only centred on their mean


def sign_flip_p(values: np.ndarray, seed: int = 7) -> float:
    """Two-sided p-value for "the average is zero", by flipping the signs of the observations.

    Needs no distribution beyond symmetry around zero under the null. Exact for up to
    `EXACT_UP_TO` observations, otherwise `FLIPS` random flips with a fixed seed."""
    v = np.asarray(values, dtype=float)
    n = len(v)
    if n == 0:
        return float("nan")
    observed = abs(v.mean())
    if n <= EXACT_UP_TO:
        bits = (np.arange(2**n)[:, None] >> np.arange(n)) & 1
        means = np.abs(((2 * bits - 1) * v).mean(axis=1))
    else:
        rng = np.random.default_rng(seed)
        means = np.abs((rng.choice([-1.0, 1.0], size=(FLIPS, n)) * v).mean(axis=1))
    return float((means >= observed - 1e-12).mean())


def event_study(
    close: pd.Series,
    bench: pd.Series | None,
    dates,
    horizons: tuple[int, ...] = HORIZONS,
    fit_window: int = FIT_WINDOW,
    min_events: int = MIN_EVENTS,
) -> EventStudy:
    """Cumulative abnormal return over each horizon after each event date.

    Abnormal = the stock's return minus a single-factor market model (alpha and beta fitted on
    the `fit_window` days before the event, so nothing after it leaks in). The window starts on
    the first trading day on or after the event date; an event after the close therefore shows
    up in the second day, which the 5-day horizon covers. Events closer together than the longest
    horizon are dropped (overlapping windows would count the same days twice)."""
    rs = close.astype(float).pct_change()
    if bench is not None:
        rb = bench.astype(float).pct_change()
        both = pd.concat([rs, rb], axis=1, join="inner").dropna()
        both.columns = ["s", "b"]
    else:
        both = pd.DataFrame({"s": rs.dropna()})
        both["b"] = 0.0
    both_idx = pd.DatetimeIndex(both.index)
    idx = both_idx.tz_localize(None) if both_idx.tz is not None else both_idx
    s_all, b_all = both["s"].to_numpy(), both["b"].to_numpy()
    longest = max(horizons)

    days = sorted({pd.Timestamp(d).normalize().tz_localize(None) for d in dates})
    skipped = {"too early": 0, "too late": 0, "overlapping": 0}
    cars: dict[int, list[float]] = {h: [] for h in horizons}
    last_pos = -(10**9)
    used = 0
    for day in days:
        pos = int(idx.searchsorted(day))
        if pos + 1 > len(idx) or (day - idx[-1]).days > 7:
            skipped["too late"] += 1
            continue
        lo = max(0, pos - fit_window)
        if pos - lo < MIN_FIT:
            skipped["too early"] += 1
            continue
        if pos - last_pos < longest:
            skipped["overlapping"] += 1
            continue
        s, b = s_all[lo:pos], b_all[lo:pos]
        var_b = float(np.var(b, ddof=1))
        beta = float(np.cov(s, b, ddof=1)[0, 1] / var_b) if var_b > 0 else 0.0
        alpha = float(s.mean() - beta * b.mean())
        abnormal = s_all[pos:] - (alpha + beta * b_all[pos:])
        counted = False
        for h in horizons:
            if len(abnormal) >= h:
                cars[h].append(float(abnormal[:h].sum()))
                counted = True
        if counted:
            used += 1
            last_pos = pos
        else:
            skipped["too late"] += 1
    threshold = ALPHA / len(horizons)
    results = []
    for h in horizons:
        v = np.array(cars[h])
        if len(v) == 0:
            continue
        p = sign_flip_p(v)
        results.append(
            HorizonResult(
                horizon=h,
                n=len(v),
                mean=float(v.mean()),
                median=float(np.median(v)),
                share_positive=float((v > 0).mean()),
                p_value=p,
                notable=len(v) >= min_events and p <= threshold,
            )
        )
    return EventStudy(
        events=len(days),
        used=used,
        skipped={k: v for k, v in skipped.items() if v},
        horizons=results,
        threshold=threshold,
        market_model=bench is not None,
    )


def calibrate(
    n_sims: int = 300, seed: int = 3, days: int = 400, events: int = 12
) -> dict[str, float]:
    """How often does the study call pure noise unusual? Random events on random walks (normal
    and fat-tailed returns), the same procedure as for real events."""
    rng = np.random.default_rng(seed)
    index = pd.date_range("2025-01-01", periods=days + 1, freq="B")
    out = {}
    for kind in ("normal", "fat-tailed"):
        hits = 0
        for _ in range(n_sims):
            if kind == "normal":
                r = rng.normal(0, 0.012, (2, days))
            else:
                r = rng.standard_t(4, (2, days)) * 0.012 / np.sqrt(2)
            px = [
                pd.Series(100 * np.exp(np.concatenate([[0.0], np.cumsum(x)])), index=index)
                for x in r
            ]
            at = rng.choice(np.arange(130, days - 10), size=events, replace=False)
            study = event_study(px[0], px[1], index[at])
            hits += any(h.notable for h in study.horizons)
        out[kind] = hits / n_sims
    return out
