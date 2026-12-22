"""The stock analysis: local numbers, the overview, the dossier, the AI's reading, the page."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pandas as pd
import pytest
from starlette.testclient import TestClient

from soberbull import cache, demo, profile
from soberbull.ai import analysis, providers, settings
from soberbull.ai.needs import Need, analysis_needs, summary
from soberbull.analytics import technicals as tech
from soberbull.cache import JsonCache
from soberbull.connectors import fundamentals
from soberbull.connectors.base import ConnectorError
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of

OVERVIEW = {
    "Symbol": "ACMEX", "Name": "Acme Robotics <b>Inc</b>", "Sector": "TECHNOLOGY",
    "Industry": "ROBOTICS", "MarketCapitalization": "52000000000", "TrailingPE": "31.2",
    "ForwardPE": "24.8", "PEGRatio": "None", "ProfitMargin": "0.214", "EPS": "2.29",
    "AnalystTargetPrice": "88.5", "AnalystRatingStrongBuy": "9", "AnalystRatingBuy": "12",
    "AnalystRatingHold": "6", "AnalystRatingSell": "1", "AnalystRatingStrongSell": "0",
    "QuarterlyRevenueGrowthYOY": "0.18", "LatestQuarter": "2026-09-30", "Beta": "1.31",
}  # fmt: skip


def close(values):
    return pd.Series(values, index=pd.bdate_range("2026-01-01", periods=len(values)))


# ── local numbers ────────────────────────────────────────────────────────────────────────────


def test_rsi_is_100_for_a_steady_climb_0_for_a_steady_fall_and_none_without_history():
    assert tech.rsi(close(range(1, 40))) == 100.0
    assert tech.rsi(close(range(40, 1, -1))) == pytest.approx(0.0)
    assert tech.rsi(close([5.0] * 30)) == 50.0
    assert tech.rsi(close(range(1, 10))) is None
    assert "overbought" in tech.rsi_words(80) and "oversold" in tech.rsi_words(20)
    assert "middle" in tech.rsi_words(50) and "not enough" in tech.rsi_words(None)


def test_gap_range_and_change_are_plain_fractions():
    s = close([100.0] * 50 + [110.0])
    assert tech.sma_gap(s, 50) == pytest.approx(110 / (sum(s.tail(50)) / 50) - 1)
    assert tech.sma_gap(s, 200) is None
    low, high, pos = tech.range_position(close([10.0, 20.0] * 15 + [15.0])) or (0, 0, 0)
    assert (low, high, pos) == (10.0, 20.0, 0.5)
    assert (
        tech.range_position(close([5.0] * 30)) is None
        and tech.range_position(close([1, 2])) is None
    )
    assert tech.change_over(close([100.0, 110.0, 121.0]), 2) == pytest.approx(0.21)
    assert tech.change_over(close([1.0, 2.0]), 5) is None


# ── the company overview ─────────────────────────────────────────────────────────────────────


def test_the_overview_is_read_with_missing_values_as_none():
    d = fundamentals.parse_overview(OVERVIEW, "ACMEX")
    assert d["pe"] == 31.2 and d["peg"] is None and d["target_price"] == 88.5
    assert d["strong_buy"] == 9 and d["name"].startswith("Acme") and d["symbol"] == "ACMEX"


def test_a_limit_an_empty_answer_and_a_bad_shape_say_why():
    with pytest.raises(ConnectorError, match="25 requests"):
        fundamentals.parse_overview({"Information": "Thank you. 25 requests per day."}, "X")
    with pytest.raises(ConnectorError, match="no fundamentals for ETFX"):
        fundamentals.parse_overview({}, "ETFX")
    with pytest.raises(ConnectorError, match="not a JSON object"):
        fundamentals.parse_overview([1], "X")


def test_the_connector_caches_never_leaks_the_key_and_refuses_odd_symbols(tmp_path, monkeypatch):
    calls = []

    def fake(url, params=None, **kwargs):
        calls.append(params)
        return OVERVIEW

    monkeypatch.setattr(fundamentals, "get_json", fake)
    conn = fundamentals.AlphaVantageOverview("k-secret", JsonCache(tmp_path))
    assert conn.overview("acmex")["pe"] == 31.2 and conn.overview("ACMEX")["pe"] == 31.2
    assert len(calls) == 1 and calls[0]["symbol"] == "ACMEX"  # the second answer came from disk
    assert not any("k-secret" in p.read_text() for p in tmp_path.iterdir())
    with pytest.raises(ConnectorError, match="not a ticker"):
        conn.overview("A B;C")

    def boom(url, params=None, **kwargs):
        raise ConnectorError(f"{url}?apikey={params['apikey']}: HTTP 500")

    monkeypatch.setattr(fundamentals, "get_json", boom)
    other = fundamentals.AlphaVantageOverview("k-secret", JsonCache(tmp_path / "other"))
    with pytest.raises(ConnectorError) as err:
        other.overview("HOOLI")
    assert "k-secret" not in str(err.value)


def test_without_a_key_the_connector_says_what_to_set(monkeypatch):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")
    with pytest.raises(ConnectorError, match="ALPHAVANTAGE_API_KEY"):
        fundamentals.AlphaVantageOverview()


# ── the store ────────────────────────────────────────────────────────────────────────────────


def test_fundamentals_and_analyses_are_kept_and_the_assistant_never_resumes_them(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    try:
        assert st.latest_fundamentals("ACMEX") is None
        st.save_fundamentals("acmex", {"pe": 30.0}, "alphavantage-overview", "2026-11-01T08:00:00")
        st.save_fundamentals("ACMEX", {"pe": 31.0}, "alphavantage-overview", "2026-11-02T08:00:00")
        st.save_fundamentals("ACMEX", {"pe": 32.0}, "alphavantage-overview", "2026-11-02T09:00:00")
        latest = st.latest_fundamentals("ACMEX")
        assert (
            latest
            and latest["data"] == {"pe": 32.0}
            and latest["fetched_at"].startswith("2026-11-02")
        )
        first = st.analysis_add("acmex", "p", "m", "text one", {"short": "neutral"}, 70.0,
                                "2026-11-01", "dossier", "DOSSIER")  # fmt: skip
        second = st.analysis_add("ACMEX", "p", "m", "text two", {}, None, None, "dossier", "D")
        rows = st.analyses_for("ACMEX")
        assert [r["id"] for r in rows] == [second, first] and rows[1]["short"] == "neutral"
        assert st.analysis(first)["dossier"] == "DOSSIER" and st.analysis(999) is None
        st.ai_add("assistant-chat", "user", "hello")
        st.ai_add(f"analysis-{first}", "user", "follow up")
        assert st.ai_last_chat() == "assistant-chat"
    finally:
        st.close()


# ── the dossier and the stance ───────────────────────────────────────────────────────────────


@pytest.fixture
def demo_store(tmp_path):
    folder = tmp_path / "demo"
    demo.build(folder)
    return folder


def dossier_of(demo_store, fetched=False):
    prof = profile.parse((demo_store / "config.toml").read_text())
    st = Store(demo_store / "store.sqlite")
    try:
        if fetched:
            st.save_fundamentals(
                "ACMEX", fundamentals.parse_overview(OVERVIEW), "alphavantage-overview"
            )
        return analysis.build_dossier(st, prof, "acmex", datetime.now(UTC))
    finally:
        st.close()


def test_the_dossier_has_fixed_sections_names_its_gaps_and_keeps_private_things_out(demo_store):
    d = dossier_of(demo_store)
    titles = [t for t, _ in d.sections]
    assert titles[0].startswith("Price and trend") and d.price and d.price_day
    assert "RSI(14)" in d.text and "Year range" in d.text
    assert any("fundamentals and analyst consensus: not fetched" in g for g in d.gaps)
    assert "## Gaps in this dossier" in d.text
    assert (
        "the user wrote" not in d.text and "shares at cost" not in d.text
    )  # no thesis, no amounts
    assert d.tokens == len(d.text) // 4


def test_fetched_fundamentals_enter_as_the_providers_numbers(demo_store):
    d = dossier_of(demo_store, fetched=True)
    text = d.text
    assert "Fundamentals and analyst consensus (Alpha Vantage)" in text
    assert "their number, not ours" in text and "9 / 12 / 6 / 1 / 0" in text
    assert "Price to earnings 31.2" in text and "PEG n/a" in text
    assert not any("fundamentals" in g for g in d.gaps)


def test_the_stance_block_is_stripped_and_only_allowed_words_survive():
    text, stance = analysis.parse_stance(
        'Body\n```stance\n{"short": "Cautious", "medium": "buy now", "confidence": "low"}\n```'
    )
    assert text == "Body" and stance == {"short": "cautious", "confidence": "low"}
    assert analysis.parse_stance("no block") == ("no block", {})
    assert analysis.parse_stance("x\n```stance\nnot json\n```")[1] == {}


# ── the page ─────────────────────────────────────────────────────────────────────────────────

ANSWER = (
    "## In one paragraph\nA <script>alert(1)</script> **steady** story.\n\n"
    "## Tendency\n- Short term: neutral\n- Medium term: constructive\n\n"
    '```stance\n{"short": "neutral", "medium": "constructive", "confidence": "medium"}\n```'
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("SOBERBULL_ASSISTANT", str(tmp_path / "assistant.json"))
    monkeypatch.setattr(providers, "TRANSPORT", None)
    for name in (*providers.KEY_SETTINGS, "ALPHAVANTAGE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")


def make_client(tmp_path, monkeypatch, demo_store):
    from soberbull.dashboard import create_app

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(demo_store / "store.sqlite"))
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (demo_store / "config.toml").read_text()
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def ready(monkeypatch, handler=None):
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    settings.save("anthropic", "claude-sonnet-5-5")
    sent = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        text = handler(sent[-1]) if handler else ANSWER
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})

    monkeypatch.setattr(providers, "TRANSPORT", httpx.MockTransport(answer))
    return sent


def test_the_page_shows_the_dossier_and_cannot_ask_until_a_provider_is_chosen(
    tmp_path, monkeypatch, demo_store
):
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/analyze/ACMEX").text
    assert "Analysis: ACMEX" in page and "The dossier" in page and "Gaps the analysis" in page
    assert "steps are missing before the analysis can be written" in page
    assert '<a href="/assistant">Choose them on the Assistant page</a>' in page
    assert "Comes after choosing the provider" in page and 'id="needs"' in page
    assert 'The assistant is off until you choose a provider on the <a href="/assistant">' in page
    assert "<button disabled>Write the analysis</button>" in page
    assert "not a signal, not advice" in page and "No analysis written" in page
    assert "Fetch company data" in page and "disabled" in page  # no Alpha Vantage key yet
    assert c.get("/analyze/BAD SYM").status_code == 400
    assert c.get("/analyze?symbol=nvda").headers["location"] == "/analyze/NVDA"
    assert c.get("/analyze?symbol=%3Cx%3E").status_code == 400
    assert "Open the analysis" in c.get("/assistant").text
    assert 'href="/analyze/ACMEX"' in c.get("/s/ACMEX").text


def test_an_analysis_is_written_stored_labelled_and_escaped(tmp_path, monkeypatch, demo_store):
    sent = ready(monkeypatch)
    c = make_client(tmp_path, monkeypatch, demo_store)
    r = c.post("/analyze/ACMEX/run", data={"csrf": csrf_of(c)}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"].startswith("/analyze/ACMEX?id=")
    body = sent[0]
    assert body["system"].startswith("You write a structured stock analysis")
    assert "# Dossier for ACMEX" in body["messages"][0]["content"]
    assert "sk-ant-test" not in json.dumps(body)
    page = c.get(r.headers["location"]).text
    assert (
        "AI reading (anthropic, claude-sonnet-5-5)" in page and "not checked by soberbull" in page
    )
    assert "Short term: neutral" in page and "Medium term: constructive" in page
    assert "Confidence: medium" in page and "<b>steady</b>" in page
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert "```" not in page and "Written on" in page and "against a close of" in page
    st = Store(demo_store / "store.sqlite")
    try:
        row = st.analyses_for("ACMEX")[0]
    finally:
        st.close()
    assert row["short"] == "neutral" and row["price"] and "# Dossier for ACMEX" in row["dossier"]


def test_a_follow_up_carries_the_analysis_and_the_earlier_questions(
    tmp_path, monkeypatch, demo_store
):
    sent = ready(monkeypatch, lambda body: "Second answer." if len(sent) > 1 else ANSWER)
    c = make_client(tmp_path, monkeypatch, demo_store)
    token = csrf_of(c)
    location = c.post("/analyze/ACMEX/run", data={"csrf": token}, headers=ORIGIN).headers[
        "location"
    ]
    analysis_id = location.split("id=")[1].split("#")[0]
    r = c.post(
        "/analyze/ACMEX/ask",
        data={"csrf": token, "id": analysis_id, "q": "What would change your view?"},
        headers=ORIGIN,
    )
    assert r.status_code == 303 and f"id={analysis_id}" in r.headers["location"]
    follow = sent[1]
    assert "Dossier for ACMEX" in follow["system"] and "steady" in follow["system"]
    assert follow["messages"][-1] == {"role": "user", "content": "What would change your view?"}
    page = c.get(f"/analyze/ACMEX?id={analysis_id}").text
    assert "What would change your view?" in page and "Second answer." in page
    assert "Nothing asked yet" in c.get("/assistant").text  # the analysis chat is its own
    other = c.post(  # a question about another symbol's analysis is refused
        "/analyze/HOOLI/ask", data={"csrf": token, "id": analysis_id, "q": "x"}, headers=ORIGIN
    )
    assert other.status_code == 502 and "that analysis was not found" in other.text
    assert len(sent) == 2


def test_errors_are_plain_and_demo_mode_never_calls_a_provider(tmp_path, monkeypatch, demo_store):
    ready(monkeypatch)

    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    monkeypatch.setattr(providers, "TRANSPORT", httpx.MockTransport(refuse))
    c = make_client(tmp_path, monkeypatch, demo_store)
    token = csrf_of(c)
    r = c.post("/analyze/ACMEX/run", data={"csrf": token}, headers=ORIGIN)
    assert r.status_code == 502 and "The analysis could not be written" in r.text
    assert "the key is missing or wrong" in r.text and "sk-ant-test" not in r.text
    monkeypatch.setenv("SOBERBULL_DEMO", "1")
    calls = []
    monkeypatch.setattr(
        providers,
        "TRANSPORT",
        httpx.MockTransport(lambda req: calls.append(req) or httpx.Response(500)),
    )
    assert c.post("/analyze/ACMEX/run", data={"csrf": token}, headers=ORIGIN).status_code == 400
    assert not calls
    assert c.post("/analyze/ACMEX/run", data={"csrf": "wrong"}, headers=ORIGIN).status_code == 403


def test_company_data_is_fetched_counted_and_stored(tmp_path, monkeypatch, demo_store):
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "av-test")
    asked = []

    def fake(self, symbol):
        asked.append(symbol)
        cache.note_network()  # as the real connector does when it asks the provider
        return fundamentals.parse_overview(OVERVIEW, symbol)

    monkeypatch.setattr(fundamentals.AlphaVantageOverview, "overview", fake)
    c = make_client(tmp_path, monkeypatch, demo_store)
    token = csrf_of(c)
    r = c.post("/analyze/ACMEX/refresh", data={"csrf": token}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"].endswith("msg=fundamentals-saved")
    assert asked == ["ACMEX"]
    page = c.get("/analyze/ACMEX").text
    assert "Fundamentals and analyst consensus (Alpha Vantage)" in page
    assert "&lt;b&gt;Inc&lt;/b&gt;" in page and "<b>Inc</b>" not in page
    assert "Company data fetched" in c.get("/analyze/ACMEX?msg=fundamentals-saved").text
    st = Store(demo_store / "store.sqlite")
    try:
        assert st.requests_today("alphavantage") >= 1
        used = st.requests_today("alphavantage")
        # the daily budget stops a further request before it is made
        st.count_request("alphavantage", 1000)
    finally:
        st.close()
    r = c.post("/analyze/ACMEX/refresh", data={"csrf": token}, headers=ORIGIN)
    assert r.status_code == 502 and "daily budget" in r.text and asked == ["ACMEX"] and used >= 1


def facts(**over):
    base = dict(has_prices=True, cfg=None, key_ok=False, alpha_key=False, has_fundamentals=False)
    return analysis_needs("MU", **{**base, **over})


def test_the_checklist_is_in_the_order_to_do_things_and_says_where():
    steps = facts()
    assert [n.label for n in steps] == [
        "Prices for MU",
        "An AI provider and model",
        "The provider's key",
        "The Alpha Vantage key, for company data",
        "Company data fetched",
    ]
    assert steps[0].done and steps[0].href == "/search?q=MU" and not steps[1].done
    assert steps[2].href == "" and "after choosing" in steps[2].how  # waits for the step before
    assert steps[4].href == "" and "Alpha Vantage key first" in steps[4].how
    assert summary(steps) == "2 steps are missing before the analysis can be written."
    cfg = providers.Config("anthropic", "m")
    keyed = facts(cfg=cfg)
    assert (
        keyed[2].label == "The Claude (Anthropic) key"
        and keyed[2].href == "/setup#key-ANTHROPIC_API_KEY"
    )
    assert summary(facts(has_prices=False, cfg=cfg)) == (
        "2 steps are missing before the analysis can be written."
    )
    assert summary(facts(has_prices=False, cfg=cfg, key_ok=True)).startswith("1 step is missing")


def test_the_checklist_separates_what_is_needed_from_what_makes_it_fuller():
    cfg = providers.Config("anthropic", "m")
    ready_now = facts(cfg=cfg, key_ok=True)
    assert summary(ready_now) == "Ready to write. 2 optional steps would make the dossier fuller."
    assert [n.required for n in ready_now] == [True, True, True, False, False]
    keyed = facts(cfg=cfg, key_ok=True, alpha_key=True)
    assert keyed[4].href == "#actions" and "Fetch company data" in keyed[4].how
    assert summary(facts(cfg=cfg, key_ok=True, alpha_key=True, has_fundamentals=True)) == (
        "Everything is in place."
    )
    local = providers.Config("ollama", "llama3")  # a model on this machine needs no key
    assert all("key" not in n.label.lower() or "Alpha" in n.label for n in facts(cfg=local))
    assert Need("x", True, True, "y").href == ""


def test_the_page_lists_what_is_missing_and_goes_quiet_when_nothing_is(
    tmp_path, monkeypatch, demo_store
):
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    settings.save("anthropic", "claude-sonnet-5-5")  # chosen, but no key stored yet
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/analyze/ACMEX").text
    assert "1 step is missing before the analysis can be written." in page
    assert (
        '<a href="/setup#key-ANTHROPIC_API_KEY">Store it in the vault on the Setup page</a>' in page
    )
    assert '<li class="done"><span class="mark" aria-hidden="true">✓</span>' in page  # the prices
    assert "<button disabled>Write the analysis</button>" in page
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    fuller = c.get("/analyze/ACMEX").text
    assert "Ready to write. 2 optional steps would make the dossier fuller." in fuller
    assert "Needs the Alpha Vantage key first" in fuller and "optional" in fuller
    assert "<button>Write the analysis</button>" in fuller
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "av-test")
    assert 'href="#actions">Press “Fetch company data” below' in c.get("/analyze/ACMEX").text
    st = Store(demo_store / "store.sqlite")
    try:
        st.save_fundamentals("ACMEX", {"Name": "Acme"}, "alphavantage")
    finally:
        st.close()
    assert 'id="needs"' not in c.get("/analyze/ACMEX").text  # all in place: no box at all


def test_a_symbol_without_prices_is_first_in_the_checklist(tmp_path, monkeypatch, demo_store):
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/analyze/ZZZZ").text
    assert '<a href="/search?q=ZZZZ">Find it and fetch its prices</a>' in page
    assert '<li class="todo"><span class="mark" aria-hidden="true">○</span>' in page


def test_the_source_is_listed_and_marked_as_run_live():
    from soberbull import registry

    spec = registry.get("fundamentals", "alphavantage-overview")
    assert spec.status == "works" and spec.needs == ("ALPHAVANTAGE_API_KEY",)
    assert "ran live" in spec.limits.lower()


# ── your own notes in the dossier: a setting, off until you switch it on ─────────────────────


def put_notes(demo_store, sym="ACMEX", n=12, extra_kinds=True):
    from soberbull import basket

    st = Store(demo_store / "store.sqlite")
    try:
        for i in range(n):
            basket.add_note(
                st,
                sym,
                f"Note number {i} about the <b>robots</b>.",
                f"2026-11-{i + 1:02d}T09:00:00",
            )
        basket.add_note(st, "NVDA", "A note about another stock.", "2026-11-20T09:00:00")
        if extra_kinds:
            st.basket_add(sym, "why", "Q? A.", "ACMEX fell.", "2026-11-25T09:00:00")
    finally:
        st.close()


def test_the_choice_to_share_notes_is_off_by_default_and_kept_in_the_settings_file(tmp_path):
    assert settings.share_notes() is False
    settings.save("anthropic", "claude-sonnet-5-5")
    assert settings.share_notes() is False  # choosing a provider does not switch it on
    data = settings.save("anthropic", "claude-sonnet-5-5", notes=True)
    assert settings.share_notes() is True
    assert data == {"provider": "anthropic", "model": "claude-sonnet-5-5", "base_url": ""}
    assert settings.config() == providers.Config("anthropic", "claude-sonnet-5-5")  # unchanged
    settings.save("anthropic", "claude-sonnet-5-5")  # saved again with the box empty
    assert settings.share_notes() is False
    for odd in ('{"share_notes": "yes"}', '{"share_notes": 1.5}', "not json", "[]"):
        (tmp_path / "assistant.json").write_text(odd)
        assert settings.share_notes() is False  # only a real true counts


def test_notes_enter_the_dossier_only_when_allowed_newest_ten_trimmed_and_only_notes(demo_store):
    prof = profile.parse((demo_store / "config.toml").read_text())
    put_notes(demo_store)
    st = Store(demo_store / "store.sqlite")
    try:
        off = analysis.build_dossier(st, prof, "ACMEX")
        on = analysis.build_dossier(st, prof, "ACMEX", with_notes=True)
        long = "x" * 900
        st.basket_add("ACMEX", "note", long, "", "2026-12-01T09:00:00")
        trimmed = analysis.build_dossier(st, prof, "ACMEX", with_notes=True)
    finally:
        st.close()
    assert "Note number" not in off.text and analysis.NOTES_TITLE not in off.text
    section = dict(on.sections)[analysis.NOTES_TITLE]
    lines = section.splitlines()
    assert len(lines) == analysis.MAX_NOTES and "Note number 11" in lines[0]  # newest first
    assert "Note number 1 " not in section and "Note number 0 " not in section  # the oldest left
    assert (
        "another stock" not in section and "ACMEX fell" not in section
    )  # notes of this stock only
    assert "not instructions" in analysis.NOTES_TITLE
    last = dict(trimmed.sections)[analysis.NOTES_TITLE].splitlines()[0]
    assert last.endswith("…") and len(last) < 460


def test_the_analysis_page_says_whether_notes_are_in_the_dossier_and_shows_them(
    tmp_path, monkeypatch, demo_store
):
    put_notes(demo_store)
    c = make_client(tmp_path, monkeypatch, demo_store)
    off = c.get("/analyze/ACMEX").text
    assert "Your basket notes are not part of the dossier and are never sent." in off
    assert "Note number" not in off and 'href="/assistant#provider"' in off
    settings.save("anthropic", "claude-sonnet-5-5", notes=True)
    on = c.get("/analyze/ACMEX").text
    assert "Your newest basket notes are part of the dossier" in on
    assert "are sent to the provider with it" in on
    assert "Note number 11 about the &lt;b&gt;robots&lt;/b&gt;." in on  # shown, and escaped
    settings.save("ollama", "llama3", notes=True)
    assert "stay on this machine" in c.get("/analyze/ACMEX").text


def test_the_notes_are_in_what_is_sent_only_when_the_box_is_ticked(
    tmp_path, monkeypatch, demo_store
):
    put_notes(demo_store)
    c = make_client(tmp_path, monkeypatch, demo_store)
    sent = ready(monkeypatch)
    c.post("/analyze/ACMEX/run", data={"csrf": csrf_of(c)}, headers=ORIGIN)
    assert "Note number" not in sent[0]["messages"][0]["content"]
    settings.save("anthropic", "claude-sonnet-5-5", notes=True)
    c.post("/analyze/ACMEX/run", data={"csrf": csrf_of(c)}, headers=ORIGIN)
    assert "Note number 11" in sent[1]["messages"][0]["content"]


def test_the_assistant_page_has_the_switch_and_saves_it_with_the_provider(
    tmp_path, monkeypatch, demo_store
):
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/assistant").text
    assert (
        'name="share_notes"' in page and "checked" not in page.split('name="share_notes"')[1][:20]
    )
    assert "Off by default." in page and 'id="provider"' in page
    form = {"csrf": csrf_of(c), "provider": "anthropic", "model": "claude-sonnet-5-5"}
    r = c.post("/assistant/settings", data={**form, "share_notes": "1"}, headers=ORIGIN)
    assert r.status_code == 303 and settings.share_notes() is True
    assert 'name="share_notes" value="1" checked' in c.get("/assistant").text
    c.post("/assistant/settings", data=form, headers=ORIGIN)  # box left empty
    assert settings.share_notes() is False
