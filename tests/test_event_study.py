from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from soberbull import cli, commands
from soberbull.analytics import event_study as es
from soberbull.connectors.base import InsiderTrade, NewsItem
from soberbull.profile import parse
from soberbull.store import Store

DAYS = 400
INDEX = pd.date_range("2025-01-01", periods=DAYS + 1, freq="B")
LATE = datetime(2027, 1, 1, 12, tzinfo=UTC)
SPACED = [140 + 20 * k for k in range(12)]  # twelve events, 20 trading days apart


def prices(returns: np.ndarray) -> pd.Series:
    return pd.Series(100 * np.cumprod(np.concatenate([[1.0], 1 + returns])), index=INDEX)


def market_and_stock(seed=1, beta=1.2, jump=0.0, at=(), noise=0.008):
    """A market, a stock that follows it with `beta`, and a jump of `jump` on each `at` bar."""
    rng = np.random.default_rng(seed)
    market = rng.normal(0.0004, 0.01, DAYS)
    stock = beta * market + rng.normal(0, noise, DAYS)
    for i in at:
        stock[i - 1] += jump  # returns[i - 1] is the move into bar i
    return prices(stock), prices(market)


def dates(positions):
    return [INDEX[i] for i in positions]


def test_a_real_effect_after_every_event_is_found():
    stock, market = market_and_stock(jump=0.03, at=SPACED)
    res = es.event_study(stock, market, dates(SPACED))
    one, five = res.horizons
    assert res.used == 12 and one.n == 12 and one.horizon == 1 and five.horizon == 5
    assert one.mean == pytest.approx(0.03, abs=0.01) and one.share_positive == 1.0
    assert one.notable and five.notable and one.p_value <= 2 / 2**12 + 1e-12


def test_the_market_is_taken_out_a_stock_that_only_follows_it_shows_nothing():
    # events on the days the market jumped: the raw return is large, the abnormal one is not
    rng = np.random.default_rng(4)
    market = rng.normal(0.0004, 0.01, DAYS)
    for i in SPACED:
        market[i - 1] = 0.04
    stock = 1.0 * market + rng.normal(0, 0.004, DAYS)
    res = es.event_study(prices(stock), prices(market), dates(SPACED))
    assert abs(res.horizons[0].mean) < 0.01 and not res.horizons[0].notable
    raw = es.event_study(prices(stock), None, dates(SPACED))  # without a benchmark: raw returns
    assert raw.horizons[0].mean > 0.03 and not raw.market_model


def test_the_market_model_uses_only_days_before_the_event():
    stock, market = market_and_stock(seed=6, jump=0.05, at=[200])
    res = es.event_study(stock, market, [INDEX[200]], horizons=(1,), min_events=1)
    rs, rb = stock.pct_change().to_numpy(), market.pct_change().to_numpy()
    s, b = rs[200 - es.FIT_WINDOW : 200], rb[200 - es.FIT_WINDOW : 200]
    beta = np.cov(s, b, ddof=1)[0, 1] / np.var(b, ddof=1)
    alpha = s.mean() - beta * b.mean()
    expected = rs[200] - (alpha + beta * rb[200])
    assert res.horizons[0].mean == pytest.approx(expected, abs=1e-12)
    later = stock.copy()  # prices after the horizon may change without changing the answer
    later.iloc[210:] *= 1.5
    again = es.event_study(later, market, [INDEX[200]], horizons=(1,), min_events=1)
    assert again.horizons[0].mean == pytest.approx(expected, abs=1e-12)


def test_events_that_cannot_be_measured_are_counted_not_hidden():
    stock, market = market_and_stock()
    ds = [INDEX[10], INDEX[200], INDEX[202], INDEX[DAYS], INDEX[DAYS] + pd.Timedelta(days=30)]
    res = es.event_study(stock, market, ds)
    # day 10: too early; day 202 is two bars after day 200: overlapping; the last bar counts for
    # the 1-day horizon only; a date a month after the last bar is too late
    assert res.events == 5 and res.used == 2
    assert res.skipped == {"too early": 1, "too late": 1, "overlapping": 1}
    assert [h.n for h in res.horizons] == [2, 1]


def test_a_weekend_event_counts_on_the_next_trading_day():
    friday = next(i for i in range(150, 250) if INDEX[i].weekday() == 4)
    stock, market = market_and_stock(jump=0.04, at=[friday + 1])  # the jump is on Monday
    saturday = INDEX[friday] + pd.Timedelta(days=1)
    res = es.event_study(stock, market, [saturday], horizons=(1,), min_events=1)
    assert res.horizons[0].mean == pytest.approx(0.04, abs=0.03)


def test_few_events_are_shown_but_never_called_unusual():
    positions = SPACED[:7]
    stock, market = market_and_stock(jump=0.05, at=positions)
    res = es.event_study(stock, market, dates(positions))
    assert res.horizons[0].p_value <= res.threshold  # strong enough ...
    assert res.horizons[0].n == 7 and not res.horizons[0].notable  # ... but only seven events


def test_the_sign_flip_p_value():
    assert es.sign_flip_p(np.array([1.0, 1.0, 1.0])) == pytest.approx(2 / 8)
    assert es.sign_flip_p(np.array([1.0, -1.0, 1.0, -1.0])) == 1.0
    assert es.sign_flip_p(np.zeros(5)) == 1.0
    assert np.isnan(es.sign_flip_p(np.array([])))
    many = np.random.default_rng(1).normal(0.01, 0.02, 40)  # past the exact limit: sampled, fixed
    assert es.sign_flip_p(many) == es.sign_flip_p(many) < 0.05


def test_pure_noise_is_called_unusual_far_less_often_than_five_percent():
    rates = es.calibrate(n_sims=400, seed=21)
    assert set(rates) == {"normal", "fat-tailed"}
    assert all(r <= 0.06 for r in rates.values()), rates  # one shared 5% bar over two horizons


# ── in the commands, from the local store ──────────────────────────────────

PROFILE_TEXT = (
    '[defaults]\nprovider = "alphavantage"\n[watchlists]\nw = ["MU"]\n'
    '[symbols.MU]\nbenchmark = "SMH"\n'
)
PROFILE = parse(PROFILE_TEXT)


def seeded(tmp_path, events_at=(), jump=0.03, filings=True, trades=False):
    stock, market = market_and_stock(jump=jump, at=events_at)
    store = Store(tmp_path / "s.sqlite")
    for sym, px in (("MU", stock), ("SMH", market)):
        df = pd.DataFrame(
            {"open": px, "high": px, "low": px, "close": px, "volume": 1000.0}, index=px.index
        )
        store.save_bars("alphavantage", sym, df)
    if filings:
        store.save_items(
            "filing",
            [
                NewsItem(
                    f"{'8-K' if k % 2 else '10-Q'} {k}",
                    "sec.gov",
                    f"https://sec.example/{k}",
                    INDEX[i].to_pydatetime().replace(hour=12, tzinfo=UTC),
                    "sec",
                )
                for k, i in enumerate(events_at)
            ],
            symbol="MU",
        )
    if trades:
        buys = [
            InsiderTrade(
                f"0000000000-26-0002{k:02d}", "MU", "Jane Doe", "CFO", "P",
                f"{INDEX[i - 3]:%Y-%m-%d}", f"{INDEX[i]:%Y-%m-%d}", 100, 80.0, 8000.0,
                True, False, 1000, "",
            )
            for k, i in enumerate(events_at)
        ]  # fmt: skip
        sale = InsiderTrade(
            "0000000000-26-000299", "MU", "Joe Roe", "CEO", "S",
            f"{INDEX[150]:%Y-%m-%d}", f"{INDEX[151]:%Y-%m-%d}", 50, 80.0, 4000.0,
            False, True, 900, "",
        )  # fmt: skip
        store.save_insiders([*buys, sale])
    return store


def test_the_study_text_reports_the_numbers_and_the_caveats(tmp_path):
    store = seeded(tmp_path, SPACED, jump=0.03)
    out = commands.study_text(store, PROFILE, "MU", "filings", LATE)
    assert "after 12 filings (against SMH)" in out
    assert " * 1 day: average +2" in out and "12 of 12 positive" in out
    assert "p = 0.00" in out and "not a finding" in out and "not a forecast" in out
    only_8k = commands.study_text(store, PROFILE, "MU", "filings", LATE, match="8-K")
    assert "after 6 filings with '8-K' in the title" in only_8k
    assert "Fewer than 8 usable events" in only_8k and " * " not in only_8k


def test_insider_purchases_count_on_the_filing_day_and_sales_are_left_out(tmp_path):
    store = seeded(tmp_path, SPACED, jump=0.03, filings=False, trades=True)
    out = commands.study_text(store, PROFILE, "MU", "insiders", LATE)
    assert "after 12 open-market insider purchases (against SMH; dated by the filing day)" in out
    assert "12 of 12 positive" in out and " * 1 day: average +2" in out  # 12, not 13: no sale


def test_the_study_text_says_so_when_there_is_nothing_to_study(tmp_path):
    store = seeded(tmp_path, [], filings=False)
    assert "No filings for MU" in commands.study_text(store, PROFILE, "MU", "filings", LATE)
    assert "No price history for ZZZ" in commands.study_text(store, PROFILE, "ZZZ", "filings", LATE)
    assert commands.study_text(store, PROFILE, "MU", "news", LATE).startswith("usage: study")


def test_the_cli_knows_the_study(tmp_path, capsys):
    store = seeded(tmp_path, SPACED, jump=0.03)
    store.close()
    cfg = tmp_path / "cfg.toml"
    cfg.write_text(PROFILE_TEXT, encoding="utf-8")
    db = str(tmp_path / "s.sqlite")
    assert cli.main(["--config", str(cfg), "study", "MU", "filings", "--store", db]) == 0
    assert "MU, return beyond the market after" in capsys.readouterr().out
    assert cli.main(["study", "MU", "filings", "--store", str(tmp_path / "none.sqlite")]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out


def test_insider_sales_are_studied_on_their_own_and_the_plan_share_is_stated(tmp_path):
    store = seeded(tmp_path, SPACED, jump=-0.03, filings=False)
    sales = [
        InsiderTrade(
            f"0000000000-26-0003{k:02d}", "MU", "Joe Roe", "CEO", "S",
            f"{INDEX[i - 3]:%Y-%m-%d}", f"{INDEX[i]:%Y-%m-%d}", 50, 80.0, 4000.0,
            False, k % 2 == 0, 900, "",
        )
        for k, i in enumerate(SPACED)
    ]  # fmt: skip
    buy = InsiderTrade(
        "0000000000-26-000399", "MU", "Jane Doe", "CFO", "P",
        f"{INDEX[150]:%Y-%m-%d}", f"{INDEX[151]:%Y-%m-%d}", 10, 80.0, 800.0,
        True, False, 100, "",
    )  # fmt: skip
    store.save_insiders([*sales, buy])
    out = commands.study_text(store, PROFILE, "MU", "sales", LATE)
    assert "after 12 open-market insider sales (against SMH; dated by the filing day)" in out
    assert "6 of 12 sale lines are marked in the filings as Rule 10b5-1 plan trades" in out
    assert " * 1 day: average -" in out and "0 of 12 positive" in out
    purchases = commands.study_text(store, PROFILE, "MU", "insiders", LATE)
    assert "after 1 open-market insider purchase " in purchases  # the sales are not mixed in
