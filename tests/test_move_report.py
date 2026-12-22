"""The move report: bullets, the split between market and the rest, and who else moved."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from soberbull import explain, move_report, profile
from soberbull.dashboard import move_view
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

DAYS = pd.bdate_range("2026-06-01", periods=120)
DAY = DAYS[-1]


def bars(returns: np.ndarray, volume_last: float = 100.0) -> pd.DataFrame:
    close = 100 * np.cumprod(1 + returns)
    volume = np.full(len(close), 100.0)
    volume[-1] = volume_last
    return pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": volume},
        index=DAYS[: len(close)],
    )


def noise(seed: int, last: float) -> np.ndarray:
    r = np.random.default_rng(seed).normal(0, 0.01, len(DAYS))
    r[-1] = last
    return r


def make(tmp_path, last: dict[str, float], text: str, volume_last: float = 100.0):
    """A store with a stored history per symbol and the profile that names them."""
    store = Store(tmp_path / "s.sqlite")
    for i, (sym, ret) in enumerate(last.items()):
        store.save_bars("alphavantage", sym, bars(noise(i + 1, ret), volume_last))
    return store, profile.parse(text)


PROFILE = """
[watchlists]
tech = ["ACME", "BETA", "GAMMA", "DELTA"]
[symbols.ACME]
benchmark = "MKT"
peers = ["BETA", "GAMMA"]
"""
LAST = {"ACME": -0.08, "MKT": -0.02, "BETA": -0.05, "GAMMA": -0.04, "DELTA": 0.01}


def brief_for(store, r, day=DAY) -> explain.Brief:
    from soberbull.analytics import abnormal_return, move_stats

    df = store.bars_as_of("alphavantage", r.symbol)
    stats = move_stats(df, day)
    brief = explain.Brief(symbol=r.symbol, day=day)
    brief.findings.append(
        explain.Finding("size", "s", {"ret": stats.ret, "z": stats.z, "percentile": 1.0})
    )
    brief.findings.append(
        explain.Finding("volume", "v", {"volume_ratio": float(stats.volume_ratio)})
    )
    if r.benchmark:
        bdf = store.bars_as_of("alphavantage", r.benchmark)
        ar = abnormal_return(df["close"].pct_change(), bdf["close"].pct_change(), day)
        brief.findings.append(explain.Finding("market", "m", ar))
    return brief


def report(tmp_path, last=LAST, text=PROFILE, volume_last=100.0):
    store, prof = make(tmp_path, last, text, volume_last)
    r = profile.resolve(prof, "ACME")
    return move_report.build(store, prof, r, brief_for(store, r)), r


def test_a_broad_move_says_so_and_names_the_biggest_companions(tmp_path):
    rep, _ = report(tmp_path)
    assert rep is not None
    text = " ".join(rep.bullets)
    assert "ACME fell 8.0% on" in text and "typical daily moves down" in text
    assert "the biggest fall in" in text
    assert "that is broad" in text and "Biggest: BETA" in text
    assert [m.symbol for m in rep.movers if m.subject] == ["ACME"]
    assert {m.symbol for m in rep.movers} == set(LAST)


def test_a_move_the_market_went_against_is_called_specific_not_zero_percent(tmp_path):
    rep, _ = report(tmp_path, {**LAST, "MKT": 0.01})
    assert rep is not None
    line = next(b for b in rep.bullets if b.startswith("MKT"))
    assert "explains none" in line and "(0%)" not in line
    html = move_view.split_html(rep)
    assert "mv-own" in html and "mv-mkt" not in html.split("mv-split")[1].split("</div></div>")[0]


def test_a_market_that_pulls_the_other_way_is_said_so(tmp_path):
    rep, _ = report(tmp_path)
    assert rep is not None
    rep.expected, rep.beta = 0.02, 1.0  # the benchmark implies a rise; the stock fell
    rep.bullets = move_report._bullets(
        rep, explain.Brief(symbol="ACME", day=DAY), pd.Series([-0.08, 0.01])
    )
    line = next(b for b in rep.bullets if b.startswith("MKT"))
    assert "the other way" in line and "explains none" in line


def test_a_move_the_market_partly_explains_gets_a_share_and_a_left_over(tmp_path):
    rep, _ = report(tmp_path, {**LAST, "MKT": -0.04})
    assert rep is not None
    line = next(b for b in rep.bullets if b.startswith("MKT"))
    assert "accounts for" in line and "points are left over" in line
    html = move_view.split_html(rep)
    assert "mv-mkt" in html and "mv-own" in html and "How much was the market?" in html


def test_without_a_benchmark_or_a_company_set_the_report_says_what_is_missing(tmp_path):
    rep, _ = report(tmp_path, {"ACME": -0.08}, '[symbols.ACME]\nnews = "none"\n')
    assert rep is not None
    gaps = " ".join(rep.gaps)
    assert "No benchmark is set" in gaps and "Too few of the names you follow" in gaps
    assert 'news = "gdelt"' in gaps
    html = move_view.report_html(rep)
    assert "What is missing" in html and "How much was the market?" not in html
    assert "Who else moved that day" not in html and "When it happened" in html


def test_a_day_without_stored_prices_gives_no_report(tmp_path):
    store, prof = make(tmp_path, LAST, PROFILE)
    r = profile.resolve(prof, "ACME")
    brief = brief_for(store, r)
    brief.day = pd.Timestamp("2026-05-01")  # before the history starts
    assert move_report.build(store, prof, r, brief) is None


def test_the_pictures_are_drawn_with_the_day_marked_and_all_text_escaped(tmp_path):
    rep, _ = report(tmp_path)
    assert rep is not None
    html = move_view.report_html(rep)
    assert html.count("<svg") == 2 and "the day 2026-" in html and "volume" in html
    assert 'class="chart sm"' in html and "<script" not in html
    assert html.count("<li class=") >= 5  # one row per name
    assert "z -" in html or "z −" in html or "z " in html
    rep.symbol = "<b>X</b>"
    rep.movers[0].symbol = "<i>Y</i>"
    safe = move_view.report_html(rep)
    assert "<b>X</b>" not in safe and "<i>Y</i>" not in safe


def test_no_volume_means_no_volume_panel(tmp_path):
    store, prof = make(tmp_path, LAST, PROFILE)
    df = store.bars_as_of("alphavantage", "ACME")
    df["volume"] = 0.0
    store.save_bars("alphavantage", "ACME", df, now="2099-01-01T00:00:00+00:00")
    r = profile.resolve(prof, "ACME")
    rep = move_report.build(store, prof, r, brief_for(store, r))
    assert rep is not None and rep.volume is None
    assert "volume" not in move_view.chart_html(rep)


@pytest.mark.parametrize("last", [0.06, -0.06])
def test_rises_and_falls_are_both_worded(tmp_path, last):
    rep, _ = report(tmp_path, {**LAST, "ACME": last})
    assert rep is not None
    word = "rose" if last > 0 else "fell"
    assert f"ACME {word} 6.0% on" in rep.bullets[0]


def test_the_why_page_in_the_demo_leads_with_the_short_list_and_the_pictures(client):  # noqa: F811
    r = client.post(
        "/explore/explain", data={"csrf": csrf_of(client), "symbol": "acmex"}, headers=ORIGIN
    )
    page = r.text
    assert r.status_code == 200 and "<h2>In short</h2>" in page
    order = [
        page.index(x)
        for x in (
            "In short",
            "When it happened",
            "How much was the market?",
            "Who else moved that day",
            "The checks, one by one",
            "Filings around that day",
        )
    ]
    assert order == sorted(order)
    assert page.count("<svg") >= 2 and "ACMEX fell 5.2% on" in page
    assert client.get("/explore?symbol=ACMEX&run=1").status_code == 200
