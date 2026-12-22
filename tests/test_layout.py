from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from starlette.testclient import TestClient

from soberbull import ui_prefs
from soberbull.connectors.base import InsiderTrade, NewsItem
from soberbull.dashboard import create_app
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401
from .test_morning import NOW, bars


@pytest.fixture
def desk(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    path = tmp_path / "desk.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    store = Store(path)
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (
        '[defaults]\nprovider = "alphavantage"\n[watchlists]\nsemis = ["MU", "NVDA"]\n'
        '[symbols.MU]\nquery = "Micron"\n'
    )
    yesterday = NOW - timedelta(days=1)
    recent = datetime.now(UTC) - timedelta(hours=2)  # the dashboard looks at the real clock
    store.save_bars("alphavantage", "MU", bars(yesterday, -0.10, n=120))
    store.save_bars("alphavantage", "NVDA", bars(yesterday, 0.002, n=120, seed=2))
    store.save_items(
        "news",
        [
            NewsItem("Micron guides lower", "x.com", "https://x/1", recent, "alphavantage",
                     sentiment=-0.3, sentiment_label="Bearish"),
            NewsItem("Honeywell spin-off", "x.com", "https://x/2", recent, "alphavantage"),
        ],
        symbol="MU",
    )  # fmt: skip
    day = (NOW - timedelta(days=10)).strftime("%Y-%m-%d")
    store.save_insiders(
        [
            InsiderTrade("0000000000-26-000001", "MU", "Joe Roe", "CEO", "S", day, day, 50, 80.0,
                         4000.0, False, True, 900, ""),
            InsiderTrade("0000000000-26-000002", "MU", "Jane Doe", "CFO", "P", day, day, 10, 80.0,
                         800.0, True, False, 100, ""),
        ]
    )  # fmt: skip
    run = store.start_run("prices", NOW.isoformat(timespec="seconds"))
    store.finish_run(run)
    store.close()
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def layout(client, csrf, **data):
    return client.post("/layout", data={"csrf": csrf, **data}, headers=ORIGIN)


def test_density_ticker_and_overview_options_change_the_page(desk):
    csrf = csrf_of(desk)
    page = desk.get("/").text
    assert 'class="d-comfortable wide"' in page and 'class="tape"' in page
    assert '<details class="layout">' in page and 'action="/layout"' in page
    layout(desk, csrf, density="compact", ticker="still", overview="tiles")
    page = desk.get("/").text
    assert 'class="d-compact wide"' in page and 'class="tape still"' in page
    assert '<option value="compact" selected>' in page and '<option value="tiles" selected>' in page
    assert 'class="heat"' in page and 'href="/s/MU"' in page  # the tiles link to the symbol page
    assert (
        'class="tile"' in page and "<button" not in page.split('class="heat"')[1].split("</div>")[0]
    )
    layout(desk, csrf, ticker="off", overview="table")
    page = desk.get("/").text
    assert 'class="tape' not in page and 'class="heat"' not in page and "<th>Symbol</th>" in page


def test_a_still_ticker_shows_every_symbol_once_and_a_moving_one_runs_twice(desk):
    csrf = csrf_of(desk)
    layout(desk, csrf, ticker="still")
    still = desk.get("/").text
    layout(desk, csrf, ticker="moving")
    moving = desk.get("/").text
    count = lambda html: html.count('<span class="q"><b>MU</b>')  # noqa: E731
    assert count(still) == 1 and count(moving) > 1 and 'aria-hidden="true"' in moving


def test_the_overview_table_says_more_than_prices(desk):
    page = desk.get("/").text
    for head in ("5 days", "Volatility, 20 days a year", "Insiders, 90 days", "Latest filing"):
        assert head in page
    assert "Headlines naming it" in page
    assert "1 buy · 1 sell" in page and "(1 planned)" in page  # what insiders did, MU
    assert "1 of 2 name it" in page and "-0.30" in page  # one of two headlines names Micron
    assert "none" in page  # NVDA: no insiders, no filings, no headlines
    assert "What changed" in page and "statistical checks ran" in page
    assert "How is this meant?" in page and "by chance alone" in page


def test_the_digest_carries_the_context_behind_each_row(desk):
    from soberbull import morning
    from soberbull.profile import parse

    st = Store(__import__("os").environ["SOBERBULL_STORE"])
    prof = parse(
        '[defaults]\nprovider = "alphavantage"\n[watchlists]\nsemis = ["MU", "NVDA"]\n'
        '[symbols.MU]\nquery = "Micron"\n'
    )
    ctx = morning.build(st, prof, NOW).context
    st.close()
    assert set(ctx) == {"MU", "NVDA"}
    mu = ctx["MU"]
    assert (mu["buys"], mu["sells"], mu["planned_sells"]) == (1, 1, 1)
    assert (mu["news"], mu["news_named"]) == (2, 1) and mu["sentiment"] == pytest.approx(-0.3)
    assert mu["vol"] and mu["vol"]["annualised"] > 0 and mu["filing"] is None
    assert (ctx["NVDA"]["buys"], ctx["NVDA"]["news"]) == (0, 0) and ctx["NVDA"]["sentiment"] is None


def test_preferences_are_validated_merged_and_survive_a_broken_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "sub" / "ui.json"))
    assert ui_prefs.load() == ui_prefs.DEFAULTS
    saved = ui_prefs.save({"density": "compact", "look": "terminal", "other": "x"})
    assert saved["density"] == "compact" and "look" not in saved  # there is one look
    assert (
        ui_prefs.save({"density": "huge"})["density"] == "compact"
    )  # an invalid value is kept out
    assert ui_prefs.save({"ticker": "off"}) == {
        **ui_prefs.DEFAULTS,
        "density": "compact",
        "ticker": "off",
    }
    (tmp_path / "sub" / "ui.json").write_text("{not json", encoding="utf-8")
    assert ui_prefs.load() == ui_prefs.DEFAULTS
    (tmp_path / "sub" / "ui.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    assert ui_prefs.load() == ui_prefs.DEFAULTS
    (tmp_path / "sub" / "ui.json").write_text(  # an old file that chose the Terminal look
        json.dumps({"look": "terminal", "ticker": "still"}), encoding="utf-8"
    )
    assert ui_prefs.load() == {**ui_prefs.DEFAULTS, "ticker": "still"}


def test_the_wide_table_gets_the_full_width_and_the_half_widgets_share_a_row(desk):
    page = desk.get("/").text
    assert '<div class="tablewrap"><table class="wl">' in page
    # the table sits in a full-width widget, after what changed (the reading order: where you
    # stand, what needs a look, then the details)
    assert 'data-widget="watchlist" data-span="12" style="--span:12"' in page
    assert page.index('data-widget="changes"') < page.index('data-widget="watchlist"')
    assert page.index("</table></div>") < page.index('data-widget="status"')
    assert '<div class="split">' not in page
    assert ".tablewrap{overflow-x:auto" in page and ".desk{display:grid" in page


# ── the symbol page ────────────────────────────────────────────────────────


def test_the_symbol_page_draws_the_chart_with_events_and_the_details(desk):
    page = desk.get("/s/MU").text
    assert 'class="chart"' in page and "<script" not in page.lower()
    assert "insider purchase" in page and "insider sale" in page  # in the chart and the legend
    # the two trades of the fixture, a tick on each drawing, each a link to that day's report
    assert len(re.findall(r'<a class="mk" href="/explore\?symbol=', page)) >= 4
    for part in (
        "<h2>What changed</h2>",
        "<h2>Is anything unusual?</h2>",
        "<h2>Insiders, 90 days</h2>",
        "After past events",
        "After insider sales:",
    ):
        assert part in page  # fmt: skip
    assert "Micron guides lower" in page and "may be about another company" in page  # Honeywell
    assert "not a forecast" in page and 'href="/"' in page
    assert 'href="/s/MU"' in desk.get("/").text  # the overview links to it


def test_the_symbol_page_refuses_bad_and_unknown_symbols(desk):
    assert desk.get("/s/not%20a%20ticker!").status_code == 400
    r = desk.get("/s/ZZZZ")
    assert r.status_code == 404 and "No price history" in r.text


def test_the_chart_rebases_the_benchmark_ignores_marks_outside_and_escapes_text():
    import numpy as np
    import pandas as pd

    from soberbull.dashboard import price_chart

    index = pd.date_range("2026-01-01", periods=60, freq="D")
    close = pd.Series(100 + np.arange(60.0), index=index)
    bench = pd.Series(50 + np.arange(60.0) * 0.5, index=index)
    marks = [
        (pd.Timestamp("2026-02-01"), "buy", "<b>Jane</b>"),
        (pd.Timestamp("2025-01-01"), "sell", "before the chart"),  # outside: no tick
        (pd.Timestamp("2026-02-10"), "other", "unknown kind"),  # unknown kind: no tick
    ]
    both = price_chart(close, bench, "SMH", marks)
    svg = both.split("</svg>")[0]  # the wide drawing; the narrow one is the same with other sizes
    assert both.count("<svg") == 2
    assert svg.count("<polyline") == 2 and 'stroke-dasharray="4 3"' in svg  # price and benchmark
    assert svg.count("<g><title>") == 1 and "&lt;b&gt;Jane" in svg and "<b>Jane" not in svg
    assert "2026-01-01" in svg and "2026-03-01" in svg and "<script" not in svg
    assert price_chart(close.head(1)) == "" and price_chart(close.iloc[:0]) == ""
    flat = price_chart(pd.Series([5.0] * 10, index=index[:10]))
    assert "NaN" not in flat and "inf" not in flat.lower()  # a flat line must not divide by zero


def test_every_wide_table_sits_in_a_frame_that_scrolls(desk):
    """`scripts/ui_audit.py` found the brief's watchlist table cut off on a phone: the page hides
    sideways overflow, so a table outside a scrolling frame loses its right-hand columns."""
    import re

    for path in ("/", "/brief", "/portfolio", "/s/MU"):
        page = desk.get(path).text
        body = page.split("</style>")[1]
        for match in re.finditer(r"<table\b", body):
            before = body[: match.start()]
            assert before.rstrip().endswith('<div class="tablewrap">'), (path, before[-80:])


# ── what a finishing pass found on phones, in the empty first-run state and in the charts ──


def test_a_chart_is_drawn_wide_and_narrow_and_keeps_its_own_label_with_marks_on_it():
    """On a phone the wide drawing shrank its labels to about 4 px; a narrow canvas has its own,
    readable ones. And a loop variable once overwrote the label, so a chart with marks was named
    after its last mark ("filing") for screen readers."""
    import pandas as pd

    from soberbull.dashboard.desk_css import DESK_CSS
    from soberbull.dashboard.widgets import price_chart

    close = pd.Series(range(1, 61), index=pd.date_range("2026-01-01", periods=60), dtype=float)
    marks = [
        (pd.Timestamp("2026-02-10"), "filing", "8-K"),
        (pd.Timestamp("2026-02-12"), "buy", "x"),
    ]
    svg = price_chart(close, None, "", marks, label="the portfolio")
    assert svg.count("<svg") == 2 and 'class="chart"' in svg and 'class="chart sm"' in svg
    assert 'viewBox="0 0 820 280"' in svg and 'viewBox="0 0 400 250"' in svg
    assert svg.count('aria-label="the portfolio, last 60 days"') == 2  # not "filing, ..."
    narrow = svg.split("</svg>")[1]
    assert narrow.count('x2="338"') == 5  # room for the price labels on the right (400 - 62)
    assert svg.count("2026-02-10 filing: 8-K") == 2  # the marks are on both drawings
    assert ".chart.sm{display:none}" in DESK_CSS
    assert ".chart:not(.sm){display:none}.chart.sm{display:block}" in DESK_CSS
    assert price_chart(close.head(1)) == ""


def test_an_empty_store_gives_the_symbol_page_a_next_step_not_a_dead_end(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "nothing.sqlite"))
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE)
    assert c.get(f"/?token={TOKEN}", follow_redirects=False).status_code == 303
    page = c.get("/s/MU").text
    assert "<h1>MU</h1>" in page and "Nothing collected yet" in page
    assert 'href="/runs">Open Runs to collect</a>' in page and 'href="/">Overview</a>' in page
