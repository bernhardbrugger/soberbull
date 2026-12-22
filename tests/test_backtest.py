"""Backtests of simple rules: no peeking, costs, luck, both halves, the report and the page."""

from __future__ import annotations

import numpy as np
import pandas as pd

from soberbull import lab
from soberbull.analytics import backtest as bt
from soberbull.dashboard import lab_view

from .test_lab import DAYS, noise, series, stored


def drift(seed: int, n: int = 900) -> pd.Series:
    return series(np.random.default_rng(seed).normal(0.0004, 0.01, n))


def regimes() -> pd.Series:
    """Long runs up and down with noise on top: where trend rules have something to find."""
    rng = np.random.default_rng(7)
    parts = [0.0015, -0.002, 0.0015, -0.0025]
    r = np.concatenate([rng.normal(m, 0.01, 225) for m in parts])
    return series(r)


def test_no_rule_holds_up_on_a_random_walk_with_drift():
    for seed in (1, 2, 3):
        b = bt.run(drift(seed))
        assert b is not None and not any(o.holds for o in b.rules), seed


def test_the_false_alarm_rate_on_random_walks_is_far_below_five_per_cent():
    """30 histories with drift but nothing to find: no rule is allowed to 'hold up' by luck more
    than rarely, even with six tried. Measured over 100 such histories: none did."""
    alarms = sum(any(o.holds for o in bt.run(drift(s)).rules) for s in range(2000, 2030))  # type: ignore[union-attr]
    assert alarms <= 2


def test_trend_rules_find_real_trends_and_keep_the_falls_small():
    b = bt.run(regimes())
    assert b is not None
    sma = next(o for o in b.rules if o.key == "sma100")
    assert sma.total > b.hold.total + 0.3
    assert sma.worst_fall > b.hold.worst_fall + 0.2  # a smaller fall: less negative
    assert sma.luck is not None and sma.luck < 0.15 and all(sma.halves)


def test_a_rule_only_knows_the_days_before_each_position():
    close = noise(5)
    base = bt.signals(close)
    altered = close.copy()
    altered.iloc[-50:] *= 1.5  # the last 50 days change; earlier positions must not
    after = bt.signals(altered)
    for key, held in base.items():
        assert (held[:-50] == after[key][:-50]).all(), key


def test_costs_lower_the_return_and_not_the_switching():
    close = noise(5)
    free, paid = bt.run(close, cost=0.0), bt.run(close)
    assert free is not None and paid is not None
    for a, b in zip(free.rules, paid.rules, strict=True):
        assert a.switches == b.switches
        assert a.total >= b.total - 1e-12
        if b.switches:
            assert a.total > b.total
    # holding pays for one purchase, the same entry cost a rule pays
    assert paid.hold.total < free.hold.total
    assert free.hold.total - paid.hold.total < 2 * bt.COST * (1 + free.hold.total)


def test_the_same_history_always_gives_the_same_answer():
    a, b = bt.run(noise(8)), bt.run(noise(8))
    assert a is not None and b is not None
    assert [o.luck for o in a.rules] == [o.luck for o in b.rules]
    assert [o.total for o in a.rules] == [o.total for o in b.rules]


def test_too_short_a_history_is_not_backtested():
    need = bt.WARMUP + 1 + bt.MIN_DAYS
    assert bt.run(noise(1, need - 1)) is None
    assert bt.run(noise(1, need)) is not None


def test_the_report_says_none_held_up_on_noise_and_logs_one_look_per_rule(tmp_path):
    store, prof = stored(tmp_path, drift(11))
    rep = lab.build(store, prof, "ACME")
    assert rep is not None and rep.backtest is not None
    joined = " ".join(rep.bullets)
    assert "Backtested 6 simple rules" in joined and "after a cost of 0.1% per switch" in joined
    assert "none passed all three tests" in joined or "None of the 6 rules" in joined
    assert "worst falls from" in joined
    assert lab.record_looks(store, rep) == 4 + 2 + 6  # plus two guesses a week ahead
    assert lab.record_looks(store, rep) == 0
    rows = store.hypotheses_since("2000-01-01")
    assert {"lab:rule:sma100:ACME", "lab:rule:oversold:ACME"} <= {r["key"] for r in rows}


def test_a_history_too_short_for_rules_says_what_is_missing_but_keeps_the_models(tmp_path):
    store, prof = stored(tmp_path, noise(1, 260))
    rep = lab.build(store, prof, "ACME")
    assert rep is not None and rep.backtest is None
    assert f"needs {bt.WARMUP + 1 + bt.MIN_DAYS} stored days" in " ".join(rep.gaps)
    assert "Do simple rules beat" not in lab_view.lab_html(rep)


def test_the_page_section_shows_the_baseline_every_rule_and_the_way_it_was_judged(tmp_path):
    store, prof = stored(tmp_path, regimes())
    rep = lab.build(store, prof, "ACME")
    assert rep is not None and rep.backtest is not None
    html = lab_view.lab_html(rep, looks=10)
    assert "Do simple rules beat buying and holding?" in html and "Buy and hold" in html
    for _name, (label, _plain) in bt.RULES.items():
        assert label in html
    assert html.count("random timing as good") == 6
    assert "both halves" in html and "after counting all 6 rules" in html
    assert html.index("Do simple rules") < html.index("Trend and the rest")
    assert "<script" not in html and DAYS is not None
