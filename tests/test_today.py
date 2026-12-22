"""Today: the morning questions answered from the store, with every empty state worded."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from soberbull import cli, profile, today
from soberbull.dashboard.today_view import page_body
from soberbull.store import Store

from .test_dashboard import vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
HELD = '[symbols.ACME]\nnews = "none"\n[portfolio.positions]\nACME = { shares = 10, cost = 90 }\n'
WATCHED = '[watchlists]\nmine = ["ACME"]\n[symbols.ACME]\nnews = "none"\n'


def stored(tmp_path, text: str, last_day: str = "2026-12-14", last_move: float = -0.05):
    """A store with 300 business days of prices ending on `last_day`, the last day moving by
    `last_move`."""
    store = Store(tmp_path / "s.sqlite")
    days = pd.bdate_range(end=last_day, periods=300)
    steps = np.random.default_rng(3).normal(0, 0.01, 300)
    steps[-1] = last_move
    close = pd.Series(100 * np.exp(np.cumsum(steps)), index=days)
    frame = pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": 1e6}
    )
    store.save_bars("alphavantage", "ACME", frame)
    return store, profile.parse(text)


def test_a_portfolio_day_is_told_in_one_sentence_with_who_is_behind_it(tmp_path):
    store, prof = stored(tmp_path, HELD)
    t = today.build(store, prof, NOW)
    assert t.headline.kind == "portfolio" and t.headline.ret < -0.04
    assert t.headline.text.startswith("Your portfolio fell 4") and "yesterday" in t.headline.text
    assert t.headline.money.endswith("USD") and t.headline.money.startswith("-")
    assert t.drivers[0].symbol == "ACME" and t.drivers[0].points < 0  # it is the whole portfolio


def test_the_demo_names_who_moved_it_what_flags_it_has_and_how_the_market_did(folder):  # noqa: F811
    # the demo's own numbers: ACMEX fell 5.2% against a benchmark that rose
    store = Store(folder / "store.sqlite")
    try:
        t = today.build(store, profile.load(folder / "config.toml"), datetime.now(UTC))
    finally:
        store.close()
    assert t.headline.text.startswith("Your portfolio fell") and "Most of it came from ACMEX" in (
        t.headline.story
    )
    top = t.drivers[0]
    assert top.symbol == "ACMEX" and top.why and "DEMOX" in top.market
    assert {"thesis tripwire", "new filing", "large move"} <= set(top.flags)
    assert any("HOOLI" in a.text and a.estimated for a in t.ahead)  # an estimate says so
    assert all(a.kind != "run" for a in t.ahead)  # housekeeping stays off this page
    assert t.headlines and t.backdrop and t.watch
    followed = {"ACMEX", "HOOLI", "PIEDP", "DEMOX"}
    names = {i.symbol for i in t.ideas.found}
    assert names and t.chatter and not (names | {c["symbol"] for c in t.chatter}) & followed


def test_without_positions_the_watchlist_is_told_instead(tmp_path):
    store, prof = stored(tmp_path, WATCHED)
    t = today.build(store, prof, NOW)
    assert t.headline.kind == "watch" and "ACME" in t.headline.text
    assert t.headline.ret is None and t.drivers[0].symbol == "ACME"


def test_an_empty_profile_and_an_empty_store_say_what_to_do_next(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    t = today.build(store, profile.parse(""), NOW)
    assert t.headline.kind == "none" and "Portfolio page" in t.gaps["headline"]
    assert not t.drivers and not t.ideas.found and "`soberbull ideas`" in today.text(t)
    assert "Nothing of yours is due" in t.gaps["ahead"]
    assert "no economic calendar" in today.text(t)  # the calendar gap is always named
    held = today.build(store, profile.parse(HELD), NOW)  # positions but no prices
    assert held.headline.kind == "none" and "Refresh data" in held.gaps["headline"]


def test_old_prices_are_named_but_a_weekend_is_not_a_problem(tmp_path):
    store, prof = stored(tmp_path, HELD, last_day="2026-12-11")  # Friday, now is Tuesday
    old = today.build(store, prof, NOW).headline
    assert "2026-12-11" in old.note and "Refresh data" in old.note
    assert "on Fri 11 Dec" in old.text
    other = tmp_path / "b"
    other.mkdir()
    store2, prof2 = stored(other, HELD, "2026-12-14")
    assert today.build(store2, prof2, NOW).headline.note == ""


def test_days_are_worded_for_people():
    assert today.day_words("2026-12-14", "2026-12-15") == "yesterday"
    assert today.day_words("2026-12-15", "2026-12-15") == "today"
    assert today.day_words("2026-12-11", "2026-12-15") == "on Fri 11 Dec"


def test_what_is_ahead_is_grouped_by_distance(tmp_path):
    store, prof = stored(tmp_path, HELD)
    t = today.build(store, prof, NOW)
    base = NOW.date()
    t.ahead = [
        today.glance.Ahead(base, "a", "review"),
        today.glance.Ahead(base + timedelta(days=3), "b", "review"),
        today.glance.Ahead(base + timedelta(days=20), "c", "earnings", True),
    ]
    names = [name for name, _ in today.days_group(t)]
    assert names == ["Today", "Next 7 days", "Later"]
    t.ahead = t.ahead[2:]
    assert [name for name, _ in today.days_group(t)] == ["Later"]


def test_the_text_version_has_every_question_and_no_advice(tmp_path):
    store, prof = stored(tmp_path, HELD)
    out = today.text(today.build(store, prof, NOW))
    for heading in (
        "What moved it",
        "In the world",
        "Coming up",
        "Keep an eye on",
        "Ideas to read",
    ):
        assert heading in out
    assert "not a forecast and not advice" in out
    for word in ("buy now", "sell now", "will rise", "target price"):
        assert word not in out.lower()


def test_the_command_line_prints_it(tmp_path, capsys, monkeypatch):
    store, _ = stored(tmp_path, HELD)
    store.close()
    config = tmp_path / "config.toml"
    config.write_text(HELD, encoding="utf-8")
    monkeypatch.setenv("SOBERBULL_CONFIG", str(config))
    assert cli.main(["today", "--store", str(tmp_path / "s.sqlite")]) == 0
    assert "Your portfolio fell" in capsys.readouterr().out
    assert cli.main(["today", "--store", str(tmp_path / "missing.sqlite")]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out


def test_the_page_answers_the_five_questions_in_the_demo(client):  # noqa: F811
    r = client.get("/today")
    assert r.status_code == 200
    page = r.text
    for heading in (
        "What moved it",
        "In the world",
        "Coming up",
        "Keep an eye on",
        "Ideas to read",
    ):
        assert f"<h2>{heading}" in page
    assert "Your portfolio fell 3.0% yesterday" in page or "Your portfolio fell" in page
    assert 'action="/ask"' in page and "Why did it move?" in page
    assert 'aria-current="page"' in page  # the Today tab is the current one


def test_the_navigation_is_five_places_and_more_lists_the_rest(client):  # noqa: F811
    nav = client.get("/today").text.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert nav.count("<a ") == 5
    more = client.get("/more")
    assert more.status_code == 200
    for name in ("Your desk", "Journal", "Scan", "Assistant", "Explore", "Runs"):
        assert name in more.text
    on = client.get("/journal").text.split("<nav", 1)[1].split("</nav>", 1)[0]
    assert 'class="on" aria-current="page">More<' in on  # a page behind More lights it up


def test_the_first_visit_lands_on_today(client):  # noqa: F811
    from .test_dashboard import TOKEN

    assert client.get(f"/?token={TOKEN}").headers["location"] == "/today"


def test_outside_text_is_escaped(tmp_path):
    store, prof = stored(tmp_path, HELD)
    t = today.build(store, prof, NOW)
    t.headlines = [
        {"symbol": "ACME", "title": "<script>alert(1)</script>", "publisher": "<b>x</b>",
         "published": NOW.isoformat(), "url": "javascript:alert(1)"}
    ]  # fmt: skip
    evil = today.ideas.Idea("EVIL", "<img src=x onerror=1>", 1, 1.0, None, t.today, t.today)
    t.ideas = today.ideas.Ideas([evil])
    html = page_body(t, lambda text, kind="": f"<p>{text}</p>", NOW)
    assert "<script>" not in html and "<img src=x" not in html and "<b>x</b>" not in html
    assert "javascript:" not in html  # only http(s) addresses become links


def note_html(text, kind=""):
    return f"<p>{text}</p>"


def test_the_builder_keeps_what_the_charts_need(tmp_path):
    store, prof = stored(tmp_path, HELD)
    t = today.build(store, prof, NOW)
    d = t.drivers[0]
    assert len(d.spark) == today.SPARK_DAYS and d.weight == 1.0  # one holding is all of it
    assert t.history is not None and len(t.history) > 100
    assert t.value and t.invested and t.currency == "USD" and t.vol is not None
    assert "[" not in today.text(t).split("What moved it")[1].split("In the world")[0]


def test_every_holding_is_drawn_but_the_terminal_lists_the_first_three():
    drivers = [today.Driver(f"S{i}", 0.01 * i, points=float(i), weight=0.2) for i in range(1, 6)]
    t = today.Today(generated=NOW.isoformat(), today="2026-12-15", drivers=drivers)
    t.headline = today.Headline(
        "portfolio", "Your portfolio rose 3.0% yesterday.", 0.03, day="2026-12-14"
    )
    assert page_body(t, note_html, NOW).count('class="tdm"') == 5
    listed = today.text(t).split("What moved it")[1].split("In the world")[0]
    assert listed.count("%") >= 3 and "S4" not in listed and "S5" not in listed


def test_the_bars_run_right_for_a_gain_left_for_a_loss_on_one_scale():
    big = today.Driver("AAA", -0.05, points=-3.4, weight=0.6)
    small = today.Driver("BBB", 0.01, points=0.34, weight=0.4)
    t = today.Today(generated=NOW.isoformat(), today="2026-12-15", drivers=[big, small])
    t.headline = today.Headline("portfolio", "Your portfolio fell 3.0% yesterday.", -0.03)
    html = page_body(t, note_html, NOW)
    assert 'class="neg" style="width:50.0%"' in html  # the biggest part fills half the track
    assert 'class="pos" style="width:5.0%"' in html  # a tenth of it, on the other side
    assert html.count('class="tdm"') == 2 and "60% of the value" in html


def test_a_row_without_a_part_of_the_move_is_scaled_by_its_own_move():
    watched = today.Driver("AAA", 0.02)
    t = today.Today(generated=NOW.isoformat(), today="2026-12-15", drivers=[watched])
    t.headline = today.Headline("watch", "Nothing moved much.", None, day="2026-12-14")
    assert 'class="pos" style="width:50.0%"' in page_body(t, note_html, NOW)
    flat = today.Driver("BBB", 0.0, points=0.0)
    t.drivers = [flat]
    assert 'style="width' not in page_body(t, note_html, NOW)  # no move, no bar, no crash


def test_the_monogram_is_stable_escaped_and_fetches_nothing():
    from soberbull.dashboard.widgets import avatar

    assert avatar("MU") == avatar("MU") and avatar("MU") != avatar("NVDA")
    assert ">MU<" in avatar("MU") and "<img" not in avatar("MU") and "http" not in avatar("MU")
    evil = avatar("<b>x")
    assert "<b>" not in evil and "&lt;B" in evil


def test_the_market_tiles_are_neutral_and_say_nothing_about_good_or_bad():
    t = today.Today(generated=NOW.isoformat(), today="2026-12-15")
    t.headline = today.Headline("watch", "Nothing moved much.", None, day="2026-12-14")
    t.markets = [
        {"label": "US 10-year yield", "display": "4.29%", "change": "-0.02 points",
         "up": False, "spark": [4.3, 4.31, 4.29]}
    ]  # fmt: skip
    html = page_body(t, note_html, NOW)
    assert "US 10-year yield" in html and 'class="spark flat"' in html
    assert 'class="spark down"' not in html and 'class="spark up"' not in html


def test_the_cards_say_what_is_missing_when_there_is_nothing_to_draw():
    t = today.Today(generated=NOW.isoformat(), today="2026-12-15")
    t.gaps = {"headline": "Nothing is stored yet.", "drivers": "Nothing to split up yet.",
              "backdrop": "No market context is collected.", "world": "No headline.",
              "ahead": "Nothing due."}  # fmt: skip
    html = page_body(t, note_html, NOW)
    for gap in ("Nothing is stored yet.", "No market context is collected.", "No headline.",
                "Nothing due.", "none has been read yet"):  # fmt: skip
        assert gap in html
    assert "<svg" not in html and "tdfig" not in html  # no key figures without a portfolio


def test_the_page_uses_the_whole_width_and_picks_its_range(client):  # noqa: F811
    page = client.get("/today?range=1Y").text
    assert 'class="d-' in page and " wide" in page.split("<body", 1)[1].split(">", 1)[0]
    assert 'class="tdgrid"' in page and page.count('class="tdcell') >= 6
    assert '<a href="/today?range=1Y" aria-current=true class=on>1Y</a>' in page
    assert "<script" not in page.lower() and 'class="av"' in page
    assert 'class="tdgrid"' not in client.get("/portfolio").text  # other pages keep their width
    bad = client.get("/today?range=%3Cscript%3E").text  # an unknown range falls back to 3M
    assert "aria-current=true class=on>3M</a>" in bad and "<script>" not in bad
