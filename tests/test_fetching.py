"""Fetching you can follow: what costs a budget, what a batch of new tickers shows, a page that
reloads itself without replaying its animations, and a vault copy that the environment hides."""

from __future__ import annotations

import os

import pytest

from soberbull import cache, collector, onboard
from soberbull.collector import Target
from soberbull.dashboard.context import MORE, NAV, refresh_target
from soberbull.profile import parse
from soberbull.providers import Providers
from soberbull.store import Store

from .conftest import FixtureNews, FixturePrices
from .test_dashboard import BASE, ORIGIN, TOKEN, client, csrf_of, vault  # noqa: F401
from .test_portfolio_page import desk  # noqa: F401

# ── what costs a request of the daily budget ────────────────────────────────────────────────


class Prices(FixturePrices):
    """Prices that behave like a connector: from the disk cache, over the network, or neither
    (the plain fake the older tests use)."""

    def __init__(self, how: str, folder):
        super().__init__()
        self.how = how
        self.disk = cache.JsonCache(folder)
        self.disk.put("k", 1)

    def daily(self, symbol, days=400):
        if self.how == "cache":
            assert self.disk.get("k") == 1  # a hit
        elif self.how == "network":
            cache.note_network()
        return super().daily(symbol, days)


class Fetcher(Providers):
    def __init__(self, how: str, folder):
        super().__init__(str(folder / "c.toml"))
        self.how, self.folder = how, folder

    def prices(self, name):
        return Prices(self.how, self.folder)


@pytest.mark.parametrize(("how", "counted"), [("cache", 0), ("network", 2), ("plain", 2)])
def test_only_what_reached_the_provider_counts_against_the_daily_budget(tmp_path, how, counted):
    prof = parse("[collect.budgets]\nalphavantage = 5\n")
    store = Store(tmp_path / "s.sqlite")
    try:
        targets = [Target("prices", "alphavantage", s) for s in ("BTCUSDT", "ETHUSDT")]
        report = collector.run(Fetcher(how, tmp_path), prof, targets, store)
        assert [o.status for o in report.outcomes] == ["ok", "ok"]
        assert store.requests_today("alphavantage") == counted
    finally:
        store.close()


# ── a batch of new tickers ──────────────────────────────────────────────────────────────────


class Offline(Providers):
    def __init__(self, config):
        super().__init__(config)
        self.fixture = FixturePrices()

    def prices(self, name):
        return self.fixture

    def news(self, name):
        return FixtureNews([])


def test_a_batch_fetches_a_shared_benchmark_once_and_reports_how_far_it_is(tmp_path):
    cfg = tmp_path / "c.toml"
    for sym in ("BTCUSDT", "SOLUSDT"):
        onboard.ensure_ticker(sym, path=cfg)
    prov = Offline(str(cfg))
    seen: list[tuple[str, int, int]] = []

    def progress(symbol, report):
        seen.append((symbol, len(report.outcomes), report.expected))

    reports = onboard.collect_tickers(prov, ["btcusdt", "SOLUSDT"], tmp_path / "s.sqlite", progress)
    assert prov.fixture.calls.count("ETHUSDT") == 1  # the benchmark both of them share
    assert set(reports) == {"BTCUSDT", "SOLUSDT"}
    assert all(r.status == "done" and len(r.outcomes) == r.expected == 2 for r in reports.values())
    assert [n for s, n, _ in seen if s == "BTCUSDT"] == [1, 2]  # it grew one by one
    assert {total for _, _, total in seen} == {2}


def test_a_report_says_done_partly_or_failed():
    ok, skipped = onboard.FetchOutcome("a", "ok"), onboard.FetchOutcome("b", "skipped", "budget")
    assert onboard.FetchReport("X", [ok]).status == "done"
    assert onboard.FetchReport("X", [ok, skipped]).status == "partly"
    assert onboard.FetchReport("X", [skipped]).status == "failed"
    assert onboard.FetchReport("X").status == "failed"


# ── the cards ───────────────────────────────────────────────────────────────────────────────


def jobs_of(desk, *jobs):  # noqa: F811
    desk.app.state.ticker_jobs = [
        {"symbol": s, "state": st, "setup": "set up", "outcomes": o, "missing": [], **extra}
        for s, st, o, extra in jobs
    ]
    return desk.get("/portfolio").text.split('id="new-tickers"')[1]


def test_cards_show_progress_what_is_partly_done_and_why(desk):  # noqa: F811
    store = Store(os.environ["SOBERBULL_STORE"])
    store.count_request("alphavantage", 3)
    store.close()
    html = jobs_of(
        desk,
        ("KO", "fetching", ["prices/alphavantage:KO: ok"], {"done": 1, "total": 4}),
        ("SAP", "done", ["prices/alphavantage:SAP: ok"], {}),
        (
            "ABC",
            "partly",
            ["prices/alphavantage:ABC: ok", "news/alphavantage:ABC: skipped (daily budget of 20)"],
            {},
        ),
    )
    assert '<progress value="1" max="4"' in html and "1 of 4 things" in html
    assert "2 of 3 tickers finished" in html
    assert "partly fetched" in html and "fetched</span>" in html
    assert "daily request budget of a source is used up" in html
    assert "3 of 20 requests used" in html
    assert "updates itself every few seconds" in html


def test_cards_without_a_problem_say_so_and_a_lone_ticker_has_no_summary(desk):  # noqa: F811
    html = jobs_of(desk, ("KO", "done", ["prices/alphavantage:KO: ok"], {}))
    assert "tickers finished" not in html and "daily request budget" not in html
    assert "see it on the Overview" in html and "<progress" not in html


# ── a page that reloads itself ──────────────────────────────────────────────────────────────


def test_the_reload_address_marks_the_page_and_drops_the_flash(monkeypatch):
    got = refresh_target(("GET", "/portfolio", (("range", "1y"), ("msg", "ticker"))), "/portfolio")
    assert got == "/portfolio?range=1y&live=1"
    again = refresh_target(("GET", "/s/MU", (("edit", "1"), ("live", "1"))), "/")
    assert again == "/s/MU?edit=1&live=1"
    assert refresh_target(("POST", "/portfolio/add", ()), "/portfolio") == "/portfolio"
    assert refresh_target(None, "/") == "/"


def test_a_working_page_reloads_without_replaying_its_animations(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr("soberbull.dashboard.pages.portfolio.is_working", lambda app: True)
    first = desk.get("/portfolio?msg=ticker").text
    assert 'http-equiv="refresh" content="4;url=/portfolio?live=1"' in first
    assert 'class="d-' in first and " live" not in first.split("<body class=")[1].split(">")[0]
    later = desk.get("/portfolio?live=1").text
    assert " live" in later.split("<body class=")[1].split(">")[0]
    assert ".live *" in later and "animation:none!important" in later  # the rule that stills it
    monkeypatch.setattr("soberbull.dashboard.pages.portfolio.is_working", lambda app: False)
    assert "http-equiv" not in desk.get("/portfolio?live=1").text


# ── a vault copy that the environment hides ─────────────────────────────────────────────────

KEY = "ALPHAVANTAGE_API_KEY"


def test_a_vault_copy_the_environment_hides_is_named(client, vault, monkeypatch):  # noqa: F811
    vault.data[("soberbull", KEY)] = "from-the-vault"
    monkeypatch.setenv(KEY, "from-the-environment")
    page = client.get("/setup").text
    assert "vault copy not used: the environment comes first" in page
    assert "reg delete HKCU" in page and KEY in page
    assert "from-the-vault" not in page and "from-the-environment" not in page
    monkeypatch.delenv(KEY)
    page = client.get("/setup").text
    assert "vault copy not used" not in page and "in the vault" in page


def test_storing_a_key_the_environment_overrides_says_so(client, vault, monkeypatch):  # noqa: F811
    csrf = csrf_of(client)
    monkeypatch.setenv(KEY, "old-value")
    r = client.post("/setup/key", data={"name": KEY, "value": "new", "csrf": csrf}, headers=ORIGIN)
    assert "msg=stored-shadowed" in r.headers["location"]
    flash = client.get(r.headers["location"]).text
    assert "still comes first" in flash
    monkeypatch.delenv(KEY)
    r = client.post("/setup/key", data={"name": KEY, "value": "new", "csrf": csrf}, headers=ORIGIN)
    assert "msg=stored&" in r.headers["location"]


# ── the way around ──────────────────────────────────────────────────────────────────────────


def test_the_daily_places_come_first_and_the_rest_sits_behind_more():
    assert [label for _, label in NAV] == ["Today", "Portfolio", "Ask", "Setup", "More"]
    assert "/assistant" in {href for href, _, _ in MORE}


# ── live progress without reloading (live.js) ───────────────────────────────────────────────


def test_a_working_page_carries_the_live_script_and_keeps_the_plain_reload_as_fallback(
    desk,  # noqa: F811
    monkeypatch,
):
    monkeypatch.setattr("soberbull.dashboard.pages.portfolio.is_working", lambda app: True)
    r = desk.get("/portfolio?msg=ticker")
    page = r.text
    assert '<script src="/static/live.js" defer></script>' in page
    assert page.count("<script") == 1  # one external file, nothing inline
    body_tag = page.split("<body ")[1].split(">")[0]
    assert 'data-working data-live-url="/portfolio?live=1"' in body_tag
    # the old reload only runs where scripts do not
    assert (
        '<noscript><meta http-equiv="refresh" content="4;url=/portfolio?live=1"></noscript>' in page
    )
    policy = r.headers["content-security-policy"]
    assert "script-src 'self'" in policy and "connect-src 'self'" in policy
    assert "x-qd-scripts" not in r.headers


def test_a_page_that_is_not_waiting_has_no_script_and_no_script_policy(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr("soberbull.dashboard.pages.portfolio.is_working", lambda app: False)
    r = desk.get("/portfolio")
    assert "<script" not in r.text.lower() and "data-working" not in r.text
    assert "script-src" not in r.headers["content-security-policy"]


def test_the_live_script_is_served_to_the_desk_only_and_is_small_and_plain(
    desk,  # noqa: F811
):
    from starlette.testclient import TestClient

    js = desk.get("/static/live.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    for banned in ("eval(", "innerHTML", "document.cookie", "http://", "https://", "XMLHttp"):
        assert banned not in js.text, banned
    assert "data-live-url" in js.text and "location.reload" in js.text
    assert len(js.text.splitlines()) < 100
    bare = TestClient(desk.app, base_url=desk.base_url)  # no cookie
    assert bare.get("/static/live.js").status_code == 401


def test_the_progress_of_new_tickers_is_the_part_the_script_swaps():
    from soberbull.dashboard.ticker_jobs import jobs_html

    job = {"symbol": "MU", "state": "fetching", "setup": "s", "outcomes": [], "missing": []}
    html = jobs_html([job, {**job, "symbol": "KO"}], [], "")
    assert html.count('data-live="jobs"') == 1
    assert html.count("<div") == html.count("</div>")  # the region is closed again
    assert html.index("<h2") < html.index('data-live="jobs"')  # the heading stays put
