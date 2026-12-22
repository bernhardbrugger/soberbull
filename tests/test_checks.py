from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from soberbull.analytics import checks


def prices(returns: np.ndarray, start: str = "2026-01-01") -> pd.Series:
    index = pd.date_range(start, periods=len(returns) + 1, freq="D")
    return pd.Series(100 * np.exp(np.concatenate([[0.0], np.cumsum(returns)])), index=index)


def test_a_change_in_the_average_return_is_found_near_the_real_break():
    rng = np.random.default_rng(7)
    calm = rng.normal(0.0, 0.01, 70)
    drift = rng.normal(0.012, 0.01, 50)  # from day 70 on: +1.2% a day
    res = checks.change_point(prices(np.concatenate([calm, drift])))
    assert res.notable and res.ok and res.data["t"] > 4
    found = pd.Timestamp(res.data["date"])
    truth = pd.Timestamp("2026-01-01") + pd.Timedelta(days=70)
    assert abs((found - truth).days) <= 6
    assert res.data["before"] < 0.5 < res.data["after"]
    assert "best of" in res.text and "split points" in res.text  # the scan is disclosed


def test_pure_noise_is_not_called_a_change():
    flags = [
        checks.change_point(prices(np.random.default_rng(s).normal(0, 0.01, 120))).notable
        for s in range(40)
    ]
    assert sum(flags) <= 6  # a few false alarms are expected (about 5%), not many


def test_a_broken_link_to_the_benchmark_is_reported_and_a_steady_one_is_not():
    rng = np.random.default_rng(3)
    bench = rng.normal(0, 0.01, 140)
    linked = 0.9 * bench + rng.normal(0, 0.004, 140)
    broken = np.concatenate([linked[:120], rng.normal(0, 0.01, 20)])
    res = checks.correlation_break(prices(broken), prices(bench), name="SMH")
    assert res.notable and res.data["base"] > 0.8 and res.data["recent"] < 0.5
    assert "SMH" in res.text and "changed noticeably" in res.text
    steady = checks.correlation_break(prices(linked), prices(bench))
    assert not steady.notable and "about as before" in steady.text


def test_volatility_regime_ranks_the_last_window_against_earlier_ones():
    rng = np.random.default_rng(5)
    quiet = rng.normal(0, 0.008, 200)
    wild = rng.normal(0, 0.03, 20)
    res = checks.volatility_regime(prices(np.concatenate([quiet, wild])))
    assert res.notable and res.data["percentile"] >= 0.9 and "high" in res.text
    jumpy = rng.normal(0, 0.03, 200)  # a long wild stretch, then 20 quiet days
    calm = checks.volatility_regime(prices(np.concatenate([jumpy, quiet[:20]])))
    assert calm.notable and calm.data["percentile"] <= 0.1 and "low" in calm.text


def test_range_profile_describes_the_past_and_is_never_notable():
    rng = np.random.default_rng(11)
    r = rng.normal(0, 0.012, 260)
    r[100] = -0.09
    res = checks.range_profile(prices(r))
    assert not res.notable and res.data["worst"] == pytest.approx(np.expm1(-0.09))
    assert "worst day -8.6%" in res.text and "5% of days lost more than" in res.text


def test_too_little_data_is_said_plainly_not_guessed():
    short = prices(np.random.default_rng(1).normal(0, 0.01, 30))
    for res in checks.run_all(short, short):
        assert not res.ok and not res.notable and "Not enough history" in res.text
    assert not checks.correlation_break(short, None).ok


def test_the_registry_runs_everything_in_a_fixed_order_with_the_disclaimer():
    r = np.random.default_rng(2).normal(0, 0.01, 300)
    results = checks.run_all(prices(r), prices(r * 0.5), "SMH")
    assert [x.id for x in results] == list(checks.REGISTRY)
    assert all(x.ok and x.title for x in results)
    assert "not a forecast" in checks.DISCLAIMER and "signal" in checks.DISCLAIMER


def test_each_check_flags_pure_noise_about_as_often_as_it_claims():
    rates = checks.calibrate(n=200, seed=5)
    assert set(rates) == {"normal", "fat-tailed"}
    for kind, per_check in rates.items():
        assert set(per_check) == set(checks.FLAGGING)
        for name, rate in per_check.items():
            assert 0.01 <= rate <= 0.10, (kind, name, rate)  # aimed at CHANCE_RATE = 5%


def test_the_flagging_checks_are_exactly_the_ones_that_can_be_notable():
    assert set(checks.FLAGGING) == set(checks.REGISTRY) - {"range_profile"}
