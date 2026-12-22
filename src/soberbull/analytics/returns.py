from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class MoveStats:
    day: pd.Timestamp
    ret: float
    z: float
    percentile: float
    volume_ratio: float


def key_moments(
    close: pd.Series,
    days: int = 250,
    top: int = 3,
    min_z: float = 3.0,
    lookback: int = 60,
    min_change: float = 0.015,
) -> list[tuple[pd.Timestamp, float, float]]:
    """The days of the last `days` bars that moved most against what was usual before them:
    (day, change, z) with z measured as in `move_stats` (the change over the standard deviation
    of the `lookback` days before it). Only days with |z| of at least `min_z` count, at most
    `top` of them, the largest first; a change under `min_change` is never named, however calm
    the days before it were (a stablecoin's wiggle is not news). Pure noise has such days too,
    now and then: the list says which days were large, not that anything was behind them."""
    ret = close.dropna().pct_change()
    vol = ret.rolling(lookback).std(ddof=1).shift(1)
    z = (ret / vol.where(vol > 0)).tail(days).dropna()
    z = z[ret.loc[z.index].abs() >= min_change]
    big = z[z.abs() >= min_z].abs().sort_values(ascending=False).head(top)
    return [(pd.Timestamp(d), float(ret.loc[d]), float(z.loc[d])) for d in big.index]


def _pos(index: pd.Index, day: pd.Timestamp) -> int:
    if day not in index:
        raise ValueError(f"no bar for {day.date()} (market closed or date out of range)")
    return int(cast(int, index.get_loc(day)))


def move_stats(
    df: pd.DataFrame, day: pd.Timestamp, lookback: int = 60, history: int = 500
) -> MoveStats:
    """How unusual was the move on `day`, judged only by data before that day."""
    pos = _pos(df.index, day)
    if pos < lookback + 1:
        raise ValueError(f"need {lookback + 1} bars before the day, have {pos}")
    ret = df["close"].pct_change()
    r = float(ret.iloc[pos])
    vol = float(ret.iloc[pos - lookback : pos].std(ddof=1))
    prior = ret.iloc[max(1, pos - history) : pos].dropna()
    z = r / vol if vol > 0 else float("nan")
    pct = float((prior.abs() < abs(r)).mean()) if len(prior) else float("nan")
    med = float(df["volume"].iloc[max(0, pos - 20) : pos].median())
    vr = float(df["volume"].iloc[pos] / med) if med > 0 else float("nan")
    return MoveStats(day=day, ret=r, z=z, percentile=pct, volume_ratio=vr)


def abnormal_return(
    stock: pd.Series, bench: pd.Series, day: pd.Timestamp, window: int = 120
) -> dict[str, float]:
    """Single-factor market model fitted on the `window` days before `day` (no lookahead)."""
    pos = _pos(stock.index, day)
    s = stock.iloc[max(1, pos - window) : pos]
    b = bench.reindex(s.index)
    ok = s.notna() & b.notna()
    if int(ok.sum()) < 30:
        raise ValueError("fewer than 30 overlapping days to fit the market model")
    sv, bv = s[ok].to_numpy(), b[ok].to_numpy()
    var_b = float(np.var(bv, ddof=1))
    beta = float(np.cov(sv, bv, ddof=1)[0, 1] / var_b) if var_b > 0 else 0.0
    alpha = float(sv.mean() - beta * bv.mean())
    if day not in bench.index or pd.isna(bench.loc[day]):
        raise ValueError("benchmark has no return on the event day")
    bench_ret = float(bench.loc[day])
    expected = alpha + beta * bench_ret
    actual = float(stock.iloc[pos])
    resid_sd = float(np.std(sv - (alpha + beta * bv), ddof=2))
    return {
        "beta": beta,
        "benchmark_ret": bench_ret,
        "expected": expected,
        "abnormal": actual - expected,
        "abnormal_z": (actual - expected) / resid_sd if resid_sd > 0 else float("nan"),
        "n": float(ok.sum()),
    }


def vol_ratio(ret: pd.Series, day: pd.Timestamp, short: int = 5, long: int = 60) -> float:
    """Recent volatility (last `short` days incl. `day`) relative to the `long` days before."""
    pos = _pos(ret.index, day)
    if pos < long + short:
        return float("nan")
    recent = float(ret.iloc[pos - short + 1 : pos + 1].std(ddof=1))
    base = float(ret.iloc[pos - long - short + 1 : pos - short + 1].std(ddof=1))
    return recent / base if base > 0 else float("nan")


def drawdown_from_high(close: pd.Series, day: pd.Timestamp, window: int = 60) -> float:
    pos = _pos(close.index, day)
    top = float(close.iloc[max(0, pos - window) : pos + 1].max())
    return float(close.iloc[pos] / top - 1.0)
