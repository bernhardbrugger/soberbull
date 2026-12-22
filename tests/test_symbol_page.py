"""The symbol page as a desk of cards: the price in a sentence, the key figures, how ordinary the
last day was, the thesis in words, and what happens to a layout saved before the page was split."""

from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd
import pytest

from soberbull import journal
from soberbull.dashboard import symbol_view as sv
from soberbull.dashboard.desk import model

from .test_desk import client  # noqa: F401


def closes(returns, start=100.0, end="2026-12-21"):
    values = start * np.cumprod(1 + np.asarray(returns, dtype=float))
    return pd.Series(values, index=pd.bdate_range(end=end, periods=len(values)))


def noise(n=300, last=None, seed=1):
    r = np.random.default_rng(seed).normal(0, 0.01, n)
    if last is not None:
        r[-1] = last
    return closes(r)


def row(ret=-0.052, z=-2.9):
    return {"symbol": "AAA", "close": 1234.5, "day": "2026-12-21", "ret1": ret, "z": z}


# ── the price ────────────────────────────────────────────────────────────────────────────────


def test_the_price_is_a_number_a_move_and_a_sentence_that_weighs_it():
    html = sv.price_html(row(), "SPY", 0.004, "USD")
    assert "1,234.50 <small>USD</small>" in html and "▼</i> -5.2%" in html
    assert "AAA fell 5.2% on Mon 21 Dec" in html and "a much larger move than usual" in html
    assert "SPY rose 0.4% the same day." in html


def test_a_move_that_rounds_to_zero_has_no_direction_and_a_missing_benchmark_is_left_out():
    html = sv.price_html(row(-0.0002, None), "SPY", None, "EUR")
    assert "AAA hardly moved" in html and "-0.0" not in html and "•" in html
    assert 'class="delta "' in html and "the same day" not in html
    assert "no judgement yet" in html


def test_the_benchmark_move_needs_a_close_on_both_days():
    own = noise(30)
    assert sv.bench_change(own, own, 1) == pytest.approx(float(own.iloc[-1] / own.iloc[-2] - 1))
    assert sv.bench_change(own, own.iloc[:-1], 1) is None  # no close on the last day
    assert sv.bench_change(own, None, 1) is None and sv.bench_change(own.head(1), own, 1) is None


# ── the key figures ──────────────────────────────────────────────────────────────────────────


def test_the_key_figures_stand_beside_the_benchmark_and_your_own_shares():
    own, bench = noise(300), noise(300, seed=2)
    html = sv.figures_html(own, bench, "SPY", 32.0, sv.Held(40, 90.0, "USD"))
    for title in ("5 days", "1 year", "In its year's range", "Typical swing", "You hold"):
        assert f"<h3>{title}</h3>" in html, title
    assert html.count("SPY ") == 2 and "about 2.0% a day" in html
    assert "40 shares, " in html and "on what you paid" in html
    place = float(re.search(r"left:([\d.]+)%", html).group(1))  # type: ignore[union-attr]
    assert 0 <= place <= 100


def test_a_short_history_says_since_when_and_leaves_out_what_it_cannot_know():
    html = sv.figures_html(noise(40), None, "", None)
    assert "Since " in html and "1 year" not in html and "no benchmark to compare" in html
    assert "year's range" not in html and "Typical swing" not in html and "You hold" not in html
    assert sv.figures_html(noise(3), None, "", None) == ""  # nothing to say yet
    one = sv.figures_html(noise(40), None, "", None, sv.Held(1, None, "GBP"))
    assert "1 share<" in one and "on what you paid" not in one


# ── a year of days ───────────────────────────────────────────────────────────────────────────


def test_every_day_is_in_one_bar_and_the_last_one_is_marked():
    html = sv.days_html(noise(300, last=-0.08))
    counts = [int(n) for n in re.findall(r'title="(\d+) days? between', html)]
    assert sum(counts) == sv.YEAR and len(counts) % 2 == 0
    assert html.count('class="now"') == 1 and "none of the others moved as much" in html
    now = html[: html.index('class="now"')].count("<i")  # bars up to and with the marked one
    assert now <= len(counts) / 2  # a fall is left of the middle


def test_a_quiet_last_day_is_counted_against_the_others():
    close = noise(300, last=0.0)
    ret = close.pct_change().dropna().tail(sv.YEAR)
    assert f"{len(ret) - 1} of the others moved as much" in sv.days_html(close)
    assert "-0.0%" not in sv.days_html(close)


def test_too_few_days_or_a_flat_price_make_no_picture():
    assert sv.days_html(noise(40)) == "" and sv.days_html(closes([0.0] * 200)) == ""
    wild = sv.days_html(closes([0.0] * 100 + [3.0] + [0.0] * 100))  # one day of +300%
    assert wild.count("<i") == 2 * sv.MAX_SIDE


# ── the thesis and the filings ───────────────────────────────────────────────────────────────


def view(status="open", **more):
    return journal.ThesisView(1, "AAA", "2026-10-01T00:00:00", "I <b>believe</b>", status, **more)


def test_a_thesis_reads_in_words_and_closed_ones_are_folded():
    html = sv.thesis_html([view(), view("closed", closed="2026-11-01", outcome="Too early")])
    assert "I &lt;b&gt;believe&lt;/b&gt;" in html and "<pre>" not in html
    assert "Closed (1)" in html and "You wrote: Too early" in html and 'href="/journal"' in html
    assert sv.thesis_html([]) == ""


def filing(n, title):
    return {"title": title, "published": f"2026-12-{n:02d}T00:00:00", "url": "https://sec.gov/x"}


def test_insider_reports_do_not_push_the_companys_own_reports_out_of_sight():
    many = [filing(20 - n, "Form 4 (insider transaction report)") for n in range(6)]
    html = sv.filings_html([*many, filing(2, "10-Q periodic report")])
    assert html.index("quarterly report") < html.index("Insider reports and earlier filings (6)")
    only = sv.filings_html(many)
    assert "earlier filings (1)" in only and sv.filings_html([]) == ""


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def test_the_page_names_the_company_and_the_range_can_be_changed(client):  # noqa: F811
    page = client.get("/s/ACMEX").text
    assert "<h1>ACMEX<small>Acme Robotics</small></h1>" in page and "<h3>You hold</h3>" in page
    assert '<a href="/s/ACMEX?range=1Y" aria-current=true class=on>1Y</a>' in page
    assert "last 250 days" in page
    short = client.get("/s/ACMEX?range=1M&compare=hooli").text
    assert "closing prices, last 21 days" in short and 'range=6M&amp;compare=HOOLI"' in short
    odd = client.get('/s/ACMEX?range="><script>')
    assert odd.status_code == 200 and "last 250 days" in odd.text and "<script" not in odd.text


def test_a_symbol_you_do_not_hold_and_wrote_nothing_about_still_makes_a_whole_page(client):  # noqa: F811
    page = client.get("/s/DEMOX").text
    assert "<h3>You hold</h3>" not in page and "<h2>Your thesis</h2>" not in page
    widths = [int(n) for n in re.findall(r'data-span="(\d+)"', page)]
    row_sum = 0
    for n in widths:  # every row is full: no hole where an empty widget was left out
        row_sum = 0 if row_sum == 12 else row_sum
        row_sum += n
        assert row_sum <= 12
    assert row_sum == 12


def test_a_layout_from_before_the_split_keeps_the_days_and_the_comparison(tmp_path, monkeypatch):
    path = tmp_path / "desk.json"
    monkeypatch.setenv("SOBERBULL_DESK", str(path))
    old = [{"id": "sym_status", "span": 12}, {"id": "sym_chart", "span": 12}]
    path.write_text(
        json.dumps({"version": 3, "widgets": [{"id": "glance"}], "pages": {"symbol": old},
                    "views": {"symbol": {"Deep": old, "Odd": "junk"}}})
    )  # fmt: skip
    whole = ["sym_status", "sym_chart", "sym_moments", "sym_compare"]
    assert [i for i, _ in model.load("symbol")] == whole
    assert [i for i, _ in model.load()] == ["glance"]
    model.switch_view("symbol", "Deep")  # writes the file: the other layouts come along
    assert [i for i, _ in model.load("symbol")] == whole
    model.save([("sym_chart", 12)], "symbol")
    assert model.load("symbol") == [("sym_chart", 12)]  # taken off since: stays off
    model.switch_view("symbol", "Main")
    assert [i for i, _ in model.load("symbol")] == whole
    path.write_text('{"version": "x", "pages": 5, "views": []}')
    assert model.load("symbol") == model.reset("symbol")
