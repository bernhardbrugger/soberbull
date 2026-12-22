"""The Overview as a desk of cards: your stocks with their lines, all of them on one scale, no
holes where a widget has nothing to show, and words instead of a bare z."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pandas as pd

from soberbull import glance
from soberbull.analytics.compare import rebase
from soberbull.dashboard.compare_view import side_by_side
from soberbull.dashboard.desk import data as desk_data
from soberbull.dashboard.desk import model
from soberbull.dashboard.desk.catalog import side_by_side_widget
from soberbull.dashboard.desk.render import _filled
from soberbull.dashboard.desk_css import DESK_CSS
from soberbull.dashboard.glance_view import card, context_cards

from .test_dashboard import vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401


def line(*values, end="2026-12-21"):
    n = 40
    steps = [values[0] + (values[-1] - values[0]) * k / (n - 1) for k in range(n)]
    return pd.Series(steps, index=pd.bdate_range(end=end, periods=n), dtype=float)


def compared():
    return rebase("AAA", {"AAA": line(10, 11), "BBB": line(50, 40), "SPY": line(100, 102)})


def test_the_overview_is_one_wide_page_of_cards_without_numbered_steps(client):  # noqa: F811
    page = client.get("/").text
    assert 'class="desk cards"' in page and re.search(r'<body class="[^"]*\bwide\b', page)
    assert 'class="lvl"' not in page
    assert page.index('id="w-portfolio_chart"') < page.index('id="w-glance"')
    symbol = client.get("/s/ACMEX").text  # and a symbol's page is built the same way
    assert 'class="desk cards"' in symbol and re.search(r'<body class="[^"]*\bwide\b', symbol)


def test_every_stock_has_a_line_a_price_and_a_verdict_in_words(client):  # noqa: F811
    model.save([("glance", 12)])
    page = client.get("/").text
    assert page.count('<div class="gcard ') == 4 and page.count('<svg class="spark') == 4
    assert 'aria-label="ACMEX, last 40 days"' in page and ">Look</span>" in page
    bare = card(glance.Glance("<b>", "fine"))  # no price, no history, a hostile name
    assert "<svg" not in bare and "<b><b>" not in bare and "Nothing unusual today." in bare


def test_side_by_side_lists_the_lines_from_best_to_worst_in_their_own_colours():
    html = side_by_side(compared(), "SPY")
    listed = html.split('class="cmp-list"')[1]
    assert re.findall(r'href="/s/(\w+)"', listed) == ["AAA", "SPY", "BBB"]
    assert "+10.0%" in listed and "-20.0%" in listed and "benchmark, dashed" in listed
    assert "stroke:var(--s1)" in html and "background:var(--s2)" in listed
    assert "AAA, BBB, SPY rebased to 100 on" in html  # what a screen reader hears
    for n in range(1, desk_data.SIDE_MAX + 1):  # a colour for each line, in light and in dark
        assert DESK_CSS.count(f"--s{n}:#") == 2


def test_the_widget_says_which_symbols_are_missing_and_is_silent_without_a_picture():
    d = SimpleNamespace(side=compared(), side_bench="SPY", rows=[{}] * 7)
    assert "5 more of your symbols are not in the picture." in side_by_side_widget(d)
    d.rows = [{}] * 2
    assert "not in the picture" not in side_by_side_widget(d)
    d.side = None  # one symbol, or too little history
    assert side_by_side_widget(d) == ""


def test_the_demo_puts_its_stocks_on_one_scale(client):  # noqa: F811
    model.save([("side_by_side", 12)])
    page = client.get("/").text
    listed = page.split('class="cmp-list"')[1].split("</ul>")[0]
    assert set(re.findall(r'href="/s/(\w+)"', listed)) == {"ACMEX", "HOOLI", "PIEDP", "DEMOX"}
    assert "Each line starts at 100 on 20" in page


def test_a_card_with_nothing_to_show_leaves_no_hole():
    placed = [("a", 8), ("b", 4), ("c", 12), ("d", 7), ("e", 5), ("f", 6)]
    assert _filled(placed, {"b": "x", "c": "x", "d": "x", "f": "x"}) == {
        "a": 8, "b": 12, "c": 12, "d": 12, "e": 5, "f": 6}  # fmt: skip
    # three on a row, two of them empty; and a row left open on purpose stays open
    assert _filled([("a", 4), ("b", 4), ("c", 4), ("d", 4)], {"b": "x", "d": "x"})["b"] == 12
    assert _filled([("a", 4)], {"a": "x"}) == {"a": 4} and _filled([], {}) == {}


def test_without_a_portfolio_the_dates_take_the_whole_row(client, folder):  # noqa: F811
    config = folder / "config.toml"
    text = config.read_text(encoding="utf-8")
    config.write_text(re.sub(r"\[portfolio.*?(?=\n\[(?!portfolio)|\Z)", "", text, flags=re.S))
    model.save([("portfolio_chart", 8), ("coming_up", 4)])
    page = client.get("/").text
    assert 'id="w-portfolio_chart"' not in page
    assert 'data-widget="coming_up" data-span="12"' in page
    edit = client.get("/?edit=1").text  # the editor shows the widths you chose
    assert 'data-widget="coming_up" data-span="4"' in edit


def test_the_table_says_how_unusual_a_day_was_without_a_bare_z(client):  # noqa: F811
    model.save([("watchlist", 12)])
    page = client.get("/").text
    assert "times its usual day" in page and page.count('class="unusual"') == 1
    assert not re.search(r">z [+\-−\d]", page) and "z = " in page  # the number is in the tooltip


def test_market_tiles_carry_a_line_when_values_are_stored():
    m = {"group": "Interest rates", "label": "A <rate>", "display": "4%", "series": "fred:X"}
    html = context_cards([m], {"fred:X": [1.0, 2.0, 1.5]}, grouped=False)
    assert '<svg class="spark flat"' in html and 'class="grp"' not in html and "<rate>" not in html
    plain = context_cards([m])
    assert "<svg" not in plain and 'class="grp">Interest rates' in plain
    assert context_cards([], {}, grouped=False) == ""


def test_the_editor_uses_the_same_cards_and_keeps_its_hooks(client):  # noqa: F811
    model.save([("setup_hint", 6), ("glance", 6)])
    page = client.get("/?edit=1").text
    assert '<div class="desk cards" id="desk" data-csrf=' in page


def test_a_still_ticker_stays_on_one_line_for_people_who_want_less_motion():
    """Seen in a phone screenshot: with reduced motion the ticker wrapped into six rows."""
    rule = DESK_CSS.split("@media (prefers-reduced-motion:reduce){.tape{")[1].split("}}")[0]
    assert "overflow-x:auto" in rule and "flex-wrap:nowrap" in rule
