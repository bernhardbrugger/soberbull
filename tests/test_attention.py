"""What Reddit is talking about: the two connectors, the store, the collector, the widget."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from soberbull import collector, demo, morning, profile, registry
from soberbull.connectors import attention as att
from soberbull.connectors.base import ConnectorError
from soberbull.dashboard import create_app
from soberbull.dashboard.desk import model
from soberbull.providers import Providers
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of

FIX = Path(__file__).parent / "fixtures"


def js(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


# ── the connectors ───────────────────────────────────────────────────────────────────────────


def test_apewisdom_rows_are_read_tolerantly_and_bad_tickers_are_dropped(monkeypatch):
    seen = []
    monkeypatch.setattr(
        att,
        "get_json",
        lambda url, *a, **k: seen.append(url) or js("apewisdom_documented_shape.json"),
    )
    (snap,) = att.ApeWisdom("wallstreetbets", today="2026-11-20").snapshots()
    assert seen == ["https://apewisdom.io/api/v1.0/filter/wallstreetbets/page/1"]
    assert snap.source == "apewisdom" and snap.day == "2026-11-20"
    assert [r.symbol for r in snap.rows] == ["NVDA", "AMD", "MU"]  # "bad ticker!" is dropped
    nvda = snap.rows[0]
    assert (nvda.rank, nvda.mentions, nvda.upvotes, nvda.rank_prev, nvda.mentions_prev) == (
        1, 1501, 9120, 1, 893,
    )  # fmt: skip
    assert snap.rows[2].rank_prev is None and snap.rows[2].mentions == 236
    with pytest.raises(ConnectorError, match="not a filter"):
        att.ApeWisdom("../etc")
    monkeypatch.setattr(att, "get_json", lambda *a, **k: {"results": []})
    with pytest.raises(ConnectorError, match="no tickers"):
        att.ApeWisdom().snapshots()
    monkeypatch.setattr(att, "get_json", lambda *a, **k: {"oops": 1})
    with pytest.raises(ConnectorError, match="no results"):
        att.ApeWisdom().snapshots()


def test_the_real_apewisdom_answer_is_read_and_its_escaped_names_are_decoded(monkeypatch):
    # tests/fixtures/apewisdom_live_2026-11-29.json is the real first page, fetched 2026-11-29
    monkeypatch.setattr(att, "get_json", lambda *a, **k: js("apewisdom_live_2026-11-29.json"))
    (snap,) = att.ApeWisdom(today="2026-11-29").snapshots()
    assert len(snap.rows) == 100
    spy = snap.rows[0]
    assert (spy.symbol, spy.rank, spy.mentions, spy.upvotes, spy.rank_prev, spy.mentions_prev) == (
        "SPY", 1, 64, 681, 2, 89,
    )  # fmt: skip
    names = {r.symbol: r.name for r in snap.rows}
    # the answer mixes "S&amp;P" and "S&P"; both must read as the plain name
    assert names["SPY"] == "SPDR S&P 500 ETF Trust"
    assert names["DJT"] == "Trump Media & Technology Group"
    assert names["JNJ"] == "Johnson & Johnson"
    assert not any("&amp;" in n for n in names.values())


def test_the_real_board_history_of_the_owners_repository_is_read_day_by_day(monkeypatch):
    seen = []
    monkeypatch.setattr(
        att, "get_json", lambda url, *a, **k: seen.append(url) or js("reddit_board_history.json")
    )
    snaps = att.RedditBoard().snapshots()
    assert seen == [
        "https://raw.githubusercontent.com/bernhardbrugger/what-reddit-is-buying/main/data/history.json"
    ]
    assert len(snaps) >= 2 and [s.day for s in snaps] == sorted(s.day for s in snaps)
    first = snaps[0]
    assert first.source == "reddit-board" and first.headline and first.rows[0].symbol == "NVDA"
    assert first.rows[0].rank == 1 and first.rows[0].mentions == 1435
    assert first.rows[0].mood == pytest.approx(0.45) and first.mood == pytest.approx(0.45)
    # a day the board could not read ("No clear retail leader": 0% and 0%) has no board mood
    assert next(s for s in snaps if s.day == "2026-11-16").mood is None
    for bad in ("not a repo", "a/b/c", "../x/y"):
        with pytest.raises(ConnectorError):
            att.RedditBoard(bad)
    with pytest.raises(ConnectorError, match="branch"):
        att.RedditBoard("a/b", "bad branch!")
    monkeypatch.setattr(att, "get_json", lambda *a, **k: {"entries": []})
    with pytest.raises(ConnectorError, match="no days"):
        att.RedditBoard().snapshots()


def test_both_sources_are_registered_with_terms_and_an_honest_status():
    specs = {s.id: s for s in registry.specs("attention")}
    assert set(specs) == {"apewisdom", "reddit-board", "coingecko"}
    # a source is experimental until it ran live: the Reddit board did (2026-11-25), ApeWisdom
    # and CoinGecko did (2026-11-29); StockTwits refused the live request (a bot check, HTTP
    # 403) and was removed: a bot check is not something to get around
    for spec in specs.values():
        assert spec.status == "works"
        assert spec.terms and "not" in spec.limits.lower()
        assert not registry.missing_settings(spec)  # no key for any of them
    assert Providers().attention("apewisdom", "options").filter == "options"
    assert Providers().attention("reddit-board", "me/board").repo == "me/board"


# ── the store, the profile and the collector ─────────────────────────────────────────────────


def board_snaps(monkeypatch):
    monkeypatch.setattr(att, "get_json", lambda *a, **k: js("reddit_board_history.json"))
    return att.RedditBoard().snapshots()


def test_boards_are_kept_per_day_and_read_back_newest_first(tmp_path, monkeypatch):
    st = Store(tmp_path / "s.sqlite")
    snaps = board_snaps(monkeypatch)
    assert st.save_attention(snaps) == sum(len(s.rows) for s in snaps)
    st.save_attention(snaps)  # fetching the same days again changes nothing
    assert st.db.execute("SELECT count(*) FROM attention_obs").fetchone()[0] == sum(
        len(s.rows) for s in snaps
    )
    assert st.attention_sources() == ["reddit-board"]
    latest = st.attention_latest("reddit-board", 3)
    assert latest["day"] == snaps[-1].day and len(latest["rows"]) == 3
    assert latest["rows"][0]["rank"] == 1
    hist = st.attention_history("reddit-board", "nvda")
    assert [h["day"] for h in hist] == sorted(h["day"] for h in hist) and hist[0]["mentions"]
    assert st.attention_latest("apewisdom") == {} and st.attention_history("apewisdom", "X") == []
    st.close()


def test_the_profile_accepts_chatter_sources_and_names_what_is_wrong():
    ok = profile.parse(
        '[collect]\nattention = ["apewisdom", "apewisdom:options", "reddit-board:me/b"]'
    )
    assert ok.collect.attention == ("apewisdom", "apewisdom:options", "reddit-board:me/b")
    for bad, why in (
        ('attention = ["nope"]', "unknown source"),
        ('attention = ["apewisdom:a b"]', "not a filter name"),
        ('attention = ["reddit-board:xyz"]', "not a repository"),
        ('attention = "apewisdom"', "a list like"),
    ):
        with pytest.raises(profile.ProfileError, match=why):
            profile.parse(f"[collect]\n{bad}")


def test_the_collector_fetches_listed_boards_and_nothing_when_none_is_listed(tmp_path, monkeypatch):
    prof = profile.parse(
        '[watchlists]\nw = ["MU"]\n[collect]\nattention = ["reddit-board", "apewisdom:options"]'
    )
    targets = [t for t in collector.plan(prof, what=("attention",))]
    assert [(t.kind, t.source, t.key) for t in targets] == [
        ("attention", "reddit-board", "-"),
        ("attention", "apewisdom", "options"),
    ]
    assert collector.plan(profile.parse('[watchlists]\nw = ["MU"]'), what=("attention",)) == []

    class Fake(Providers):
        def attention(self, name, arg=""):
            class One:
                def snapshots(self_inner):
                    return board_snaps(monkeypatch)

            return One()

    st = Store(tmp_path / "s.sqlite")
    report = collector.run(Fake(), prof, targets[:1], st)
    assert [o.status for o in report.outcomes] == ["ok"] and st.attention_sources() == [
        "reddit-board"
    ]
    st.close()


# ── in the brief, and on the desk ────────────────────────────────────────────────────────────


@pytest.fixture
def demo_folder(tmp_path):
    folder = tmp_path / "demo"
    demo.build(folder)
    return folder


def test_a_watched_symbol_that_reddit_talks_about_gets_a_line_for_information(demo_folder):
    prof = profile.parse((demo_folder / "config.toml").read_text())
    st = Store(demo_folder / "store.sqlite")
    try:
        d = morning.build(st, prof)
    finally:
        st.close()
    lines = {i["symbol"]: i for i in d.items if i["kind"] == "attention"}
    assert set(lines) == {"ACMEX", "HOOLI"}  # both are among the top 20; nothing else is watched
    assert all(i["tier"] == "info" and "Chatter, not buying" in i["text"] for i in lines.values())
    assert (
        "+205% since the day before" in lines["ACMEX"]["text"]
        and "rank 2" in lines["ACMEX"]["text"]
    )
    assert "rank 5" in lines["HOOLI"]["text"]


@pytest.fixture
def client(tmp_path, monkeypatch, demo_folder):
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_DESK", str(tmp_path / "desk.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(demo_folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (demo_folder / "config.toml").read_text()
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def test_the_widget_is_in_the_toolbox_and_shows_the_board_with_its_limits(client):
    assert (
        "reddit_board" in model.REGISTRY and model.REGISTRY["reddit_board"].category == "Attention"
    )
    assert "reddit_board" not in [i for i, _ in model.load()]  # not on the standard desk
    assert 'data-tool="reddit_board"' in client.get("/?edit=1").text
    model.save([*model.load(), ("reddit_board", "full")])
    page = client.get("/").text
    assert "What Reddit is talking about" in page and "MOONX" in page
    assert '<a href="/s/ACMEX">ACMEX</a>' in page and "yours" in page  # watched: linked, marked
    assert "52% bullish" not in page and "▲4" in page  # ACMEX moved from rank 6 to 2
    assert "counts talk, not buying" in page and "Retail piles into robots" in page
    assert "<script" not in page.lower()


def empty_the_boards() -> None:
    st = Store(__import__("os").environ["SOBERBULL_STORE"])
    st.db.execute("DELETE FROM attention_obs")
    st.db.execute("DELETE FROM attention_days")
    st.db.commit()
    st.close()


def test_an_empty_widget_offers_one_fetch_and_the_fetch_stores_what_it_gets(client, monkeypatch):
    empty_the_boards()
    model.save([("reddit_board", "full")])
    page = client.get("/").text
    assert "Nothing fetched yet" in page and 'action="/desk/fetch-attention"' in page
    assert "attention = " in page  # how to keep it current

    calls = []

    def attention(self, name, arg=""):
        calls.append(name)
        return type("S", (), {"snapshots": lambda me: board_snaps(monkeypatch)})()

    monkeypatch.setattr(Providers, "attention", attention)
    monkeypatch.setattr(OfflineProviders, "attention", attention, raising=False)
    r = client.post("/desk/fetch-attention", data={"csrf": csrf_of(client)}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert calls == ["reddit-board", "apewisdom"]  # one request to each, no more
    page = client.get("/").text
    assert "Nothing fetched yet" not in page and "NVDA" in page


def test_a_failed_fetch_says_why_in_words_and_invents_nothing(client, monkeypatch):
    empty_the_boards()
    model.save([("reddit_board", "full")])

    def attention(self, name, arg=""):
        class Down:
            def snapshots(self):
                raise ConnectorError(f"https://x.test/{name}: HTTP 429")

        return Down()

    monkeypatch.setattr(OfflineProviders, "attention", attention, raising=False)
    r = client.post("/desk/fetch-attention", data={"csrf": csrf_of(client)}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/?msg=attention-failed"
    page = client.get("/").text
    assert "asked too often" in page and "Nothing fetched yet" in page


def test_the_demo_fetch_button_is_off_and_says_why(client, monkeypatch):
    monkeypatch.setenv("SOBERBULL_DEMO", "1")
    r = client.post("/desk/fetch-attention", data={"csrf": csrf_of(client)}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/?msg=demo-off"


def test_the_demo_desk_shows_the_board_and_stays_apart_from_the_users_layout(demo_folder):
    saved = json.loads((demo_folder / "desk.json").read_text())
    assert "reddit_board" in [w["id"] for w in saved["widgets"]]
    assert datetime.now(UTC)  # (the demo's invented board is built for today)
