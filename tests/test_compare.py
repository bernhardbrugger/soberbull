"""Free comparison: every line from 100 on a shared start, and the form, list and links."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from soberbull.analytics.compare import rebase
from soberbull.dashboard.compare_view import compare_html, parse

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401


def walk(start: str, n: int, seed: int, freq: str = "B", level: float = 100.0) -> pd.Series:
    r = np.random.default_rng(seed).normal(0.0, 0.01, n)
    return pd.Series(level * np.exp(np.cumsum(r)), index=pd.date_range(start, periods=n, freq=freq))


# ── the maths ────────────────────────────────────────────────────────────────────────────────


def test_every_line_starts_at_100_on_the_same_day_and_the_change_is_read_from_the_end():
    a, b = walk("2025-01-06", 300, 1), walk("2025-01-06", 300, 2, level=7.0)
    c = rebase("A", {"A": a, "B": b})
    assert c is not None and c.start == a.tail(250).index[0]
    assert c.lines["A"].iloc[0] == 100 and c.lines["B"].iloc[0] == 100
    assert abs(c.change("B") - (b.iloc[-1] / b.loc[c.start] - 1)) < 1e-12
    assert c.left_out == []


def test_a_later_start_of_one_history_moves_the_shared_start_for_everyone():
    a, late = walk("2025-01-06", 300, 1), walk("2025-12-01", 60, 3)
    c = rebase("A", {"A": a, "L": late})
    assert c is not None and c.start == late.index[0]
    assert c.lines["A"].iloc[0] == 100 and c.lines["L"].iloc[0] == 100
    assert len(c.lines["A"]) < 100  # the window shrank to what both have


def test_a_history_with_too_few_days_is_left_out_and_named_not_guessed():
    a, tiny = walk("2025-01-06", 300, 1), walk("2026-02-20", 8, 4)
    c = rebase("A", {"A": a, "T": tiny})
    assert c is not None and "T" not in c.lines and c.lines["A"].iloc[0] == 100
    assert c.left_out and c.left_out[0][0] == "T" and "8 stored days" in c.left_out[0][1]
    assert rebase("A", {"A": a.iloc[:10]}) is None and rebase("A", {"B": a}) is None


def test_a_seven_day_market_and_a_five_day_market_share_a_start_by_date():
    stock, coin = walk("2025-01-06", 300, 1), walk("2025-01-06", 420, 5, "D")
    c = rebase("S", {"S": stock, "C": coin})
    assert c is not None and c.lines["C"].index[0] >= c.start
    assert c.lines["C"].iloc[0] == 100 and len(c.lines["C"]) > len(c.lines["S"])


# ── the question in the address ──────────────────────────────────────────────────────────────


def test_the_question_is_read_once_each_without_the_symbol_itself_and_at_most_four():
    assert parse("nvda, amd;MSFT  nvda +acme", "ACME") == (["NVDA", "AMD", "MSFT"], [])
    names, notes = parse("a b c d e f", "ZZ")
    assert names == ["A", "B", "C", "D"] and "At most 4" in notes[0] and "E, F" in notes[0]
    names, notes = parse("good bad! ok", "ZZ")
    assert names == ["GOOD", "OK"] and "'bad!' is not a ticker symbol" in notes[0]
    assert parse("", "ZZ") == ([], [])


# ── the section ──────────────────────────────────────────────────────────────────────────────


def section(names, closes, bench=None, bench_name="", notes=()):
    return compare_html("ACME", names, closes, bench, bench_name, ["NVDA", "AMD"], list(notes))


def test_without_a_question_the_section_offers_a_form_and_the_symbols_you_follow():
    html = section([], {"ACME": walk("2025-01-06", 300, 1)})
    assert 'name="compare"' in html and 'action="/s/ACME#compare"' in html
    assert "each starting at 100" in html and "<svg" not in html and "Clear" not in html
    assert html.count('class="chip"') == 2 and "?compare=NVDA#compare" in html


def test_a_symbol_without_stored_prices_is_named_with_the_next_step_and_markup_is_escaped():
    html = section(
        ["NVDA"], {"ACME": walk("2025-01-06", 300, 1)}, notes=["'<b>x</b>' is not a ticker symbol."]
    )
    assert "No stored prices for NVDA" in html and 'href="/portfolio"' in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>x</b>" not in html and "<svg" not in html


def test_the_chart_and_list_show_every_line_with_its_change_and_a_way_to_remove_it():
    closes = {"ACME": walk("2025-01-06", 300, 1), "NVDA": walk("2025-01-06", 300, 2)}
    bench = walk("2025-01-06", 300, 3)
    html = section(["NVDA"], closes, bench, "SMH")
    assert html.count("<svg") == 2 and html.count("<polyline") >= 6
    assert re.search(r"<b>ACME</b><span>[-+]\d", html) and "this page" in html
    assert "benchmark, dashed" in html and "SMH" in html
    assert 'href="/s/ACME#compare" aria-label="Remove NVDA from the comparison"' in html
    assert "Each line starts at 100 on" in html and "not why and not what comes next" in html
    assert "Clear" in html and 'value="NVDA"' in html


def test_a_benchmark_you_asked_for_yourself_is_a_line_like_any_other_and_can_be_removed():
    closes = {"ACME": walk("2025-01-06", 300, 1), "SMH": walk("2025-01-06", 300, 2)}
    html = section(["SMH"], closes, closes["SMH"], "SMH")
    assert "benchmark, dashed" not in html and 'aria-label="Remove SMH from' in html


def test_four_others_fill_the_row_and_no_more_are_suggested():
    names = ["A", "B", "C", "D"]
    closes = {n: walk("2025-01-06", 300, i) for i, n in enumerate(["ACME", *names])}
    assert "Add one you follow" not in section(names, closes)


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def test_the_symbol_page_compares_when_asked_and_survives_odd_questions(client):  # noqa: F811
    page = client.get("/s/ACMEX?compare=hooli+piedp").text
    assert "Each line starts at 100 on" in page and page.count('class="cmp-x"') >= 2
    assert "<script" not in page and 'value="HOOLI PIEDP"' in page
    odd = client.get("/s/ACMEX?compare=zzzz+bad!+" + "x" * 500)
    assert odd.status_code == 200 and "No stored prices for ZZZZ" in odd.text
    assert "is not a ticker symbol" in odd.text
    plain = client.get("/s/ACMEX").text
    assert "Compare with up to four other symbols" in plain and "Each line starts" not in plain
