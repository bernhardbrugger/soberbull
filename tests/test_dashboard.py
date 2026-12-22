from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from soberbull import keystore
from soberbull.connectors.base import ConnectorError, Event
from soberbull.dashboard import create_app
from soberbull.profile import parse
from soberbull.providers import Providers

from .conftest import FixtureNews, FixturePrices
from .test_keystore import MemoryVault

TOKEN = "test-token-123"
BASE = "http://127.0.0.1:8765"
ORIGIN = {"Origin": BASE}


class OfflineProviders(Providers):
    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.profile_text = (
            'store = false\n[watchlists]\nsemis = ["MU"]\n[symbols.BTCUSDT]\n'
            'provider = "binance"\nbenchmark = "ETHUSDT"\npeers = ["SOLUSDT"]\nnews = "none"\n'
        )

    def prices(self, name):
        return FixturePrices()

    def news(self, name):
        return FixtureNews([])

    def events(self, name):
        class E:
            def events(self, since, until, limit=50, min_magnitude=None):
                return [
                    Event(
                        "1",
                        "usgs",
                        "earthquake",
                        "<script>alert(1)</script> M 5.3",
                        datetime(2026, 4, 15, tzinfo=UTC),
                        1.0,
                        2.0,
                        5.3,
                        "mb",
                        "https://x.test/e",
                    )
                ]

        return E()

    def macro(self, name):
        raise ConnectorError("ecb: offline in this test")

    def profile(self):
        return parse(self.profile_text)


@pytest.fixture
def vault(monkeypatch):
    v = MemoryVault()
    monkeypatch.setattr(keystore, "_backend", lambda: v)
    return v


@pytest.fixture
def client(tmp_path, vault, monkeypatch):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    app = create_app(TOKEN, 8765, OfflineProviders(tmp_path))
    c = TestClient(app, base_url=BASE, follow_redirects=False)
    r = c.get(f"/?token={TOKEN}")
    assert r.status_code == 303
    return c


def csrf_of(client) -> str:
    html = client.get("/setup").text
    return re.search(r'name="csrf" value="([0-9a-f]{64})"', html).group(1)


def test_without_the_token_nothing_is_served(tmp_path):
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE)
    for path in ("/", "/setup", "/profile", "/explore"):
        assert c.get(path).status_code == 401
    assert c.get("/?token=wrong").status_code == 403
    assert c.post("/setup/key", data={"name": "X"}, headers=ORIGIN).status_code == 401


def test_the_token_is_exchanged_for_a_strict_httponly_cookie(tmp_path):
    c = TestClient(
        create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE, follow_redirects=False
    )
    r = c.get(f"/?token={TOKEN}")
    assert r.status_code == 303 and r.headers["location"] == "/today"
    cookie = r.headers["set-cookie"]
    assert "qd_session=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert TOKEN not in cookie
    assert c.get("/").status_code == 200


def test_foreign_host_headers_are_refused_even_with_the_cookie(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/", headers={"Host": "127.0.0.1:9999"}).status_code == 400
    assert client.get("/", headers={"Host": "localhost:8765"}).status_code == 200


def test_every_response_carries_the_security_headers(client):
    h = client.get("/").headers
    assert h["cache-control"] == "no-store" and h["x-content-type-options"] == "nosniff"
    csp = h["content-security-policy"]
    assert "default-src 'none'" in csp and "script" not in csp and "frame-ancestors 'none'" in csp
    assert h["referrer-policy"] == "same-origin"


def test_pages_render_and_the_page_has_no_scripts(client):
    for path, word in (
        ("/", "Your market desk"),
        ("/setup", "Keys and contact"),
        ("/profile", "Watchlists"),
        ("/explore", "Why did it move?"),
    ):
        r = client.get(path)
        assert r.status_code == 200 and word in r.text and "<script" not in r.text.lower()
    assert "127.0.0.1 only" in client.get("/").text


def test_pages_have_keyboard_navigation_and_the_empty_state_uses_the_happy_path(client):
    page = client.get("/").text
    assert 'class="skip" href="#main"' in page and '<main id="main">' in page
    assert '<nav aria-label="Primary">' in page and 'aria-current="page"' in page
    assert ":focus-visible" in page and "@media (max-width:720px)" in page
    assert "@media (prefers-reduced-motion:reduce)" in page and "transition:none!important" in page
    assert "Your tickers are set up" in page and 'href="/runs">Collect now' in page


def test_posts_need_the_form_token_and_a_local_origin(client):
    good = csrf_of(client)
    body = {"name": "ALPHAVANTAGE_API_KEY", "value": "v", "csrf": good}
    assert (
        client.post("/setup/key", data={**body, "csrf": "nope"}, headers=ORIGIN).status_code == 403
    )
    assert client.post("/setup/key", data=body).status_code == 403
    assert (
        client.post("/setup/key", data=body, headers={"Origin": "http://evil.example"}).status_code
        == 403
    )
    assert client.post("/setup/key", data=body, headers=ORIGIN).status_code == 303


def test_what_real_browsers_send_is_accepted_and_lookalikes_are_not(client):
    # A real browser posting a form from a page with Referrer-Policy "no-referrer" sends
    # "Origin: null", which broke every button once; the policy is same-origin now.
    assert client.get("/").headers["referrer-policy"] == "same-origin"
    body = {"name": "ALPHAVANTAGE_API_KEY", "value": "v", "csrf": csrf_of(client)}
    post = lambda headers: client.post("/setup/key", data=body, headers=headers).status_code  # noqa: E731
    assert post({"Sec-Fetch-Site": "same-origin"}) == 303
    assert post({"Sec-Fetch-Site": "cross-site"}) == 403
    assert post({"Origin": "null"}) == 403
    assert post({"Origin": BASE + ".evil.example"}) == 403
    assert post({"Referer": BASE + "/setup"}) == 303
    assert post({"Origin": "http://localhost:8765"}) == 303


def test_keys_are_stored_in_the_vault_and_never_shown(client, vault):
    csrf = csrf_of(client)
    secret = "SUPER-SECRET-VALUE-42"
    r = client.post(
        "/setup/key",
        data={"name": "ALPHAVANTAGE_API_KEY", "value": secret, "csrf": csrf},
        headers=ORIGIN,
    )
    assert r.status_code == 303 and "msg=stored" in r.headers["location"]
    assert secret not in r.headers["location"] and secret not in r.text
    assert vault.data[("soberbull", "ALPHAVANTAGE_API_KEY")] == secret
    for path in (
        "/",
        "/setup",
        "/setup?msg=stored&name=ALPHAVANTAGE_API_KEY",
        "/profile",
        "/explore",
    ):
        text = client.get(path).text
        assert secret not in text, path
    assert "in the vault" in client.get("/setup").text
    r = client.post(
        "/setup/key/remove", data={"name": "ALPHAVANTAGE_API_KEY", "csrf": csrf}, headers=ORIGIN
    )
    assert r.status_code == 303 and ("soberbull", "ALPHAVANTAGE_API_KEY") not in vault.data


def test_only_known_settings_can_be_written_or_removed(client, vault):
    csrf = csrf_of(client)
    r = client.post("/setup/key", data={"name": "PATH", "value": "x", "csrf": csrf}, headers=ORIGIN)
    assert r.status_code == 400 and "Unknown setting" in r.text and not vault.data
    r = client.post("/setup/key/remove", data={"name": "../x", "csrf": csrf}, headers=ORIGIN)
    assert r.status_code == 400
    r = client.post(
        "/setup/key",
        data={"name": "ALPHAVANTAGE_API_KEY", "value": "  ", "csrf": csrf},
        headers=ORIGIN,
    )
    assert r.status_code == 400 and "empty value" in r.text


def test_a_missing_vault_is_explained_not_crashed(client, monkeypatch):
    csrf = csrf_of(client)
    monkeypatch.setattr(keystore, "_backend", lambda: None)
    r = client.post(
        "/setup/key",
        data={"name": "SOBERBULL_CONTACT", "value": "x y@z.de", "csrf": csrf},
        headers=ORIGIN,
    )
    assert r.status_code == 400 and "no secure store" in r.text


def test_setup_lists_sources_with_readiness_terms_and_limits(client):
    text = client.get("/setup").text
    assert "needs Alpha Vantage key" in text and "USGS" in text and "ECB" in text
    assert "terms and limits" in text and "personal, non-commercial" in text


def test_the_connection_test_reports_success_and_failure_safely(client, monkeypatch):
    from soberbull.dashboard.pages import setup as setup_page  # patched where it is used

    csrf = csrf_of(client)
    monkeypatch.setattr(setup_page, "probe", lambda spec: f"ok: probed {spec.id}")
    r = client.post(
        "/setup/test", data={"kind": "events", "id": "usgs", "csrf": csrf}, headers=ORIGIN
    )
    assert r.status_code == 200 and "USGS: ok: probed usgs" in r.text

    def boom(spec):
        raise RuntimeError("secret-internal-detail")

    monkeypatch.setattr(setup_page, "probe", boom)
    r = client.post(
        "/setup/test", data={"kind": "events", "id": "usgs", "csrf": csrf}, headers=ORIGIN
    )
    assert "unexpected error (RuntimeError)" in r.text and "secret-internal-detail" not in r.text
    r = client.post(
        "/setup/test", data={"kind": "events", "id": "nope", "csrf": csrf}, headers=ORIGIN
    )
    assert "The test did not work" in r.text and "unknown events connector" in r.text


def test_profile_shows_the_file_and_adds_a_symbol(client, tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_CONFIG", str(tmp_path / "c.toml"))
    text = client.get("/profile").text
    assert "semis" in text and "BTCUSDT" in text and "Compared with" in text and "ETHUSDT" in text
    assert "SOLUSDT" in text and "What gets collected" in text and "local store" in text
    csrf = csrf_of(client)
    data = {
        "symbol": "nvda",
        "benchmark": "smh",
        "peers": "AMD, MU",
        "provider": "",
        "news": "none",
        "filings": "yes",
        "query": "Nvidia",
        "csrf": csrf,
    }
    r = client.post("/profile/add", data=data, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/profile?msg=added"
    written = (tmp_path / "c.toml").read_text(encoding="utf-8")
    assert "[symbols.NVDA]" in written and 'peers = ["AMD", "MU"]' in written
    assert "filings = true" in written and 'benchmark = "SMH"' in written
    bad = client.post("/profile/add", data={**data, "symbol": "a b"}, headers=ORIGIN)
    assert bad.status_code == 400 and "not a ticker symbol" in bad.text


def layout(client, csrf, **data):
    return client.post("/layout", data={"csrf": csrf, **data}, headers=ORIGIN)


def test_there_is_one_look_and_the_other_choices_are_kept_on_this_machine(client, tmp_path):
    csrf = csrf_of(client)
    page = client.get("/").text
    assert "#0071e3" in page and "-apple-system" in client.get("/setup").text
    assert "lay-look" not in page and ">Look</label>" not in page  # nothing to switch away from
    r = layout(client, csrf, density="compact", next="/setup")
    assert r.status_code == 303 and r.headers["location"] == "/setup"
    assert "set-cookie" not in r.headers  # not a browser cookie: any browser and address sees it
    stored = json.loads((tmp_path / "ui.json").read_text(encoding="utf-8"))
    assert stored["density"] == "compact" and "look" not in stored
    fresh = TestClient(client.app, base_url=BASE, follow_redirects=False)  # a new browser
    assert fresh.get(f"/?token={TOKEN}").status_code == 303
    assert 'class="d-compact"' in fresh.get("/").text  # the choice is not in a cookie
    (tmp_path / "ui.json").write_text('{"look": "terminal"}', encoding="utf-8")  # an old choice
    assert "#0071e3" in client.get("/").text  # is ignored: everyone gets the one look
    assert layout(client, csrf, look="terminal", next="/").status_code == 303
    assert "#0071e3" in client.get("/").text and "look" not in json.loads(
        (tmp_path / "ui.json").read_text(encoding="utf-8")
    )


def test_the_layout_form_refuses_bad_input_and_ignores_unknown_values(client, tmp_path):
    csrf = csrf_of(client)
    post = lambda **data: client.post("/layout", data=data, headers=ORIGIN)  # noqa: E731
    assert post(density="compact", next="/", csrf="bad").status_code == 403
    assert client.post("/layout", data={"density": "compact", "csrf": csrf}).status_code == 403
    r = post(density="compact", next="https://evil.test/", csrf=csrf)
    assert r.headers["location"] == "/"  # a destination that is not one of our pages
    r = post(
        look="<script>", density="huge", ticker="x", overview="y", next="//evil.test", csrf=csrf
    )
    assert r.headers["location"] == "/"
    stored = json.loads((tmp_path / "ui.json").read_text(encoding="utf-8"))
    assert stored["density"] == "compact"  # the earlier valid choice stays; nothing odd was stored
    assert stored["ticker"] == "moving" and "look" not in stored


def test_the_page_cannot_scroll_sideways_and_the_glow_stays_inside_the_header(client):
    css = client.get("/").text
    assert "html,body{overflow-x:clip}" in css
    assert "100%{left:72%;opacity:0}" in css and "left:100%;opacity:0" not in css


def test_explore_offers_the_watchlist_symbols_and_sends_answers_to_the_result(client):
    page = client.get("/explore").text
    assert 'list="watched"' in page and '<option value="MU">' in page
    assert '<option value="BTCUSDT">' in page
    for action in ("explain", "events", "macro"):
        assert f'action="/explore/{action}#result"' in page
    assert '<div id="result">' not in page  # nothing asked yet, nothing shown


def test_explore_runs_the_brief_with_profile_defaults_and_escapes_third_party_text(client):
    csrf = csrf_of(client)
    r = client.post(
        "/explore/explain",
        data={"symbol": "btcusdt", "date": "2026-04-15", "csrf": csrf},
        headers=ORIGIN,
    )
    assert r.status_code == 200 and "BTCUSDT on 2026-04-15" in r.text
    assert '<div id="result">' in r.text  # the answer is where the form sends you
    assert "Asked with prices from Binance" in r.text and "compared with ETHUSDT" in r.text
    r = client.post(
        "/explore/events", data={"source": "usgs", "days": "99999", "csrf": csrf}, headers=ORIGIN
    )
    assert r.status_code == 200 and "World events, last 60 days (USGS)" in r.text
    assert (
        "<script>alert(1)</script>" not in r.text
        and "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    )


def test_explore_reports_bad_input_and_source_errors_in_the_page(client):
    csrf = csrf_of(client)
    r = client.post("/explore/explain", data={"symbol": "A;B", "csrf": csrf}, headers=ORIGIN)
    assert r.status_code == 400 and "not a ticker symbol" in r.text
    r = client.post(
        "/explore/explain", data={"symbol": "MU", "date": "tomorrow", "csrf": csrf}, headers=ORIGIN
    )
    assert r.status_code == 400 and "date must look like" in r.text
    r = client.post(
        "/explore/macro", data={"series": "EXR/D.USD.EUR.SP00.A", "csrf": csrf}, headers=ORIGIN
    )
    assert r.status_code == 400 and "offline in this test" in r.text
    r = client.post(
        "/explore/events", data={"source": "usgs", "days": "abc", "csrf": csrf}, headers=ORIGIN
    )
    assert r.status_code == 400


def test_the_dashboard_command_needs_the_extra_or_starts_a_local_server(monkeypatch, capsys):
    from soberbull import dashboard
    from soberbull.cli import main

    started = {}
    monkeypatch.setattr(
        dashboard, "run", lambda port, open_browser: started.update(port=port, open=open_browser)
    )
    assert main(["dashboard", "--port", "9000", "--no-open"]) == 0
    assert started == {"port": 9000, "open": False}


def test_runs_page_starts_a_collection_in_the_background_and_shows_the_log(client, monkeypatch):
    from soberbull import collector

    csrf = csrf_of(client)
    assert "Nothing has been collected yet" in client.get("/runs").text
    r = client.post("/runs/start", data={"csrf": csrf})
    assert r.status_code == 403
    r = client.post("/runs/start", data={"csrf": csrf}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/runs?msg=started"
    client.app.state.collect_thread.join(timeout=30)
    page = client.get("/runs").text
    assert "Daily prices" in page and "worked" in page
    assert "Collection started" in client.get("/runs?msg=started").text
    monkeypatch.setattr(collector, "is_running", lambda path=None: True)
    r = client.post("/runs/start", data={"csrf": csrf}, headers=ORIGIN)
    assert r.headers["location"] == "/runs?msg=busy"
    assert "A collection is running right now." in client.get("/runs").text


def test_runs_start_with_an_empty_profile_says_there_is_nothing_to_collect(
    client, tmp_path, monkeypatch
):
    csrf = csrf_of(client)
    # monkeypatch puts the class's own method back; a plain `del` used to remove it for good
    # and made every later test that used OfflineProviders fall back to the real profile.
    monkeypatch.setattr(OfflineProviders, "profile", lambda self: parse(""))
    r = client.post("/runs/start", data={"csrf": csrf}, headers=ORIGIN)
    assert r.headers["location"] == "/runs?msg=empty"
