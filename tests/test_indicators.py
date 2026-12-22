"""Chart lines you switch on: the numbers, the drawings, the toggles and what they say."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from soberbull.analytics import technicals as tech
from soberbull.dashboard import indicators
from soberbull.dashboard.widgets import price_chart

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401


def closes(n: int = 400, seed: int = 1) -> pd.Series:
    r = np.random.default_rng(seed).normal(0.0003, 0.012, n)
    return pd.Series(100 * np.exp(np.cumsum(r)), index=pd.bdate_range("2025-01-06", periods=n))


def test_the_rsi_series_ends_where_the_single_rsi_does_and_starts_after_fourteen_changes():
    c = closes()
    s = tech.rsi_series(c)
    assert s.iloc[-1] == tech.rsi(c)
    assert s.iloc[:14].isna().all() and s.iloc[14:].notna().all()
    assert ((s.dropna() >= 0) & (s.dropna() <= 100)).all()
    assert tech.rsi_series(c.iloc[:10]).isna().all()
    assert (tech.rsi_series(pd.Series(100.0, index=c.index)).dropna() == 50.0).all()


def test_the_average_and_the_band_are_what_they_say():
    c = closes()
    avg = tech.average(c, 50)
    assert avg.iloc[:49].isna().all() and avg.iloc[-1] == c.tail(50).mean()
    low, up = tech.bands(c)
    mid = tech.average(c, 20)
    assert ((up - low).dropna() > 0).all()
    assert np.allclose(((up + low) / 2).dropna(), mid.dropna())
    spread = float(c.tail(20).std(ddof=0))
    assert abs(float(up.iloc[-1] - mid.iloc[-1]) - 2 * spread) < 1e-9


def test_a_line_that_has_too_little_history_is_off_and_says_so():
    short = closes(60)
    _, _, have = indicators.overlays(short)
    assert have == {"sma50": True, "sma200": False, "band": True, "rsi": True}
    html = indicators.toggles_html(have)
    assert html.count('type="checkbox"') == 4
    assert re.search(r'id="ind-sma200" disabled', html)
    assert "Not enough stored days" in html
    assert "disabled" not in html.split('id="ind-rsi"')[1].split(">")[0]


def test_the_drawings_are_clipped_and_do_not_move_the_price_picture():
    c = closes()
    lines, band, _ = indicators.overlays(c)
    plain = price_chart(c)
    drawn = price_chart(c, lines=lines, band=band)
    for name in ("sma50", "sma200", "band"):
        assert f'class="ind ind-{name}" clip-path="url(#pc-chart)"' in drawn
    assert 'id="pc-chart-sm"' in drawn and "ind-" not in plain

    def price_points(html: str) -> str:
        return re.search(r'<polyline class="draw"[^>]*points="([^"]+)"', html).group(1)  # type: ignore[union-attr]

    assert price_points(plain) == price_points(drawn)  # a toggle must not rescale the chart


def test_the_band_is_one_closed_shape_along_the_lower_edge_and_back_on_the_upper():
    c = closes()
    _, band, _ = indicators.overlays(c)
    html = price_chart(c, band=band)
    pts = re.search(r'ind-band[^>]*><polygon points="([^"]+)"', html).group(1).split()  # type: ignore[union-attr]
    xs = [float(p.split(",")[0]) for p in pts]
    turn = xs.index(max(xs))
    assert xs[: turn + 1] == sorted(xs[: turn + 1]) and xs[turn + 1 :] == sorted(
        xs[turn + 1 :], reverse=True
    )
    assert len(pts) % 2 == 0


def test_the_rsi_strip_marks_the_zones_and_keeps_markup_out_of_its_text():
    strip = indicators.rsi_strip(closes())
    assert strip.count("<svg") == 2 and "stroke-dasharray" in strip
    assert ">30</text>" in strip and ">70</text>" in strip and "now " in strip
    assert indicators.rsi_strip(closes(10)) == ""


def test_the_symbol_page_has_the_toggles_above_the_chart_and_the_sentence_that_it_is_the_past(
    client,  # noqa: F811
):
    page = client.get("/s/ACMEX").text
    assert page.count('type="checkbox" id="ind-') == 4
    assert page.index("Add to the chart") < page.index('class="chartbox"')
    assert "describe the past" in page and "not signals" in page and "<script" not in page
    assert "rsi-strip" in page
