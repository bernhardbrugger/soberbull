"""The lab: decomposition, honest model tests against luck, the report, the ledger and the page."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from soberbull import daily, lab, profile
from soberbull.analytics import timeseries as ts
from soberbull.dashboard import lab_view
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

DAYS = pd.bdate_range("2022-01-03", periods=900)


def series(returns: np.ndarray, days=DAYS) -> pd.Series:
    return pd.Series(100 * np.exp(np.cumsum(returns)), index=days[: len(returns)])


def noise(seed: int = 1, n: int = 900) -> pd.Series:
    return series(np.random.default_rng(seed).normal(0, 0.01, n))


def weekday_effect() -> pd.Series:
    r = np.random.default_rng(2).normal(0, 0.01, len(DAYS))
    r[DAYS.dayofweek == 0] += 0.01
    return series(r)


def carry_effect() -> pd.Series:
    rng = np.random.default_rng(3)
    e = rng.normal(0, 0.01, len(DAYS))
    r = np.zeros(len(DAYS))
    for i in range(1, len(r)):
        r[i] = 0.25 * r[i - 1] + e[i]
    return series(r)


def by_key(walk: ts.WalkForward) -> dict[str, ts.ModelResult]:
    return {m.key: m for m in walk.results}


# ── the maths ────────────────────────────────────────────────────────────────────────────────


def test_pure_noise_is_beaten_by_no_model_however_many_are_tried():
    for seed in (4, 5, 6):
        walk = ts.walk_forward(noise(seed))
        assert walk is not None and walk.days == ts.MAX_TEST
        assert not any(m.beats for m in walk.results), seed


def test_the_false_alarm_rate_on_pure_noise_is_about_the_five_per_cent_it_claims():
    """40 histories of pure noise (fixed seeds): by luck about 5% would 'beat' the baseline even
    after counting the three models. Measured over 150 such histories it was 4.7%."""
    alarms = 0
    for seed in range(1000, 1040):
        walk = ts.walk_forward(noise(seed))
        assert walk is not None
        alarms += any(m.beats for m in walk.results)
    assert alarms <= 4


def test_a_real_weekday_pattern_is_found_and_only_by_the_model_that_knows_weekdays():
    walk = ts.walk_forward(weekday_effect())
    assert walk is not None
    found = by_key(walk)
    assert found["habit"].beats and found["habit"].skill > 0.05 and found["habit"].luck < 0.02
    assert not found["carry"].beats
    assert ts.decompose(weekday_effect()).weekday_p < 0.01


def test_a_real_pull_of_yesterday_on_today_is_found_by_the_carry_model():
    walk = ts.walk_forward(carry_effect())
    assert walk is not None
    found = by_key(walk)
    assert found["carry"].beats and found["carry"].hit_rate > 0.5
    assert not found["habit"].beats


def test_the_same_history_always_gives_the_same_answer():
    a, b = ts.walk_forward(noise(7)), ts.walk_forward(noise(7))
    assert a is not None and b is not None
    assert [(m.skill, m.luck) for m in a.results] == [(m.skill, m.luck) for m in b.results]
    assert ts.decompose(noise(7)).weekday_p == ts.decompose(noise(7)).weekday_p


def test_the_pieces_account_for_the_whole_and_noise_shows_its_own_trend_share():
    d = ts.decompose(noise(8))
    assert sum(d.shares.values()) == pytest.approx(1.0, abs=0.05)
    assert d.period == 5 and 0.02 < d.noise_trend_share < 0.1  # about 1/21 for pure noise
    assert d.weekday_p > 0.05 and d.trend.index[0] > d.price.index[0]  # the ends have no trend


def test_a_market_open_every_day_is_a_seven_day_week():
    days = pd.date_range("2022-01-01", periods=400, freq="D")
    d = ts.decompose(series(np.random.default_rng(9).normal(0, 0.01, 400), days))
    assert d.period == 7 and set(d.weekday) == set(range(7))


def test_too_short_a_history_is_not_tested():
    assert ts.walk_forward(noise(1, 200)) is None


def test_the_range_widens_with_the_horizon_and_centres_on_today():
    fan = ts.fan(noise(1))
    assert list(fan.index) == [1, 2, 3, 4, 5]
    assert (fan["mid"] == noise(1).iloc[-1]).all()
    assert (fan["hi"] - fan["lo"]).is_monotonic_increasing
    assert ts.fan(noise(1, 30)).empty


def test_the_coin_chance_is_the_one_the_daily_questions_use():
    assert ts.binomial_two_sided(5, 10) == 1.0
    assert ts.binomial_two_sided(10, 10) == pytest.approx(2 / 1024)
    assert daily.binomial_two_sided(7, 10) == ts.binomial_two_sided(7, 10)


# ── the report and the ledger ────────────────────────────────────────────────────────────────

PROFILE = '[symbols.ACME]\nnews = "none"\n'


def stored(tmp_path, close: pd.Series | None) -> tuple[Store, profile.Profile]:
    store = Store(tmp_path / "s.sqlite")
    if close is not None:
        frame = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close, "volume": 100.0}
        )
        store.save_bars("alphavantage", "ACME", frame)
    return store, profile.parse(PROFILE)


def test_no_stored_prices_means_no_report(tmp_path):
    store, prof = stored(tmp_path, None)
    assert lab.build(store, prof, "ACME") is None


def test_a_short_history_says_what_is_missing_and_runs_nothing(tmp_path):
    store, prof = stored(tmp_path, noise(1, 120))
    rep = lab.build(store, prof, "ACME")
    assert rep is not None and rep.decomposition is None and rep.walk is None
    assert "needs 250" in " ".join(rep.gaps) and len(rep.bullets) == 1
    assert lab.record_looks(store, rep) == 0
    assert "What is missing" in lab_view.lab_html(rep)


# ── the longer horizon ───────────────────────────────────────────────────────────────────────


def test_one_day_ahead_is_the_same_as_before():
    r = np.random.default_rng(1).normal(0, 0.01, 600)
    weekday = DAYS[:600].dayofweek.to_numpy()
    old, new = ts.predictions(r, weekday), ts.predictions_ahead(r, weekday, 1)
    assert old.keys() == new.keys()
    for k in old:
        assert np.allclose(old[k], new[k], equal_nan=True), k


def test_a_guess_for_the_next_days_never_sees_those_days():
    rng = np.random.default_rng(5)
    r = rng.normal(0, 0.01, 600)
    weekday = DAYS[:600].dayofweek.to_numpy()
    cut = 400
    other = r.copy()
    other[cut:] = rng.normal(0, 0.05, 200)  # a different future
    a, b = ts.predictions_ahead(r, weekday, 5), ts.predictions_ahead(other, weekday, 5)
    assert "habit" not in a
    for k in a:
        assert np.allclose(a[k][: cut + 1], b[k][: cut + 1], equal_nan=True), k


def test_the_last_days_have_no_guess_and_the_target_is_the_sum_of_the_next_changes():
    r = np.arange(1.0, 11.0)
    assert ts._totals(r, 3)[0] == 6 and ts._totals(r, 3)[7] == 27
    assert np.isnan(ts._totals(r, 3)[8:]).all()
    guess = ts.predictions_ahead(np.ones(600) * 0.001, DAYS[:600].dayofweek.to_numpy(), 5)
    assert np.isnan(guess["drift"][-4:]).all() and not np.isnan(guess["drift"][-5])


def test_a_pull_of_yesterday_is_found_over_a_week_and_noise_is_not():
    walk = ts.walk_forward(carry_effect(), horizon=5, tried=ts.TRIES)
    assert walk is not None and walk.horizon == 5
    found = by_key(walk)
    assert found["carry"].beats and not found["drift"].beats
    assert "habit" not in found  # a week holds every weekday once
    alarms = 0
    for seed in range(1, 31):
        quiet = ts.walk_forward(noise(seed), horizon=5, tried=ts.TRIES)
        assert quiet is not None
        alarms += any(m.beats for m in quiet.results)
    assert alarms <= 3  # measured over 150 such histories: 1 (0.7%), the tries counted


def test_the_report_names_a_winner_only_when_there_is_one(tmp_path):
    store, prof = stored(tmp_path, noise(4))
    rep = lab.build(store, prof, "ACME")
    assert rep is not None
    text = rep.render()
    assert "none of the 5 simple guesses beat 'tomorrow is like today'" in text
    assert "not a forecast" in text and "the usual result for prices" in text
    (tmp_path / "w").mkdir()
    store2, prof2 = stored(tmp_path / "w", weekday_effect())
    won = lab.build(store2, prof2, "ACME")
    assert won is not None
    joined = " ".join(won.bullets)
    assert "1 of 5 guesses beat" in joined and "Weekday habit for tomorrow" in joined
    assert "unlikely to be luck" in joined and "not a promise" in joined


def test_each_question_is_a_look_in_the_ledger_and_asking_again_counts_once(tmp_path):
    store, prof = stored(tmp_path, noise(1))
    rep = lab.build(store, prof, "ACME")
    assert rep is not None
    assert (
        lab.record_looks(store, rep) == 12
    )  # weekday, three models, two of them a week ahead, six rules
    assert lab.record_looks(store, rep) == 0
    rows = store.hypotheses_since("2000-01-01")
    assert {r["key"] for r in rows} >= {
        "lab:weekday:ACME",
        "lab:habit:ACME",
        "lab:carry:ACME",
        "lab:carry:week:ACME",
    }
    assert "lab:habit:week:ACME" not in {r["key"] for r in rows}


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def test_the_lab_page_in_the_demo_shows_every_part_and_counts_its_looks(client):  # noqa: F811
    r = client.get("/lab/acmex")
    page = r.text
    assert r.status_code == 200 and "<h2>In short</h2>" in page
    order = [
        page.index(x)
        for x in (
            "In short",
            "Does any simple guess beat",
            "Do simple rules beat buying and holding?",
            "Trend and the rest",
            "What the daily movement is made of",
            "Does the weekday matter?",
            "The spread of the next 5 days",
            "How this was tested",
        )
    ]
    assert order == sorted(order)
    assert page.count("<svg") >= 4 and "not a forecast" in page and "<script" not in page
    assert "12 new looks went into your" in page
    again = client.get("/lab/ACMEX").text
    assert "0 new looks went into your" in again
    assert 'href="/lab/ACMEX">Lab</a>' in client.get("/s/ACMEX").text


def test_the_lab_page_asks_for_prices_when_there_are_none_and_refuses_odd_symbols(client):  # noqa: F811
    page = client.get("/lab/ZZZZ")
    assert page.status_code == 200 and "No prices of ZZZZ are stored yet" in page.text
    assert client.get("/lab/A;B").status_code == 400
    r = client.get("/lab?symbol=acmex")
    assert r.status_code == 303 and r.headers["location"] == "/lab/ACMEX"
    assert client.get("/lab?symbol=A;B").status_code == 400


def test_nothing_in_the_lab_gives_advice(client):  # noqa: F811
    page = client.get("/lab/ACMEX").text.lower()
    for word in ("you should buy", "sell now", "price target", "will rise", "will fall"):
        assert word not in page
