from __future__ import annotations

import re
from datetime import timedelta

import pytest

from soberbull import commands
from soberbull.dashboard import heat_tiles, treemap
from soberbull.profile import parse
from soberbull.store import Store

from .test_dashboard import BASE, TOKEN, OfflineProviders, vault  # noqa: F401
from .test_morning import NOW, PROFILE, bars, news

CELL = 160 * 90


def test_the_treemap_fills_the_area_in_proportion_without_overlap():
    items = [("A", 50.0), ("B", 25.0), ("C", 15.0), ("D", 7.0), ("E", 3.0)]
    rects = treemap(items)
    assert set(rects) == {"A", "B", "C", "D", "E"}
    assert sum(w * h for _, _, w, h in rects.values()) == pytest.approx(CELL)
    for key, weight in items:
        _, _, w, h = rects[key]
        assert w * h == pytest.approx(CELL * weight / 100, rel=1e-9)
    for x, y, w, h in rects.values():
        assert x >= -1e-9 and y >= -1e-9 and x + w <= 160 + 1e-9 and y + h <= 90 + 1e-9
    boxes = list(rects.values())
    for i, (x1, y1, w1, h1) in enumerate(boxes):
        for x2, y2, w2, h2 in boxes[i + 1 :]:
            overlap_w = min(x1 + w1, x2 + w2) - max(x1, x2)
            overlap_h = min(y1 + h1, y2 + h2) - max(y1, y2)
            assert overlap_w <= 1e-9 or overlap_h <= 1e-9


def test_the_treemap_handles_one_item_equal_items_and_nothing():
    assert treemap([]) == {}
    assert treemap([("A", 3.0)]) == {"A": (0.0, 0.0, 160.0, 90.0)}
    rects = treemap([(c, 1.0) for c in "ABCD"])
    areas = {round(w * h, 6) for _, _, w, h in rects.values()}
    assert areas == {round(CELL / 4, 6)}
    zero = treemap([("A", 0.0), ("B", 0.0)])  # no weights at all must still lay out
    assert sum(w * h for _, _, w, h in zero.values()) == pytest.approx(CELL)


def row(symbol, ret1, z, volume=1e6, close=100.0):
    return {
        "symbol": symbol,
        "close": close,
        "ret1": ret1,
        "ret5": None,
        "z": z,
        "day": "2026-11-02",
        "note": "",
        "spark": [100.0, 101.0, close],
        "volume": volume,
    }


def test_tiles_show_direction_with_a_sign_and_colour_strength_follows_the_move_size():
    html = heat_tiles([row("UP", 0.02, 3.5), row("DOWN", -0.02, -0.4), row("NEW", 0.0, None)])
    assert "▲ 2.0%" in html and "▼ 2.0%" in html
    strong = re.search(r'href="/s/UP".*?color-mix\(in srgb,var\(--ok\) (\d+)%', html).group(1)
    weak = re.search(r'href="/s/DOWN".*?color-mix\(in srgb,var\(--bad\) (\d+)%', html).group(1)
    assert int(strong) > int(weak) and int(strong) == 72  # three sigma or more is full strength
    assert "z n/a" in html and "<script" not in html


def test_a_symbol_with_a_hostile_name_is_escaped_in_the_tile():
    html = heat_tiles([row("<b>", 0.01, 1.0)])
    assert 'href="/s/&lt;b&gt;"' in html and '<span class="sym">&lt;b&gt;</span>' in html
    assert "<b>" not in html


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    path = tmp_path / "term.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    store = Store(path)
    store.save_bars("alphavantage", "MU", bars(NOW - timedelta(days=1), -0.10))
    store.save_bars("alphavantage", "NVDA", bars(NOW - timedelta(days=1), 0.002, seed=2))
    run = store.start_run("prices", NOW.isoformat(timespec="seconds"))
    store.log_item(run, "prices", "alphavantage", "MU", "ok")
    store.log_item(run, "news", "alphavantage", "MU", "failed", "HTTP 429")
    store.finish_run(run)
    store.save_items(
        "news",
        [news("Chip stocks slide", "https://x.test/a", NOW - timedelta(hours=5))],
        symbol="MU",
    )
    yield store
    store.close()


@pytest.fixture
def long_history(tmp_path, monkeypatch):
    path = tmp_path / "long.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    store = Store(path)
    for sym, move, seed in (("MU", -0.10, 1), ("NVDA", 0.002, 2)):
        store.save_bars("alphavantage", sym, bars(NOW - timedelta(days=1), move, n=300, seed=seed))
    run = store.start_run("prices", NOW.isoformat(timespec="seconds"))
    store.finish_run(run)
    yield store
    store.close()


def test_the_checks_text_runs_the_four_descriptive_checks_and_says_what_they_are(seeded):
    out = commands.checks_text(seeded, PROFILE, "MU", NOW)
    for title in (
        "Change in the average return",
        "Co-movement with the benchmark",
        "Volatility regime",
        "Daily moves, past year",
    ):
        assert title in out
    assert "not a forecast and not a signal" in out and "(* unusual" in out
    assert "No benchmark in the store" in out  # SMH is not stored in this fixture
    assert "Not enough history" in out  # 80 bars are too few for the volatility regime
    assert "nothing to check" in commands.checks_text(seeded, PROFILE, "ZZZ", NOW)


def test_a_long_enough_history_shows_the_unusual_checks_in_the_brief(long_history):
    from soberbull import morning

    d = morning.build(long_history, PROFILE, NOW)
    assert "MU" in d.checks and "NVDA" not in d.checks
    assert all("Volatility regime" in c or "Change in" in c for c in d.checks["MU"])
    text = d.render()
    assert "Unusual against their own history (descriptive, not a signal)" in text
    # two symbols; the benchmark is not stored, so only two of the three flagging checks can run
    assert d.checks_run == 4 and d.checks_flagged >= 1
    assert "4 statistical checks ran" in text and "about 0.2 would show up by chance alone" in text
    assert morning.build(long_history, parse("[watchlists]\nw = []\n"), NOW).checks == {}
