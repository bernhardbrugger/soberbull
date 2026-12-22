from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from starlette.testclient import TestClient

from soberbull import cli, morning
from soberbull.connectors.base import Event, NewsItem
from soberbull.dashboard import create_app
from soberbull.profile import parse
from soberbull.store import Store

from .test_dashboard import BASE, TOKEN, OfflineProviders, vault  # noqa: F401

NOW = datetime(2026, 11, 3, 12, 0, tzinfo=UTC)
PROFILE = parse(
    '[defaults]\nprovider = "alphavantage"\nnews = "alphavantage"\n'
    '[watchlists]\nsemis = ["MU", "NVDA"]\n[collect]\nmacro = ["EXR/D.USD.EUR.SP00.A"]\n'
)


def bars(end: datetime, last_move: float, n: int = 80, seed: int = 1) -> pd.DataFrame:
    """Calm random bars ending on `end`, the last day moving by `last_move`."""
    rng = np.random.default_rng(seed)
    rets = rng.normal(0.0, 0.01, n)
    rets[-1] = last_move
    close = 100 * np.cumprod(1 + rets)
    index = pd.date_range(end=pd.Timestamp(end.date()), periods=n, freq="D")
    return pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": 1000.0}, index=index
    )


def news(title, url, published, sentiment=None, label=""):
    return NewsItem(
        title, "x.com", url, published, "alphavantage", publisher="Wire",
        sentiment=sentiment, sentiment_label=label,
    )  # fmt: skip


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    yesterday = NOW - timedelta(days=1)
    mu = bars(yesterday, -0.10)
    s.save_bars("alphavantage", "MU", mu)
    s.save_bars("alphavantage", "NVDA", bars(yesterday, 0.002, seed=2))
    run = s.start_run("prices", NOW.isoformat(timespec="seconds"))
    s.log_item(run, "prices", "alphavantage", "MU", "ok")
    s.finish_run(run)
    yield s
    s.close()


def test_a_large_move_is_flagged_and_a_calm_one_is_not(store):
    d = morning.build(store, PROFILE, NOW)
    assert [r["symbol"] for r in d.rows] == ["MU", "NVDA"]
    mu = d.rows[0]
    assert mu["ret1"] == pytest.approx(-0.10, abs=1e-6) and mu["z"] < -2.0
    assert len(d.alerts) == 1 and d.alerts[0].startswith("MU fell 10.0%")
    assert "z = -" in d.alerts[0] and "cause" not in d.alerts[0].lower()
    assert morning.build(store, PROFILE, NOW, alert_z=99).alerts == []


def test_a_bar_dated_today_is_not_judged_because_it_may_still_be_forming(store):
    forming = bars(NOW, 0.5).tail(1)  # a wild bar dated today
    store.save_bars("alphavantage", "NVDA", forming)
    nvda = next(r for r in morning.build(store, PROFILE, NOW).rows if r["symbol"] == "NVDA")
    assert nvda["day"] == str((NOW - timedelta(days=1)).date()) and abs(nvda["ret1"]) < 0.05


def test_fresh_data_says_how_old_it_is_and_stale_data_warns(store):
    d = morning.build(store, PROFILE, NOW)
    assert "0 h ago" in d.run_summary and not d.warnings
    late = morning.build(store, PROFILE, NOW + timedelta(hours=40))
    assert any("40 hours old" in w for w in late.warnings)


def test_failures_in_the_last_run_are_reported(tmp_path):
    s = Store(tmp_path / "f.sqlite")
    run = s.start_run("news", NOW.isoformat(timespec="seconds"))
    s.log_item(run, "news", "alphavantage", "MU", "failed", "HTTP 429")
    s.finish_run(run)
    d = morning.build(s, PROFILE, NOW)
    assert any("1 target(s) failed" in w for w in d.warnings)
    assert any("MU: no price history" in w for w in d.warnings)
    s.close()


def test_an_empty_store_and_an_empty_profile_say_so(tmp_path):
    s = Store(tmp_path / "e.sqlite")
    d = morning.build(s, parse(""), NOW)
    assert "no collection yet" in " ".join(d.warnings) and "No collection yet" in d.render()
    s.close()


def test_news_and_filings_belong_to_the_symbol_they_were_found_for(store):
    a = news("Chip stocks slide", "https://x.test/a", NOW - timedelta(hours=5), -0.21, "Bearish")
    old = news("Old story", "https://x.test/old", NOW - timedelta(days=9))
    store.save_items("news", [a, old], symbol="mu")
    store.save_items("news", [a], symbol="NVDA")  # the same article, found for a second symbol
    filing = news("8-K: Results", "https://sec.test/1", NOW - timedelta(days=1))
    store.save_items("filing", [filing], symbol="MU")
    assert [i["title"] for i in store.items_for("news", "NVDA", "2026-01-01T00:00:00+00:00")] == [
        "Chip stocks slide"
    ]
    d = morning.build(store, PROFILE, NOW)
    assert [n["title"] for n in d.news["MU"]] == ["Chip stocks slide"]  # the 9-day-old one is out
    assert [f["title"] for f in d.filings["MU"]] == ["8-K: Results"]
    assert any(a.startswith("MU filed") for a in d.alerts)
    text = d.render()
    assert "third-party text" in text and "provider sentiment Bearish -0.21" in text


def test_saving_news_again_does_not_duplicate_the_symbol_link(store):
    a = news("Same", "https://x.test/s", NOW - timedelta(hours=1))
    store.save_items("news", [a], symbol="MU")
    store.save_items("news", [a], symbol="MU")
    assert len(store.items_for("news", "MU", "2026-01-01T00:00:00+00:00")) == 1


def test_world_events_show_the_notable_ones_and_count_the_rest(store):
    t = NOW - timedelta(hours=3)
    quake = lambda i, mag: Event(i, "usgs", "earthquake", f"M {mag} place {i}", t, 0, 0, mag, "mb")  # noqa: E731
    storm = Event("s1", "eonet", "storm", "Typhoon X", t, 0, 0, 70.0, "kts")
    store.save_events([quake("a", 5.4), quake("b", 2.1), quake("c", 3.0), storm])
    store.save_events(
        [Event("old", "usgs", "earthquake", "M 6.5 long ago", NOW - timedelta(days=5))]
    )
    d = morning.build(store, PROFILE, NOW)
    assert sorted(e["title"] for e in d.events) == ["M 5.4 place a", "Typhoon X"]
    assert d.quiet_events == 2
    assert "not linked to your symbols" in d.render()


def test_macro_shows_the_latest_value_and_its_change(store):
    store.save_macro(
        "ecb",
        "EXR/D.USD.EUR.SP00.A",
        pd.DataFrame({"value": [1.10, 1.122]}, index=pd.to_datetime(["2026-10-30", "2026-11-02"])),
    )
    m = morning.build(store, PROFILE, NOW).macro[0]
    assert m["date"] == "2026-11-02" and m["value"] == 1.122
    assert m["change"] == pytest.approx(0.02, abs=1e-3) and m["prev_date"] == "2026-10-30"


def test_the_render_ends_with_the_disclaimer_and_the_dict_is_json_safe(store):
    import json

    d = morning.build(store, PROFILE, NOW)
    assert d.render().rstrip().endswith("do not establish causes.")
    json.dumps(d.to_dict())


def test_the_brief_command_without_a_store_says_what_to_do(tmp_path, capsys):
    assert cli.main(["brief", "--store", str(tmp_path / "none.sqlite")]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out


@pytest.mark.usefixtures("vault")
def test_the_dashboard_brief_page_escapes_headlines_and_links_only_web_urls(tmp_path, monkeypatch):
    now = datetime.now(UTC)
    path = tmp_path / "d.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    s = Store(path)
    s.save_bars("alphavantage", "MU", bars(now - timedelta(days=1), -0.1))
    run = s.start_run("prices", now.isoformat(timespec="seconds"))
    s.finish_run(run)
    bad = news("<script>alert(1)</script> Micron", "javascript:alert(1)", now - timedelta(hours=2))
    good = news("Fine story", "https://x.test/fine", now - timedelta(hours=3))
    s.save_items("news", [bad, good], symbol="MU")
    s.close()
    prov = OfflineProviders(tmp_path)
    prov.profile_text = '[watchlists]\nsemis = ["MU"]\n'
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    c.get(f"/?token={TOKEN}")
    page = c.get("/brief").text
    assert "MU fell 10.0%" in page and "&lt;script&gt;alert(1)&lt;/script&gt; Micron" in page
    assert "<script" not in page.lower() and "javascript:" not in page
    assert 'href="https://x.test/fine"' in page and 'rel="noopener noreferrer"' in page
    assert ">Headlines<" in page and "2 news" in page and "<h4>MU</h4>" in page
    assert "Context only" not in page  # no events stored, so no empty section
    home = c.get("/").text
    assert "Data from the collection" in home and "Fell 10%" in home
    assert home.count('<svg class="spark down"') == 2 and "<script" not in home.lower()
    # the ticker tape: in the header of every page, the same set twice (the copy hidden from
    # screen readers) so the loop is seamless, and the arrow shows the direction of the move
    assert 'class="tape"' in home and home.count('class="tape-set"') == 2
    assert home.count('class="tape-set" aria-hidden="true"') == 1 and "▼ 10.0%" in home
    assert 'class="tape"' in c.get("/setup").text


@pytest.mark.usefixtures("vault")
def test_the_dashboard_brief_page_without_a_store_points_to_collecting(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "absent.sqlite"))
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE)
    c.get(f"/?token={TOKEN}")
    assert "Nothing collected yet" in c.get("/brief").text
    assert 'class="tape"' not in c.get("/").text  # no data, no band, and no error


def test_the_text_brief_leads_with_where_to_look():
    d = morning.Digest(generated="2026-11-19T08:00:00+00:00")
    d.rows = [
        {
            "symbol": "AAA",
            "close": 10.0,
            "ret1": 0.01,
            "ret5": 0.02,
            "z": 0.4,
            "day": "d",
            "note": "",
        },
        {
            "symbol": "BBB",
            "close": 5.0,
            "ret1": -0.052,
            "ret5": -0.01,
            "z": -2.9,
            "day": "d",
            "note": "",
        },
    ]
    d.add("attention", "BBB fell 5.2%", "BBB", "BBB fell 5.2%")
    text = d.render()
    assert "At a glance\n  LOOK  BBB -5.2%: Fell 5.2%\n  fine  AAA\n" in text
    assert text.index("At a glance") < text.index("Needs your attention")
    assert morning.Digest(generated="x").glance_lines() == []
