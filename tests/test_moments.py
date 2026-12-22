"""Days that stand out: the maths, the links on the chart and the list under it."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from soberbull.analytics.returns import key_moments, move_stats
from soberbull.dashboard.widgets import price_chart

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

DAYS = pd.bdate_range("2025-01-06", periods=300)


def prices(shocks: dict[int, float] | None = None, seed: int = 1) -> pd.Series:
    r = np.random.default_rng(seed).normal(0.0, 0.01, len(DAYS))
    for i, move in (shocks or {}).items():
        r[i] = move
    return pd.Series(100 * np.exp(np.cumsum(r)), index=DAYS)


def test_a_crash_is_the_first_day_that_stands_out_with_the_z_the_report_uses():
    close = prices({250: -0.12, 270: 0.08})
    found = key_moments(close)
    assert [d for d, _, _ in found[:2]] == [DAYS[250], DAYS[270]]
    day, change, z = found[0]
    assert change < -0.10 and z < -8
    frame = pd.DataFrame({"close": close, "volume": 1.0})
    assert z == move_stats(frame, day).z  # one definition of "unusual" in the answer and here


def test_a_calm_history_has_no_days_that_stand_out_and_at_most_three_are_named():
    assert key_moments(pd.Series(100.0, index=DAYS)) == []
    quiet = pd.Series(100 + np.cumsum(np.random.default_rng(3).normal(0, 0.002, 300)), index=DAYS)
    quiet.iloc[250] *= 1.01  # five times the usual swing, but only 1%: not named
    assert key_moments(quiet) == []
    wild = prices({i: 0.1 * (-1) ** i for i in range(200, 260, 7)})
    assert 1 <= len(key_moments(wild)) <= 3


def test_a_day_is_judged_only_by_the_days_before_it():
    close = prices({250: -0.12})
    later = close.copy()
    later.iloc[251:] *= 3.0  # nothing after the day may change what the day was
    z_before = {d: z for d, _, z in key_moments(close)}
    z_after = {d: z for d, _, z in key_moments(later)}
    assert z_before[DAYS[250]] == z_after[DAYS[250]]


def test_too_short_a_history_names_nothing():
    assert key_moments(prices({40: -0.2}).iloc[:50]) == []


def test_chart_marks_link_to_the_report_of_that_day_and_carry_a_label():
    close = prices({250: -0.12})
    moments = key_moments(close)
    marks = [(DAYS[200], "buy", "A Founder (CEO), 100 shares")]
    html = price_chart(close, None, "", marks, moments=moments, why="ACME")
    assert f"/explore?symbol=ACME&amp;date={DAYS[250]:%Y-%m-%d}&amp;run=1#result" in html
    assert f"/explore?symbol=ACME&amp;date={DAYS[200]:%Y-%m-%d}&amp;run=1#result" in html
    labels = re.findall(r'<a class="mk"[^>]*aria-label="([^"]+)"', html)
    assert labels and all("Open why it moved" in x for x in labels)
    assert any("unusually large move: -11" in x for x in labels)


def test_a_chart_without_a_symbol_has_no_links_and_a_moment_outside_the_window_is_dropped():
    close = prices({250: -0.12})
    plain = price_chart(close, None, "", [], moments=key_moments(close))
    assert "<a " not in plain and "unusually large move" in plain
    old = [(DAYS[0], -0.2, -9.0)]
    assert "unusually large move" not in price_chart(close, days=100, moments=old)


def test_the_symbol_page_lists_the_days_and_the_report_opens_for_a_chosen_day(client):  # noqa: F811
    page = client.get("/s/ACMEX").text
    assert "Days that stand out" in page and "the usual swing" in page
    links = re.findall(r'<li><a href="(/explore\?symbol=ACMEX&amp;date=[^"]+)"', page)
    assert 1 <= len(links) <= 3
    answer = client.get(links[0].replace("&amp;", "&"))
    day = re.search(r"date=([0-9-]{10})", links[0]).group(1)  # type: ignore[union-attr]
    assert answer.status_code == 200 and day in answer.text
    assert "<script" not in page


def test_the_report_refuses_an_odd_date_in_the_link(client):  # noqa: F811
    r = client.get("/explore?symbol=ACMEX&date=yesterday&run=1")
    assert r.status_code == 400 and "date must look like" in r.text
