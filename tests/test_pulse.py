"""What matters now: the order of the facts, the scale of usual days, the chart that lights up."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from soberbull import glossary, pulse
from soberbull.dashboard.pulse_view import pulse_html, swing_html
from soberbull.dashboard.widgets import price_chart
from soberbull.glance import Ahead, Watch

from .test_demo import client, demo_env, folder, vault  # noqa: F401

TODAY = date(2026, 12, 23)


def row(sym: str, z: float | None, ret: float = 0.01) -> dict:
    return {"symbol": sym, "z": z, "ret1": ret}


def item(sym: str, kind: str, tier: str = "attention", why: bool = False) -> dict:
    return {
        "tier": tier,
        "symbol": sym,
        "text": "",
        "short": f"{sym}: {kind}",
        "why": why,
        "kind": kind,
    }


def test_a_tripwire_comes_before_a_move_and_a_stock_is_named_once():
    items = [item("AAA", "move", why=True), item("BBB", "tripwire"), item("BBB", "move")]
    p = pulse.build([row("AAA", 2.4), row("BBB", -3.0, -0.05)], items, [], [], TODAY)
    assert [f.symbol for f in p.facts] == ["BBB", "AAA"]
    assert p.facts[0].title == "Tripwire" and "3.0 times its usual day" in p.facts[0].detail
    assert p.facts[1].action == "Why did it move?" and p.more == 0


def test_what_you_hold_most_breaks_a_tie_and_the_rest_is_counted():
    items = [item(s, "move") for s in ("AAA", "BBB", "CCC", "DDD")]
    rows = [row(s, 2.5) for s in ("AAA", "BBB", "CCC", "DDD")]
    p = pulse.build(rows, items, [], [], TODAY, {"CCC": 0.8, "BBB": 0.2})
    assert [f.symbol for f in p.facts] == ["CCC", "BBB", "AAA"] and p.more == 1


def test_a_date_this_week_keeps_the_last_place_and_a_collection_run_is_not_a_date():
    items = [item(s, "move") for s in ("AAA", "BBB", "CCC")]
    rows = [row(s, 2.5) for s in ("AAA", "BBB", "CCC")]
    ahead = [
        Ahead(TODAY, "Next scheduled collection", "run"),
        Ahead(TODAY + timedelta(days=2), "Fed decision", "release"),
        Ahead(TODAY + timedelta(days=5), "AAA results", "earnings", True, "/s/AAA"),
        Ahead(TODAY + timedelta(days=20), "Too far", "release"),
    ]
    p = pulse.build(rows, items, [], ahead, TODAY)
    assert [f.kind for f in p.facts] == ["move", "move", "date"] and p.more == 1
    assert p.facts[2].title == "In 2 days: Fed decision"
    assert p.facts[2].detail == "in 5 days: AAA results (estimate)"


def test_a_close_tripwire_counts_and_a_far_one_does_not():
    near = [Watch("AAA", 0.04, "AAA: a further fall of 4.0%"), Watch("BBB", 0.25, "BBB: far")]
    p = pulse.build([row("AAA", 0.1), row("BBB", 0.1)], [], near, [], TODAY)
    assert [f.symbol for f in p.facts] == ["AAA"] and not p.facts[0].urgent


def test_good_to_know_ranks_below_what_needs_a_look_and_chatter_is_no_fact():
    items = [
        item("AAA", "insider", "info"),
        item("BBB", "review"),
        item("CCC", "attention", "info"),
    ]
    p = pulse.build([row(s, 0.2) for s in ("AAA", "BBB", "CCC")], items, [], [], TODAY)
    assert [f.symbol for f in p.facts] == ["BBB", "AAA"]


def test_the_scale_is_sorted_capped_and_leaves_out_what_cannot_be_measured():
    rows = [row(f"S{i}", i / 4 - 2) for i in range(16)] + [row("NEW", None)]
    p = pulse.build(rows, [], [], [], TODAY)
    times = [s.times for s in p.swings]
    assert times == sorted(times) and len(times) == pulse.SWINGS and p.calmer == 4
    assert p.followed == 17 and "NEW" not in [s.symbol for s in p.swings]


def test_a_quiet_day_says_so_and_an_empty_store_shows_nothing():
    quiet = pulse_html(pulse.build([row("AAA", 0.3)], [], [], [], TODAY))
    assert "A quiet day." in quiet and "your 1 stock needs a look" in quiet
    assert pulse_html(pulse.Pulse()) == "" and swing_html([]) == ""


def test_dots_stay_on_the_scale_do_not_overlap_and_text_is_escaped():
    swings = [
        pulse.Swing("<A>", -9.0, -0.2),
        pulse.Swing("B", 0.0, 0.0),
        pulse.Swing("C", 0.1, 0.001),
    ]
    html = swing_html(swings)
    assert "<A>" not in html and "left:6.0%" in html and "--lane:1" in html
    assert 'class="sw neg"' in html and html.count('class="sw calm"') == 2
    assert "&lt;A&gt; fell 20.0%, 9.0 times its usual day" in html


def series(jump: float) -> pd.Series:
    steps = [0.004 if i % 2 else -0.004 for i in range(120)]
    steps[100] = jump
    close = 100 * (1 + pd.Series(steps, index=pd.date_range("2026-01-01", periods=120))).cumprod()
    return close


def test_the_line_lights_up_only_on_a_day_that_left_the_ordinary():
    calm, fall = price_chart(series(0.004)), price_chart(series(-0.08))
    assert "lit " not in calm and 'class="halo"' in calm and "ordinary day" in calm
    assert fall.count('class="lit down"') == 2 and "lit up" not in fall  # wide and narrow
    assert fall.split('class="lit down" d="')[1].split('"')[0].count("M") == 1


def test_a_short_history_has_no_trail_and_no_key():
    html = price_chart(series(0.004).head(10))
    assert "halo" not in html and "ckey" not in html and "lasttag" in html


def test_your_levels_are_drawn_when_near_and_left_out_when_they_would_flatten_the_picture():
    close = series(-0.08)
    html = price_chart(
        close, levels=[(float(close.min()) * 0.99, "your cost"), (5.0, "your tripwire")]
    )
    assert html.count("your cost") == 2 and "your tripwire" not in html


def test_the_glossary_never_puts_markup_into_a_drawing():
    svg = "<svg><text>your tripwire 75.00</text></svg>"
    assert glossary.decorate(svg) == svg


def test_both_first_pages_open_with_what_matters_now(client):  # noqa: F811
    for path in ("/", "/today"):
        page = client.get(path).text
        assert "What matters now" in page and "Who left the ordinary?" in page
        assert page.index("What matters now") < page.index('class="chart"')
        anchor = page.split('class="pfgo" href="#')
        assert len(anchor) == 1 or f'id="{anchor[1].split(chr(34))[0]}"' in page  # goes somewhere
    page = client.get("/s/ACMEX").text
    assert "your cost" in page and 'class="symmenu"' in page and "over the days shown" in page
