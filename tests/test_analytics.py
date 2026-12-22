from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from soberbull.analytics import (
    abnormal_return,
    drawdown_from_high,
    dtw_distance,
    find_analogs,
    move_stats,
    vol_ratio,
)


def bars(close, volume=None):
    idx = pd.date_range("2025-01-01", periods=len(close), freq="D")
    return pd.DataFrame(
        {
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": volume if volume is not None else np.full(len(close), 100.0),
        },
        index=idx,
    )


def test_dtw_is_zero_for_equal_series_and_symmetric():
    a = np.sin(np.linspace(0, 6, 30))
    b = np.sin(np.linspace(0.4, 6.4, 30))
    assert dtw_distance(a, a) == 0.0
    assert dtw_distance(a, b) == pytest.approx(dtw_distance(b, a))


def test_dtw_tolerates_a_time_shift_better_than_euclid():
    a = np.sin(np.linspace(0, 6, 40))
    b = np.sin(np.linspace(0, 6, 40) - 0.5)
    assert dtw_distance(a, b, window=5) < float(np.sqrt(((a - b) ** 2).sum()))


def test_move_stats_flags_a_spike_and_uses_only_prior_data():
    rng = np.random.default_rng(1)
    ret = rng.normal(0, 0.01, 200)
    close = 100 * np.cumprod(1 + ret)
    vol = np.full(200, 100.0)
    close[150] = close[149] * 0.90
    vol[150] = 300.0
    df = bars(close, vol)
    s = move_stats(df, df.index[150])
    assert s.ret == pytest.approx(-0.10)
    assert s.z < -5
    assert s.percentile == 1.0
    assert s.volume_ratio == pytest.approx(3.0)
    changed = df.copy()
    changed.iloc[160:, changed.columns.get_loc("close")] *= 2
    assert move_stats(changed, df.index[150]).z == pytest.approx(s.z)


def test_move_stats_needs_history_and_a_bar():
    df = bars(np.linspace(100, 110, 30))
    with pytest.raises(ValueError, match="need"):
        move_stats(df, df.index[10])
    with pytest.raises(ValueError, match="no bar"):
        move_stats(df, pd.Timestamp("2030-01-01"))


def test_abnormal_return_recovers_beta_and_ignores_the_event_day_in_the_fit():
    rng = np.random.default_rng(2)
    b = pd.Series(rng.normal(0, 0.01, 200), index=pd.date_range("2025-01-01", periods=200))
    s = 1.5 * b + rng.normal(0, 0.002, 200)
    day = s.index[180]
    s.loc[day] = 1.5 * b.loc[day] + 0.05
    r = abnormal_return(s, b, day)
    assert r["beta"] == pytest.approx(1.5, abs=0.1)
    assert r["abnormal"] == pytest.approx(0.05, abs=0.01)
    s2 = s.copy()
    s2.loc[day] = 0.9
    assert abnormal_return(s2, b, day)["beta"] == pytest.approx(r["beta"])


def test_abnormal_return_needs_overlap():
    idx = pd.date_range("2025-01-01", periods=40)
    s = pd.Series(0.01, index=idx)
    b = pd.Series(0.01, index=pd.date_range("2024-01-01", periods=40))
    with pytest.raises(ValueError, match="30 overlapping"):
        abnormal_return(s, b, idx[35])


def test_vol_ratio_and_drawdown():
    rng = np.random.default_rng(3)
    ret = pd.Series(rng.normal(0, 0.01, 120), index=pd.date_range("2025-01-01", periods=120))
    ret.iloc[-5:] *= 4
    assert vol_ratio(ret, ret.index[-1]) > 2.5
    close = pd.Series([100.0, 120.0, 90.0], index=pd.date_range("2025-01-01", periods=3))
    assert drawdown_from_high(close, close.index[-1]) == pytest.approx(-0.25)


def test_analogs_find_a_repeated_pattern_and_never_look_ahead():
    rng = np.random.default_rng(4)
    pattern = np.concatenate([np.linspace(0, 1, 10), np.linspace(1, 0.2, 10)])
    logp = np.cumsum(rng.normal(0, 0.002, 300))
    logp[100:120] += pattern * 0.1
    logp[250:270] += pattern * 0.1
    close = pd.Series(100 * np.exp(logp), index=pd.date_range("2025-01-01", periods=300))
    day = close.index[269]
    out = find_analogs(close, day, length=20, k=3, horizon=5)
    assert out and out[0].distance <= out[-1].distance
    assert any(abs((a.end - close.index[119]).days) <= 3 for a in out)
    pos = close.index.get_loc(day)
    for a in out:
        assert close.index.get_loc(a.end) + 5 < pos


def test_analogs_reject_a_missing_day():
    close = pd.Series(np.linspace(100, 120, 60), index=pd.date_range("2025-01-01", periods=60))
    with pytest.raises(ValueError, match="no bar"):
        find_analogs(close, pd.Timestamp("2030-01-01"))
