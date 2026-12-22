from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from soberbull import collector, profile
from soberbull.analytics import portfolio as pf
from soberbull.profile import Position, ProfileError, add_position, parse

INDEX = pd.date_range("2026-01-01", periods=200, freq="B")


def series(returns, start=100.0, index=INDEX) -> pd.Series:
    return pd.Series(
        start * np.cumprod(np.concatenate([[1.0], 1 + np.asarray(returns)])),
        index=index[: len(returns) + 1],
    )


def test_value_weights_day_and_cost_come_out_right():
    a = pd.Series([100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 110.0], index=INDEX[:7])
    b = pd.Series([50.0] * 6 + [45.0], index=INDEX[:7])
    pos = {"A": Position(10, 80.0), "B": Position(20)}
    v = pf.analyse(pos, {"A": a, "B": b}, cash=500)
    by = {h.symbol: h for h in v.holdings}
    assert by["A"].value == 1100 and by["B"].value == 900 and v.invested == 2000
    assert v.total == 2500 and [h.symbol for h in v.holdings] == ["A", "B"]  # largest first
    assert by["A"].weight == pytest.approx(0.55) and by["B"].weight == pytest.approx(0.45)
    assert by["A"].day_pnl == 100 and by["B"].day_pnl == -100 and v.day_pnl == 0
    assert by["A"].day_ret == pytest.approx(0.10) and by["B"].day_ret == pytest.approx(-0.10)
    assert by["A"].pnl == 300 and by["A"].pnl_pct == pytest.approx(0.375) and by["B"].pnl is None
    assert v.pnl == 300 and v.pnl_pct == pytest.approx(0.375)  # only what has a cost
    assert v.pnl_covered == pytest.approx(0.55)
    assert by["A"].ret5 == pytest.approx(0.10) and v.day == "2026-01-09"
    assert v.effective_n == pytest.approx(1 / (0.55**2 + 0.45**2))
    assert v.vol is None and v.corr is None  # too few returns for risk figures


def test_risk_shares_follow_volatility_not_size():
    rng = np.random.default_rng(5)
    calm = series(rng.normal(0, 0.01, 199))
    wild = series(rng.normal(0, 0.03, 199))
    # equal value, but the wild one has about nine times the variance
    pos = {"CALM": Position(1), "WILD": Position(1)}
    v = pf.analyse(pos, {"CALM": calm, "WILD": wild})
    by = {h.symbol: h for h in v.holdings}
    total = sum(h.risk_share for h in v.holdings)
    assert total == pytest.approx(1.0)
    assert by["WILD"].risk_share > 0.8 > 0.2 > by["CALM"].risk_share or by["WILD"].risk_share > 0.7
    assert by["WILD"].vol > 2.5 * by["CALM"].vol and v.window == 120
    assert abs(v.corr.loc["CALM", "WILD"]) < 0.3
    text = " ".join(pf.summary_lines(v))
    assert "of the risk for" in text and "WILD" in text and "moves more than its size" in text


def test_two_copies_of_one_series_share_risk_equally_and_correlate_fully():
    rng = np.random.default_rng(8)
    s = series(rng.normal(0, 0.02, 150))
    v = pf.analyse({"X": Position(3), "Y": Position(3)}, {"X": s, "Y": s.copy()})
    assert all(h.risk_share == pytest.approx(0.5, abs=1e-6) for h in v.holdings)
    assert v.corr.loc["X", "Y"] == pytest.approx(1.0)
    assert "less diversified than it looks" in " ".join(pf.summary_lines(v))


def test_history_drawdown_and_worst_day_use_todays_shares():
    px = pd.Series([100, 110, 120, 90, 95, 100, 105, 104], dtype=float, index=INDEX[:8])
    v = pf.analyse({"A": Position(2)}, {"A": px})
    assert list(v.history) == [200, 220, 240, 180, 190, 200, 210, 208]
    assert v.max_drawdown == pytest.approx(180 / 240 - 1) and v.drawdown_now == pytest.approx(
        208 / 240 - 1
    )
    assert v.worst_day == ("2026-01-06", pytest.approx(90 / 120 - 1))
    assert v.ret5 == pytest.approx(208 / 240 - 1)  # five bars back


def test_missing_and_stale_holdings_are_flagged_not_hidden():
    a = series(np.full(40, 0.001))
    b = series(np.full(30, 0.001))  # ends ten bars earlier
    v = pf.analyse({"A": Position(1), "B": Position(1), "ZZ": Position(5)}, {"A": a, "B": b})
    assert v.missing == ["ZZ"] and {h.symbol: h.stale for h in v.holdings} == {
        "A": False,
        "B": True,
    }
    assert "No prices stored yet for ZZ" in " ".join(pf.summary_lines(v))
    empty = pf.analyse({"ZZ": Position(1)}, {}, cash=100)
    assert empty.holdings == [] and empty.total == 100 and pf.summary_lines(empty) == []


def test_the_summary_is_plain_descriptive_and_gives_no_advice():
    rng = np.random.default_rng(2)
    pos = {"A": Position(10, 90.0), "B": Position(4, 200.0)}
    v = pf.analyse(
        pos, {"A": series(rng.normal(0, 0.01, 150)), "B": series(rng.normal(0, 0.02, 150))}
    )
    text = "\n".join(pf.summary_lines(v))
    assert "the portfolio" in text and "effective positions" in text and "Against your cost" in text
    assert "volatility" in text and "peak" in text and "past prices" in text
    for word in ("buy", "sell", "should", "recommend"):
        assert word not in text.lower().replace("insider", "")


# ── the profile ────────────────────────────────────────────────────────────

TEXT = (
    '[watchlists]\nw = ["MU"]\n[portfolio]\ncash = 1500\ncurrency = "eur"\n'
    "[portfolio.positions]\nNVDA = { shares = 5, cost = 120.5 }\nAMD = { shares = 2.5 }\n"
)


def test_the_profile_reads_positions_cash_and_currency():
    p = parse(TEXT)
    assert p.portfolio.cash == 1500 and p.portfolio.currency == "EUR"
    assert p.portfolio.positions == {"NVDA": Position(5, 120.5), "AMD": Position(2.5, None)}
    assert "portfolio: 2 position(s), cash 1500 EUR" in profile.render(p)
    assert parse("").portfolio.positions == {} and "portfolio: none" in profile.render(parse(""))


@pytest.mark.parametrize(
    "bad, message",
    [
        ("[portfolio.positions]\nMU = { shares = 0 }\n", "shares: a number above zero"),
        ("[portfolio.positions]\nMU = { shares = -3 }\n", "shares: a number above zero"),
        ('[portfolio.positions]\nMU = { shares = "ten" }\n', "shares: a number above zero"),
        ("[portfolio.positions]\nMU = { shares = true }\n", "shares: a number above zero"),
        ("[portfolio.positions]\nMU = { shares = 1, cost = 0 }\n", "cost: the average price"),
        ("[portfolio.positions]\nMU = { shares = 1, price = 3 }\n", "unknown key"),
        ("[portfolio.positions]\nMU = 5\n", "a table like"),
        ('[portfolio.positions]\n"not a ticker" = { shares = 1 }\n', "not a ticker symbol"),
        ("[portfolio]\ncash = -1\n", "portfolio.cash"),
        ('[portfolio]\ncurrency = "dollars"\n', "portfolio.currency"),
        ("[portfolio]\nextra = 1\n", "portfolio.extra: unknown key"),
    ],
)
def test_bad_portfolio_entries_are_reported_with_their_place(bad, message):
    with pytest.raises(ProfileError, match=message):
        parse(bad)


def test_positions_are_always_collected_even_outside_the_chosen_lists():
    p = parse(
        '[watchlists]\na = ["MU"]\nb = ["AMD"]\n[collect]\nlists = ["a"]\n'
        "[portfolio.positions]\nNVDA = { shares = 1 }\n"
    )
    assert collector.watched(p) == ["MU", "NVDA"]
    q = parse(
        '[watchlists]\na = ["MU"]\n[portfolio.positions]\n'
        "NVDA = { shares = 1 }\nMU = { shares = 2 }\n"
    )
    assert collector.watched(q) == ["MU", "NVDA"]  # no duplicates


def test_add_position_appends_without_touching_other_text(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text('# my notes\n[watchlists]\nw = ["MU"]\n', encoding="utf-8")
    add_position("nvda", 5, 120.5, path)
    add_position("AMD", 2.5, None, path)
    text = path.read_text(encoding="utf-8")
    assert text.startswith('# my notes\n[watchlists]\nw = ["MU"]\n')
    assert text.count("[portfolio.positions]") == 1  # the second one joined the same table
    assert parse(text).portfolio.positions == {"NVDA": Position(5, 120.5), "AMD": Position(2.5)}
    # a table in the middle of the file, with another table after it
    path.write_text(
        "[portfolio.positions]\nMU = { shares = 1 }\n\n[symbols.MU]\nfilings = true\n",
        encoding="utf-8",
    )
    add_position("NVDA", 2, None, path)
    assert path.read_text(encoding="utf-8") == (
        "[portfolio.positions]\nMU = { shares = 1 }\nNVDA = { shares = 2 }\n\n"
        "[symbols.MU]\nfilings = true\n"
    )


def test_add_position_refuses_bad_input_and_leaves_the_file_alone(tmp_path):
    path = tmp_path / "c.toml"
    original = "[portfolio.positions]\nMU = { shares = 1 }\n"
    path.write_text(original, encoding="utf-8")
    for args in (("MU", 3), ("a b", 1), ("NVDA", 0), ("NVDA", -1), ("NVDA", 1, 0), ("NVDA", True)):
        with pytest.raises(ProfileError):
            add_position(*args, path=path)  # type: ignore[arg-type]
    assert path.read_text(encoding="utf-8") == original
    with pytest.raises(ProfileError, match="already in"):
        add_position("mu", 5, None, path)
