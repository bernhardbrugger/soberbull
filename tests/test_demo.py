from __future__ import annotations

import os
import re
from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from soberbull import cli, commands, demo, demo_sources, journal, morning
from soberbull import profile as profile_mod
from soberbull import scan as scan_mod
from soberbull.connectors.base import ConnectorError
from soberbull.dashboard import create_app
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, csrf_of, vault  # noqa: F401

DEMO_ENV = (
    "SOBERBULL_STORE", "SOBERBULL_CONFIG", "SOBERBULL_UI", "SOBERBULL_CACHE", "SOBERBULL_DEMO",
)  # fmt: skip


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "demo"
    demo.build(path)
    return path


@pytest.fixture
def demo_env(monkeypatch, folder):
    """The demo environment of one process, put back after the test."""
    for name in DEMO_ENV:
        monkeypatch.setenv(name, "x")
    demo.use(folder)
    return folder


_OPENED: list[Store] = []


def stored(folder) -> Store:
    """A store on the demo folder; closed when the test ends (Windows cannot delete or rebuild a
    sqlite file that is still open)."""
    store = Store(folder / "store.sqlite")
    _OPENED.append(store)
    return store


def info_of(folder) -> dict:
    """What the demo store holds, with the connection closed again straight away."""
    store = Store(folder / "store.sqlite")
    try:
        return store.info()
    finally:
        store.close()


@pytest.fixture(autouse=True)
def _close_stores():
    yield
    while _OPENED:
        _OPENED.pop().close()


# ── the folder ────────────────────────────────────────────────────────────────────────────────


def test_the_demo_builds_a_profile_and_a_store_that_are_valid_and_filled(folder):
    assert (folder / demo.MARKER).exists()
    prof = profile_mod.load(str(folder / "config.toml"))
    assert set(prof.portfolio.positions) == {"ACMEX", "HOOLI"} and prof.collect.macro
    info = info_of(folder)
    # 4 of the desk, 5 ideas and 24 past ideas (160 days each)
    assert info["symbols"] == 33 and info["price_observations"] == 1200 + 29 * 160
    assert info["filings"] >= 10 and info["insider_trades"] >= 3 and info["scan_trades"] >= 20
    assert info["theses"] == 1 and info["hypotheses_logged"] > 0 and info["macro_observations"] > 0


def test_everything_is_invented_and_says_so(folder):
    prof = profile_mod.load(str(folder / "config.toml"))
    symbols = set(prof.symbols) | {s for w in prof.watchlists.values() for s in w}
    assert symbols == {"ACMEX", "HOOLI", "PIEDP", "DEMOX"}  # none of them is a listed ticker
    s = stored(folder)
    issuers = {r["issuer"] for r in s.scan_trades_since("1970-01-01")}
    assert issuers and all(i.endswith("(demo)") for i in issuers)
    assert all(
        "demo.invalid" in (r["url"] or "demo.invalid") for r in s.scan_trades_since("1970-01-01")
    )
    assert "invented" in demo.BANNER and "switched off" in demo.BANNER


def test_a_folder_that_is_not_a_demo_is_never_wiped(tmp_path):
    foreign = tmp_path / "mine"
    foreign.mkdir()
    (foreign / "notes.txt").write_text("keep me", encoding="utf-8")
    with pytest.raises(ValueError, match="not empty and not a demo folder"):
        demo.build(foreign)
    assert (foreign / "notes.txt").read_text(encoding="utf-8") == "keep me"
    assert not (foreign / "store.sqlite").exists()


def test_an_old_demo_is_replaced_and_only_its_own_files_are_removed(tmp_path):
    path = tmp_path / "demo"
    demo.build(path)
    (path / "mine.txt").write_text("not the demo's", encoding="utf-8")
    first = info_of(path)
    demo.build(path)  # again: the same folder, rebuilt
    assert info_of(path) == first and (path / "mine.txt").exists()


def test_the_same_day_gives_the_same_prices(tmp_path):
    now = datetime(2026, 11, 18, 10, tzinfo=UTC)
    a, b = tmp_path / "a", tmp_path / "b"
    demo.build(a, now)
    demo.build(b, now)
    one = stored(a).bars_as_of("alphavantage", "ACMEX")["close"]
    two = stored(b).bars_as_of("alphavantage", "ACMEX")["close"]
    assert one.equals(two) and one.iloc[-1] == pytest.approx(71.40)


# ── what there is to see ─────────────────────────────────────────────────────────────────────


def test_the_morning_picture_has_something_worth_reading(folder):
    s = stored(folder)
    prof = profile_mod.load(str(folder / "config.toml"))
    now = datetime.now(UTC)
    d = morning.build(s, prof, now)
    texts = " ".join(i["text"] for i in d.tier("attention"))
    assert "reported quarterly results (earnings)" in texts  # the earnings 8-K
    assert "tripwire of your thesis" in texts and "ACMEX fell" in texts
    assert any("insider reports" in i["text"] for i in d.tier("routine"))  # Form 4 set aside
    assert d.summary.startswith("4 things need your attention") or "need" in d.summary
    assert any("target(s) failed" in w for w in d.warnings)  # one failure to show how it reads
    assert not any("old" in w for w in d.warnings)  # fresh data
    assert "Portfolio on" in commands.portfolio_text(s, prof, now)


def test_each_scan_filter_has_a_case_and_the_coverage_is_partial(folder):
    s = stored(folder)
    prof = profile_mod.load(str(folder / "config.toml"))
    now = datetime.now(UTC)

    def hits(name):
        return [
            c.symbol for c in scan_mod.run_filter(s, scan_mod.PRESETS[name], now, prof).candidates
        ]

    assert hits("cluster-buy") == ["WAYNX"] and hits("officer-buy") == ["WAYNX"]
    assert hits("large-buy") == ["UMBRX"] and hits("cluster-sell") == ["SOYLX"]
    res = scan_mod.run_filter(s, scan_mod.PRESETS["cluster-buy"], now, prof)
    assert not res.complete and 0 < res.read < res.listed  # the warning has something to say


def test_the_ledger_and_the_journal_are_not_empty(folder):
    s = stored(folder)
    prof = profile_mod.load(str(folder / "config.toml"))
    now = datetime.now(UTC)
    assert len(journal.ledger(s, now)) >= 4  # the studies of a user who looked, two horizons each
    (v,) = journal.views(s, prof, now, "open")
    assert v.symbol == "ACMEX" and v.tripped  # a tripwire to look at


# ── the dashboard in the demo ────────────────────────────────────────────────────────────────


@pytest.fixture
def client(demo_env, tmp_path, vault):  # noqa: F811
    c = TestClient(create_app(TOKEN, 8765, demo_sources.DemoProviders()), base_url=BASE,
                   follow_redirects=False)  # fmt: skip
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def test_every_page_renders_and_says_it_is_a_demo(client):
    for path in ("/", "/portfolio", "/s/ACMEX", "/journal", "/scan", "/brief", "/explore",
                 "/runs", "/setup", "/profile"):  # fmt: skip
        r = client.get(path)
        assert r.status_code == 200, path
        assert "every company, price and filing here is invented" in r.text, path
    assert "ACMEX" in client.get("/").text and "WAYNX" in client.get("/scan").text


def test_live_actions_are_switched_off_in_the_demo(client, demo_env):
    csrf = csrf_of(client)
    before = info_of(demo_env)["runs"]
    r = client.post("/runs/start", data={"csrf": csrf}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/runs?msg=demo-off"
    assert "live collection is switched off" in client.get("/runs?msg=demo-off").text
    assert info_of(demo_env)["runs"] == before  # nothing was collected
    r = client.post("/setup/test", data={"csrf": csrf, "kind": "prices", "id": "alphavantage"},
                    headers=ORIGIN)  # fmt: skip
    assert r.status_code == 400 and "live tests are switched off" in r.text
    r = client.post("/explore/explain", data={"csrf": csrf, "symbol": "MU"}, headers=ORIGIN)
    assert r.status_code == 400 and "no invented data for MU" in r.text  # only the invented four
    assert "ACMEX, HOOLI, PIEDP or DEMOX" in r.text


def test_the_market_search_answers_with_invented_markets(client):
    csrf = csrf_of(client)
    r = client.post("/explore/markets", data={"csrf": csrf, "query": "acme"}, headers=ORIGIN)
    assert r.status_code == 200 and "(invented)" in r.text and "thin market" in r.text


def test_the_demo_providers_refuse_every_live_source_but_serve_the_invented_data(demo_env):
    p = demo_sources.DemoProviders()
    for name in ("insiders", "events", "macro", "scan"):
        with pytest.raises(ConnectorError, match="demo: live requests are switched off"):
            getattr(p, name)("x")
    assert p.markets("polymarket").search("x")  # the invented markets answer
    assert not p.prices("alphavantage").daily("ACMEX").empty
    with pytest.raises(ConnectorError, match="no invented data for MU"):
        p.prices("alphavantage").daily("MU")
    assert p.store() is None  # explaining a move must not write into the demo


# ── why did it move? ─────────────────────────────────────────────────────────────────────────


def test_the_real_explain_runs_on_the_invented_data_and_writes_nothing(demo_env):
    from soberbull.service import explain_for

    before = info_of(demo_env)
    _, brief = explain_for(demo_sources.DemoProviders(), "ACMEX")
    kinds = [f.kind for f in brief.findings]
    assert {"size", "market", "peers", "regime", "analogs"} <= set(kinds)
    assert "ACMEX fell 5.2%" in brief.findings[0].text
    assert [n.title for n in brief.news] == [
        "Acme Robotics cuts guidance as warehouse orders slow",
        "Large customer of Acme Robotics delays a warehouse project",
    ]
    assert any("results of operations" in f.title for f in brief.filings)
    assert not any("2026-08" in f.published.isoformat() for f in brief.filings)  # only the new days
    text = brief.render()
    assert "invented demo filings, not SEC data" in text and "SEC EDGAR" not in text
    assert all("demo (invented" in s for s in brief.sources)
    assert info_of(demo_env) == before


def test_the_explore_page_answers_why_did_it_move_in_the_demo(client):
    csrf = csrf_of(client)
    r = client.post("/explore/explain", data={"csrf": csrf, "symbol": "acmex"}, headers=ORIGIN)
    assert r.status_code == 200
    assert "computed by the real code on invented data" in r.text
    assert "ACMEX fell 5.2%" in r.text and "invented demo filings" in r.text


def test_a_big_move_on_the_overview_links_to_the_answer_itself(client):
    page = client.get("/").text
    assert 'href="/explore?symbol=ACMEX&amp;run=1#result"' in page and "Why did it move?" in page
    assert (
        'href="/explore?symbol=HOOLI&amp;run=1#result"' not in page
    )  # only the moves that raise the question
    explore = client.get("/explore?symbol=ACMEX").text
    assert re.search(
        r'name="symbol" required maxlength="20" placeholder="\w+" value="ACMEX"', explore
    )
    assert 'name="date" type="date"' in explore  # a real date field, not a text box to type into
    assert "Ask the question" not in explore and 'id="result"' not in explore  # asking is a click
    ran = client.get("/explore?symbol=ACMEX&run=1")  # the link itself runs the question
    assert ran.status_code == 200 and 'id="result"' in ran.text
    assert (
        "ACMEX fell 5.2%" in ran.text and "computed by the real code on invented data" in ran.text
    )
    bad = client.get("/explore?symbol=%3Cscript%3E&run=1")
    assert bad.status_code == 400 and "<script>" not in bad.text
    hostile = client.get("/explore?symbol=%3Cscript%3E").text
    assert "<script>" not in hostile and 'value=""' in hostile  # not a ticker: not echoed


def test_a_normal_dashboard_has_no_demo_banner(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.delenv("SOBERBULL_DEMO", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    from .test_dashboard import OfflineProviders

    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE,
                   follow_redirects=False)  # fmt: skip
    c.get(f"/?token={TOKEN}")
    assert "invented" not in c.get("/").text


# ── the command ─────────────────────────────────────────────────────────────────────────────


def test_the_command_writes_the_demo_and_can_stop_there(tmp_path, monkeypatch, capsys):
    for name in DEMO_ENV:
        monkeypatch.setenv(name, "x")
    path = tmp_path / "d"
    assert cli.main(["demo", "--no-serve", "--dir", str(path)]) == 0
    out = capsys.readouterr().out
    assert "invented companies" in out and "33 symbols" in out and "SOBERBULL_STORE" in out
    assert (path / "store.sqlite").exists()


def test_the_command_serves_the_dashboard_on_the_demo_and_nothing_else(
    tmp_path, monkeypatch, capsys
):
    from soberbull import dashboard

    for name in DEMO_ENV:
        monkeypatch.setenv(name, "x")
    seen = {}
    monkeypatch.setattr(dashboard, "run", lambda *a, **k: seen.update(args=a, env=dict(os.environ)))
    path = tmp_path / "d"
    assert cli.main(["demo", "--dir", str(path), "--port", "8899", "--no-open"]) == 0
    port, opened, providers = seen["args"]
    assert (port, opened) == (8899, False) and isinstance(providers, demo_sources.DemoProviders)
    assert seen["env"]["SOBERBULL_STORE"] == str(path / "store.sqlite")
    assert seen["env"]["SOBERBULL_CONFIG"] == str(path / "config.toml")
    assert seen["env"]["SOBERBULL_DEMO"] == "1"


def test_the_command_refuses_a_folder_that_is_not_a_demo(tmp_path, monkeypatch, capsys):
    for name in DEMO_ENV:
        monkeypatch.setenv(name, "x")
    foreign = tmp_path / "mine"
    foreign.mkdir()
    (foreign / "a.txt").write_text("x", encoding="utf-8")
    assert cli.main(["demo", "--no-serve", "--dir", str(foreign)]) == 2
    assert "not empty and not a demo folder" in capsys.readouterr().err
    assert os.environ["SOBERBULL_STORE"] == "x"  # the environment was not pointed anywhere
