"""The look that tells services apart (a mark and a colour each), the one reading order on every
page (where you stand, what needs a look, the details, the evidence), the hero with its ranges,
and the motion that stays out of the way when you ask for less of it."""

from __future__ import annotations

import re

import pytest

from soberbull.dashboard import brand
from soberbull.dashboard.desk import model
from soberbull.dashboard.desk_css import DESK_CSS
from soberbull.dashboard.hero import DEFAULT_RANGE, RANGES, range_days, tone
from soberbull.dashboard.widgets import price_chart

from .test_desk import (
    client,  # noqa: F401  (the demo-backed dashboard client)
    ids,
)


@pytest.fixture(autouse=True)
def _layout_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_DESK", str(tmp_path / "desk.json"))


def test_every_service_has_a_colour_and_a_drawing_and_the_mark_is_decorative():
    assert {"reddit", "x", "google", "coingecko", "hackernews"} <= set(brand.BRANDS)
    for key, b in brand.BRANDS.items():
        assert re.fullmatch(r"#[0-9a-f]{6}", b.color) and "<" in b.glyph and b.name, key
        html = brand.mark(key)
        assert f'data-brand="{key}"' in html and 'aria-hidden="true"' in html
        assert f"--b:{b.color}" in html and "<svg" in html
    assert brand.mark("nope") == "" and brand.accent("nope") == ""
    head = brand.heading("reddit", "What <b>Reddit</b> says")
    assert head.startswith('<h2 class="brandh">') and "&lt;b&gt;Reddit" in head  # text is escaped
    assert brand.accent("google") == "--b:#4285f4"


def test_service_widgets_carry_their_brand_into_the_page_and_the_edit_frame(client):  # noqa: F811
    assert model.REGISTRY["reddit_board"].brand == "reddit"
    assert model.REGISTRY["search_interest"].brand == "google"
    model.save([("reddit_board", 6), ("search_interest", 6)])
    page = client.get("/").text
    assert 'data-brand="reddit" style="--span:6;--b:#ff4500"' in page
    assert 'data-brand="google" style="--span:6;--b:#4285f4"' in page
    assert '<h2 class="brandh">' in page and 'class="bmark" data-brand="reddit"' in page
    edit = client.get("/?edit=1").text
    assert (
        'section class="w editing" data-widget="reddit_board" data-span="6" data-brand="reddit"'
        in edit
    )
    assert ".w[data-brand]{" in DESK_CSS and ".bmark{" in DESK_CSS


def test_a_symbol_page_has_no_numbered_steps_but_starts_with_the_price_and_what_changed(client):  # noqa: F811
    assert ids(model.reset("symbol"))[:3] == ["sym_chart", "sym_changes", "sym_status"]
    page = client.get("/s/ACMEX").text
    assert 'class="lvl"' not in page
    assert (
        page.index('class="tdnum"')
        < page.index('class="chartbox"')
        < page.index("<h2>What changed</h2>")
        < page.index('id="w-sym_status"')
        < page.index("<h2>Is anything unusual?</h2>")
    )


def test_the_portfolio_hero_has_ranges_and_an_unknown_one_means_the_usual(client):  # noqa: F811
    one_year = client.get("/portfolio").text
    assert 'class="hero"' in one_year and 'class="ranges"' in one_year
    for name, _ in RANGES:
        assert f'href="/portfolio?range={name}"' in one_year
    assert 'href="/portfolio?range=1Y" aria-current=true class=on>1Y' in one_year
    month = client.get("/portfolio?range=1M").text
    assert "aria-current=true class=on>1M" in month
    days = lambda html: int(re.search(r"value of your holdings, last (\d+) days", html).group(1))  # noqa: E731
    assert days(month) == 21 and days(one_year) > 21
    assert days(client.get("/portfolio?range=junk").text) == days(one_year)
    assert range_days("nonsense") == range_days(DEFAULT_RANGE)


def test_the_desk_widget_is_the_hero_without_ranges_but_with_a_way_to_the_detail(client):  # noqa: F811
    model.save([("portfolio_chart", 12)])
    page = client.get("/").text
    assert 'class="hero"' in page and 'href="/portfolio"' in page and "Portfolio in detail" in page
    assert 'class="ranges"' not in page and "Portfolio value" in page


def test_a_figure_that_rounds_to_zero_has_no_colour():
    assert tone(2.4) == "ok" and tone(-0.4) == "bad"
    assert tone(0.04) == "" and tone(-0.04) == "" and tone(0.0) == ""
    assert tone(-0.04, 2) == "bad"  # at two decimals it is not zero


def test_the_lines_can_draw_in_and_all_motion_waits_for_a_visitor_who_allows_it():
    import pandas as pd

    series = pd.Series(range(1, 41), index=pd.date_range("2026-01-01", periods=40), dtype=float)
    svg = price_chart(series, label="the thing")
    assert 'class="draw" pathLength="1"' in svg and 'class="area"' in svg
    assert 'aria-label="the thing, last 40 days"' in svg
    motion = DESK_CSS.split("@media (prefers-reduced-motion:no-preference){")[1]
    for rule in ("@keyframes draw", ".chart .draw{", "@keyframes grow", ".kpi:hover"):
        assert rule in motion, rule
    before = DESK_CSS.split("@media (prefers-reduced-motion:no-preference){")[0]
    for name in ("draw", "areain", "grow", "popin"):
        assert f"@keyframes {name}" not in before  # none of the new motion runs unasked
