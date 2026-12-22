"""Finding a stock by name: the ranking, the two sources, and the page with its states."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from soberbull import cache, demo, demo_sources, registry, search
from soberbull.cache import JsonCache
from soberbull.connectors import lookup
from soberbull.connectors.base import ConnectorError
from soberbull.connectors.sec import SecFilings
from soberbull.dashboard import create_app
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of

MATCHES = {
    "bestMatches": [
        {
            "1. symbol": "SAP.DEX", "2. name": "SAP SE <b>ADR</b>", "3. type": "Equity",
            "4. region": "XETRA", "5. marketOpen": "08:00", "8. currency": "EUR",
            "9. matchScore": "0.9",
        },
        {
            "1. symbol": "SAP", "2. name": "SAP SE", "3. type": "Equity",
            "4. region": "United States", "8. currency": "USD",
        },
        {"1. symbol": "", "2. name": "broken row"},
        "not a row",
    ]
}  # fmt: skip


# ── ranking ──────────────────────────────────────────────────────────────────────────────────


def test_a_whole_ticker_beats_a_ticker_start_beats_a_name_start_beats_a_part():
    ranks = [
        search.score("sap", "SAP", "SAP SE"),
        search.score("sap", "SAPX", "Something"),
        search.score("sap", "ZZ", "Sapient Corp"),
        search.score("sap", "ZZ", "Corp of Sapphire"),
        search.score("ire", "ZZ", "Corp of Sapphire"),
        search.score("ire", "ZZ", "Other"),
    ]
    assert ranks == sorted(ranks, reverse=True) and ranks[-1] == 0 and ranks[0] == 100
    assert len(set(ranks[:-1])) == 5
    assert search.score("brk b", "BRK.B", "Berkshire") == 100
    assert search.score("", "SAP", "SAP SE") == 0 and search.score("!!", "SAP") == 0
    assert search.score("micron tech", "MU", "Micron Technology Inc") == 70
    assert search.score("technology micron", "MU", "Micron Technology Inc") == 40


def test_ranked_sorts_best_first_shorter_names_first_and_cuts():
    rows = [("MUX", "Mux Holdings Corporation"), ("MU", "Micron"), ("AMU", "Amu"), ("ZZ", "Other")]
    assert [s for s, _ in search.ranked("mu", rows)] == ["MU", "MUX", "AMU"]
    many = [(f"AB{i}", "") for i in range(30)]
    assert len(search.ranked("ab", many)) == search.LIMIT
    assert search.tidy("MICRON TECHNOLOGY INC") == "Micron Technology Inc"
    assert search.tidy("AT&T INC") == "At&T Inc" and search.tidy("Already Fine") == "Already Fine"
    assert search.tidy("SIEMENS AG") == "Siemens AG" and search.tidy("SAP SE") == "Sap SE"


def test_your_symbols_are_found_with_a_note_and_not_listed_twice():
    prof = demo_profile()
    own = search.mine(prof)
    assert own["ACMEX"].endswith("shares") or own["ACMEX"].startswith("watchlist")
    hits = search.desk_hits("acme", own, {"ACMEX": "Acme Robotics"})
    assert [h.symbol for h in hits] == ["ACMEX"] and hits[0].mine
    us = search.company_hits("acme", [("ACMEX", "ACME ROBOTICS"), ("ACME", "ACME CORP")], {"ACMEX"})
    assert [h.symbol for h in us] == ["ACME"] and us[0].name == "Acme Corp"
    world = search.world_hits(lookup.parse_matches(MATCHES), {"SAP"})
    assert [h.symbol for h in world] == ["SAP.DEX"]


def demo_profile():
    import tempfile
    from pathlib import Path

    from soberbull import profile

    folder = Path(tempfile.mkdtemp()) / "demo"
    demo.build(folder)
    return profile.parse((folder / "config.toml").read_text())


# ── the sources ──────────────────────────────────────────────────────────────────────────────


def test_a_symbol_search_answer_becomes_rows_and_a_limit_becomes_words():
    rows = lookup.parse_matches(MATCHES)
    assert [r["symbol"] for r in rows] == ["SAP.DEX", "SAP"]
    assert rows[0] == {
        "symbol": "SAP.DEX", "name": "SAP SE <b>ADR</b>", "kind": "Equity",
        "region": "XETRA", "currency": "EUR",
    }  # fmt: skip
    assert lookup.parse_matches({"bestMatches": []}) == []
    with pytest.raises(ConnectorError, match="25 requests"):
        lookup.parse_matches({"Information": "Thank you. 25 requests per day."})
    with pytest.raises(ConnectorError, match="no list"):
        lookup.parse_matches({})
    with pytest.raises(ConnectorError, match="not a JSON object"):
        lookup.parse_matches([1])


def test_the_search_text_is_checked_before_it_is_sent():
    assert lookup.clean_query("  Sie   mens ") == "Sie mens"
    for bad in ("", "a", "<script>", "x" * 61, "a;b"):
        with pytest.raises(ValueError, match="2 to 60"):
            lookup.clean_query(bad)


def test_a_search_is_cached_never_leaks_the_key_and_a_limit_is_not_cached(tmp_path, monkeypatch):
    calls = []

    def fake(url, params=None, **kw):
        calls.append(params)
        return MATCHES

    monkeypatch.setattr(lookup, "get_json", fake)
    conn = lookup.AlphaVantageSearch("k-secret", JsonCache(tmp_path))
    assert conn.cached("sap") is None and calls == []  # looking in the cache asks nobody
    assert len(conn.find("SAP")) == 2 and len(conn.find("sap")) == 2
    assert len(calls) == 1 and calls[0]["function"] == "SYMBOL_SEARCH"
    assert conn.cached("Sap") is not None

    def boom(url, params=None, **kw):
        raise ConnectorError(f"alphavantage: HTTP 500 for {url}?apikey={params['apikey']}")

    monkeypatch.setattr(lookup, "get_json", boom)
    other = lookup.AlphaVantageSearch("k-secret", JsonCache(tmp_path / "other"))
    with pytest.raises(ConnectorError) as err:
        other.find("siemens")
    assert "k-secret" not in str(err.value)
    monkeypatch.setattr(lookup, "get_json", lambda *a, **k: {"Information": "limit reached"})
    with pytest.raises(ConnectorError, match="limit reached"):
        other.find("siemens")
    assert other.cached("siemens") is None
    with pytest.raises(ConnectorError, match="ALPHAVANTAGE_API_KEY"):
        lookup.AlphaVantageSearch()


def test_the_sec_list_gives_ticker_and_name_from_one_cached_download(tmp_path):
    cache = JsonCache(tmp_path)
    cache.put(
        "sec:company_tickers",
        {
            "0": {"cik_str": 1, "ticker": "mu", "title": "MICRON TECHNOLOGY INC"},
            "1": {"cik_str": 2, "ticker": "", "title": "NO TICKER"},
        },
    )
    sec = SecFilings("Me me@example.com", cache)
    assert sec.companies() == [("MU", "MICRON TECHNOLOGY INC")] and sec.cik("MU") == 1
    assert registry.get("lookup", "alphavantage-search").status == "experimental"


# ── the page ─────────────────────────────────────────────────────────────────────────────────


class FakeSec:
    def companies(self):
        return [
            ("ACME", "ACME CORP"),
            ("ACMEX", "ACMEX HOLDINGS"),
            ("EVIL", "<script>alert(1)</script> LTD"),
            ("MU", "MICRON TECHNOLOGY INC"),
        ]


@pytest.fixture
def desk(tmp_path, monkeypatch):
    folder = tmp_path / "demo"
    demo.build(folder)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (folder / "config.toml").read_text()
    prov.filings = lambda: FakeSec()
    app = create_app(TOKEN, 8765, prov)
    c = TestClient(app, base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    c.prov_, c.tmp_ = prov, tmp_path
    return c


def with_key(desk, monkeypatch, handler=None):
    """An Alpha Vantage key and a lookup that answers from MATCHES and counts its requests."""
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "k-secret")
    sent: list[dict] = []

    def fake(url, params=None, **kw):
        cache.note_network()  # what a real request does: the budget counts it
        sent.append(params)
        return handler() if handler else MATCHES

    monkeypatch.setattr(lookup, "get_json", fake)
    conn = lookup.AlphaVantageSearch("k-secret", JsonCache(desk.tmp_ / "lookup-cache"))
    desk.prov_.lookup = lambda: conn
    return sent


def requests_today(desk) -> int:
    import os

    st = Store(os.environ["SOBERBULL_STORE"])
    try:
        return st.requests_today("alphavantage")
    finally:
        st.close()


def test_every_page_has_the_search_box_and_the_empty_search_explains_itself(desk):
    for path in ("/", "/portfolio", "/assistant", "/search"):
        html = desk.get(path).text
        assert (
            'action="/search"' in html
            and 'aria-label="Find a stock by name or ticker, or ask a question"' in html
        )
    page = desk.get("/search").text
    assert "Find a stock" in page and "Siemens" in page and "SEC" in page
    assert desk.get("/search?q=").status_code == 200


def test_your_own_symbols_come_first_with_open_and_analyse_and_the_us_list_offers_adding(desk):
    page = desk.get("/search?q=acme").text
    assert "Your symbols" in page and "US-listed companies" in page
    assert page.index("Your symbols") < page.index("US-listed companies")
    assert 'href="/s/ACMEX"' in page and 'href="/analyze/ACMEX"' in page
    assert 'action="/portfolio/add"' in page and 'name="symbol" value="ACME"' in page
    assert 'name="symbol" value="ACMEX"' not in page  # already yours: not offered twice
    assert 'name="fetch" value="1"' in page and "Add and fetch" in page
    assert 'name="csrf"' in page and 'value="acme"' in page  # the search stays in the box


def test_third_party_names_and_the_search_text_are_escaped(desk):
    page = desk.get("/search?q=evil").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    bad = desk.get("/search?q=%3Cscript%3E")
    assert bad.status_code == 400 and "<script>" not in bad.text and "2 to 60" in bad.text
    assert desk.get("/search?q=a").status_code == 400


def test_nothing_found_says_so_and_names_the_next_step(desk):
    page = desk.get("/search?q=zzzzqq").text
    assert "Nothing among your own symbols or the US list fits" in page and "zzzzqq" in page
    assert "Search worldwide" in page and "disabled" in page
    assert "/setup#key-ALPHAVANTAGE_API_KEY" in page  # no key yet: the step is named


def test_a_list_that_cannot_be_read_does_not_hide_your_own_symbols(desk):
    class Down:
        def companies(self):
            raise ConnectorError("sec: set SOBERBULL_CONTACT first")

    desk.prov_.filings = lambda: Down()
    page = desk.get("/search?q=acmex").text
    assert "US company list:" in page and "SOBERBULL_CONTACT" in page
    assert "Your symbols" in page and 'href="/analyze/ACMEX"' in page


def test_the_worldwide_search_spends_one_request_once_and_shows_currencies(desk, monkeypatch):
    sent = with_key(desk, monkeypatch)
    page = desk.get("/search?q=sap").text
    assert "Search worldwide (1 request)" in page and "disabled" not in page.split("<main")[1]
    assert sent == [] and requests_today(desk) == 0  # looking spends nothing
    r = desk.post("/search/world", data={"csrf": csrf_of(desk), "q": "sap"}, headers=ORIGIN)
    assert r.status_code == 200 and len(sent) == 1 and sent[0]["keywords"] == "sap"
    assert requests_today(desk) == 1
    assert "Worldwide" in r.text and "SAP.DEX" in r.text and "XETRA" in r.text
    assert "SAP SE &lt;b&gt;ADR&lt;/b&gt;" in r.text and "<b>ADR</b>" not in r.text
    assert "quoted in EUR" in r.text and "does not convert" in r.text
    assert "k-secret" not in r.text
    again = desk.get("/search?q=SAP").text  # the stored answer, no new request
    assert "SAP.DEX" in again and "Search worldwide" not in again
    desk.post("/search/world", data={"csrf": csrf_of(desk), "q": "SAP"}, headers=ORIGIN)
    assert len(sent) == 1 and requests_today(desk) == 1


def test_a_used_up_budget_and_a_provider_limit_are_said_in_words(desk, monkeypatch):
    import os

    sent = with_key(desk, monkeypatch)
    st = Store(os.environ["SOBERBULL_STORE"])
    for _ in range(20):
        st.count_request("alphavantage")
    st.close()
    r = desk.post("/search/world", data={"csrf": csrf_of(desk), "q": "siemens"}, headers=ORIGIN)
    assert r.status_code == 502 and "Worldwide search:" in r.text and "budget" in r.text
    assert sent == [] and "Your symbols" not in r.text and "Search worldwide" in r.text

    sent = with_key(desk, monkeypatch, lambda: {"Information": "Thank you. 25 requests a day."})
    st = Store(os.environ["SOBERBULL_STORE"])
    st.db.execute("DELETE FROM usage")
    st.db.commit()
    st.close()
    r = desk.post("/search/world", data={"csrf": csrf_of(desk), "q": "acme"}, headers=ORIGIN)
    assert r.status_code == 502 and "Worldwide search:" in r.text
    assert "Your symbols" in r.text  # what was found locally is still shown
    assert requests_today(desk) == 1  # the request was made, so it counts


def test_the_search_form_needs_the_form_token_and_a_usable_text(desk):
    assert desk.post("/search/world", data={"q": "sap"}, headers=ORIGIN).status_code == 403
    r = desk.post("/search/world", data={"csrf": csrf_of(desk), "q": ""}, headers=ORIGIN)
    assert r.status_code == 400 and "2 to 60" in r.text


def test_the_demo_finds_its_invented_companies_and_keeps_the_worldwide_search_off(
    tmp_path, monkeypatch
):
    folder = tmp_path / "demo"
    demo.build(folder)
    for name in (
        "SOBERBULL_STORE",
        "SOBERBULL_CONFIG",
        "SOBERBULL_UI",
        "SOBERBULL_DESK",
        "SOBERBULL_CACHE",
        "SOBERBULL_DEMO",
    ):  # set through monkeypatch first, so the demo's settings are put back after the test
        monkeypatch.setenv(name, "x")
    demo.use(folder)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "k-secret")
    c = TestClient(
        create_app(TOKEN, 8765, demo_sources.DemoProviders()), base_url=BASE, follow_redirects=False
    )
    assert c.get(f"/?token={TOKEN}").status_code == 303
    page = c.get("/search?q=robotics").text
    assert "Acme Robotics" in page and 'href="/analyze/ACMEX"' in page
    assert "Demo: worldwide search is switched off." in page and "k-secret" not in page
    assert demo_sources.DemoProviders().filings().companies()[0][0] == "ACMEX"


def test_what_the_walk_through_found_is_fixed(desk):
    """Found by walking the way a new user goes: the menu stays on one line, a fetched ticker
    names its next steps, and an analysis without prices says where to get them."""
    from soberbull.dashboard.ticker_jobs import jobs_html

    home = desk.get("/").text
    head, foot = home.split("<main")[0], home.split("</main>")[1]
    assert "127.0.0.1 only" not in head and "127.0.0.1 only · read-only" in foot
    job = {"symbol": "MU", "state": "done", "setup": "s", "outcomes": [], "missing": []}
    done = jobs_html([job], [], "")
    assert 'href="/s/MU">Open MU' in done and 'href="/analyze/MU">Analyze MU' in done
    assert "Analyze MU" not in jobs_html([{**job, "state": "fetching"}], [], "")
    page = desk.get("/analyze/ZZZZ").text
    assert 'href="/search?q=ZZZZ">Find it and fetch its prices</a>' in page
    assert 'on the <a href="/assistant">Assistant page</a>' in page  # not "below": nothing is


def test_numbers_from_an_import_ride_along_to_the_add_button_and_a_new_search(desk):
    page = desk.get("/search?q=acme&shares=12,5&cost=110.4&currency=eur").text
    assert "From your import:" in page
    assert "12.5 shares, bought at 110.4, quoted in EUR" in page
    for name, value in (("shares", "12.5"), ("cost", "110.4"), ("currency", "EUR")):
        # once in the add button's form and once in the search box, so a new search keeps them
        assert page.count(f'name="{name}" value="{value}"') >= 2


def test_odd_numbers_in_the_link_are_dropped_not_written_into_the_profile(desk):
    for query in (
        "shares=abc&cost=5",  # not a number
        "shares=-3",  # not above zero
        "shares=inf",
        "cost=5&currency=USD",  # a price without shares is no position
    ):
        page = desk.get(f"/search?q=acme&{query}").text
        assert "From your import:" not in page and 'name="shares"' not in page.split("<main")[1]
    odd = desk.get("/search?q=acme&shares=5&currency=%3Cscript%3E").text
    assert "<script>" not in odd and 'name="currency"' not in odd.split("<main")[1]
    assert "5 shares" in odd  # the shares were fine; only the currency was dropped


def test_the_worldwide_search_keeps_the_numbers_from_an_import(desk, monkeypatch):
    with_key(desk, monkeypatch)
    r = desk.post(
        "/search/world",
        data={"csrf": csrf_of(desk), "q": "sap", "shares": "4", "cost": "110", "currency": "EUR"},
        headers=ORIGIN,
    )
    assert r.status_code == 200 and "SAP.DEX" in r.text and "From your import:" in r.text
    assert 'name="shares" value="4"' in r.text and 'name="currency" value="EUR"' in r.text
