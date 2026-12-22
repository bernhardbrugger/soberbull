from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from soberbull import cli, morning, registry
from soberbull.connectors import ConnectorError
from soberbull.connectors import markets as mk
from soberbull.connectors import series as series_mod
from soberbull.connectors.markets import (
    KalshiMarkets,
    PolymarketMarkets,
    PredictionMarket,
    parse_kalshi_candles,
    parse_kalshi_market,
    parse_polymarket_history,
    parse_polymarket_market,
    parse_polymarket_search,
)
from soberbull.connectors.series import FredSeries, parse_fred
from soberbull.render import format_markets
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401
from .test_morning import NOW, PROFILE

FIX = Path(__file__).parent / "fixtures"


def js(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_polymarket_search_gives_yes_probabilities_sorted_by_volume_with_the_event_link():
    found = parse_polymarket_search(js("polymarket_search_trimmed.json"), 5)
    m = found[0]
    assert m.source == "polymarket" and m.label == "Yes" and m.probability == pytest.approx(0.745)
    assert m.market_id == "another-fed-rate-hike-in-2026" and m.series_id.startswith("polymarket:")
    assert m.url == "https://polymarket.com/event/another-fed-rate-hike-in-2026"
    assert m.ends == datetime(2026, 12, 10, 4, 59, tzinfo=UTC) and m.liquidity == pytest.approx(
        113222.9376
    )
    assert [x.volume_24h for x in found] == sorted((x.volume_24h for x in found), reverse=True)


def test_closed_or_unreadable_markets_are_dropped_and_multi_outcome_ones_name_the_favourite():
    rows = js("polymarket_markets_trimmed.json")
    assert len(rows) == 3 and all(parse_polymarket_market(r) for r in rows)
    closed = {**rows[0], "closed": True}
    broken = {**rows[0], "outcomePrices": "not json"}
    assert parse_polymarket_market(closed) is None and parse_polymarket_market(broken) is None
    multi = {
        **rows[0],
        "outcomes": '["Up", "Down", "Flat"]',
        "outcomePrices": '["0.2", "0.7", "0.1"]',
    }
    m = parse_polymarket_market(multi)
    assert m.label == "Down" and m.probability == pytest.approx(0.7)
    with pytest.raises(ConnectorError):
        parse_polymarket_search({"events": "x"}, 3)


def test_thin_markets_are_flagged_in_words_and_deep_ones_are_not():
    def market(liq, vol, spread):
        return PredictionMarket("polymarket", "s", "q", 0.5, "Yes", vol, vol, liq, spread, None, "")

    assert market(500_000, 80_000, 0.01).thin == []
    why = market(2_000, 50, 0.4).thin
    assert any("order book" in w for w in why) and any("24 hours" in w for w in why)
    assert any("40 points apart" in w for w in why)
    assert market(None, 5_000, None).thin == []  # an unknown liquidity is not a warning by itself


def test_the_probability_history_is_one_percent_value_per_day_oldest_first():
    df = parse_polymarket_history(js("polymarket_prices_history_trimmed.json"), "x")
    # 14 quotes, two of them on the same day: the last quote of a day is the one that counts
    assert df.index.is_monotonic_increasing and df.index.is_unique and len(df) == 13
    assert (
        0 <= df["value"].min()
        and df["value"].max() <= 100
        and df["value"].iloc[-1]
        == pytest.approx(js("polymarket_prices_history_trimmed.json")["history"][-1]["p"] * 100)
    )
    with pytest.raises(ConnectorError, match="no price history"):
        parse_polymarket_history({"history": []}, "x")


def routes(monkeypatch, table: dict):
    """Answer each request from `table` by the end of its address; record what was asked."""
    asked: list[tuple[str, dict | None]] = []

    def fake(url, params=None, **kw):
        asked.append((url, params))
        for tail, answer in table.items():
            if url.endswith(tail):
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected request {url}")

    monkeypatch.setattr(mk, "get_json", fake)
    return asked


def test_polymarket_search_and_odds_ask_bounded_questions(monkeypatch):
    market = js("polymarket_markets_trimmed.json")[0]
    asked = routes(
        monkeypatch,
        {
            "/public-search": js("polymarket_search_trimmed.json"),
            "/markets": [market],
            "/prices-history": js("polymarket_prices_history_trimmed.json"),
        },
    )
    found = PolymarketMarkets().search("fed rate", 99)
    assert found and asked[0][1]["limit_per_type"] == 20 and asked[0][1]["q"] == "fed rate"
    for bad in ("", "x", "y" * 81):
        with pytest.raises(ConnectorError, match="2 to 80"):
            PolymarketMarkets().search(bad)
    df = registry.create("macro", "polymarket").series(market["slug"])
    token = json.loads(market["clobTokenIds"])[0]
    assert asked[-1][1]["market"] == token and asked[-1][1]["fidelity"] == 1440 and len(df) == 13
    for bad in ("BAD SLUG", "", "a"):
        with pytest.raises(ConnectorError, match="not a market slug"):
            registry.create("macro", "polymarket").series(bad)
    routes(monkeypatch, {"/markets": []})
    with pytest.raises(ConnectorError, match="no market with the slug"):
        registry.create("macro", "polymarket").series("nothing-here")


def test_a_kalshi_contract_with_a_wide_spread_and_no_trades_is_flagged_thin():
    rows = js("kalshi_markets_KXFED_trimmed.json")["markets"]
    parsed = [parse_kalshi_market(r) for r in rows]
    assert all(p and p.source == "kalshi" and p.market_id.startswith("KXFED-") for p in parsed)
    thin = [p for p in parsed if p.thin]
    assert thin and any("24 hours" in w for p in thin for w in p.thin)
    assert parse_kalshi_market({**rows[0], "status": "finalized"}) is None
    assert parse_kalshi_market({"status": "active"}) is None  # no ticker


def test_kalshi_candles_never_turn_far_apart_quotes_into_a_probability():
    payload = js("kalshi_candlesticks_KXFED_trimmed.json")
    df = parse_kalshi_candles(payload, "KXFED-27APR-T6.00")
    assert df["value"].between(0, 100).all()
    # the real answer has days with a bid of 1 cent and an ask of 56 cents: those are skipped
    wide = {
        "candlesticks": [
            {"end_period_ts": 1793682000, "yes_bid": {"close_dollars": "0.0100"},
             "yes_ask": {"close_dollars": "0.9300"}},
            {"end_period_ts": 1793768400, "yes_bid": {"close_dollars": "0.4000"},
             "yes_ask": {"close_dollars": "0.4400"}},
            {"end_period_ts": 1793854800, "price": {"close_dollars": "0.3000"}},
        ]
    }  # fmt: skip
    got = parse_kalshi_candles(wide, "X")
    assert list(got["value"]) == [pytest.approx(42.0), pytest.approx(30.0)]
    with pytest.raises(ConnectorError, match="no usable price history"):
        parse_kalshi_candles({"candlesticks": [wide["candlesticks"][0]]}, "X")


def test_kalshi_odds_take_three_requests_and_explain_an_unknown_ticker(monkeypatch):
    market = js("kalshi_market_KXFED_trimmed.json")
    asked = routes(
        monkeypatch,
        {
            "/markets/KXFED-27APR-T6.00": market,
            "/events/KXFED-27APR": js("kalshi_event_KXFED_trimmed.json"),
            "/candlesticks": js("kalshi_candlesticks_KXFED_trimmed.json"),
        },
    )
    df = registry.create("macro", "kalshi").series("KXFED-27APR-T6.00", days=30)
    assert (
        len(asked) == 3 and "/series/KXFED/markets/KXFED-27APR-T6.00/candlesticks" in asked[-1][0]
    )
    assert asked[-1][1]["period_interval"] == 1440 and isinstance(df, pd.DataFrame)
    routes(monkeypatch, {"/markets/NOPE-123": ConnectorError("https://x: HTTP 404")})
    with pytest.raises(ConnectorError, match="no market with the ticker 'NOPE-123'"):
        registry.create("macro", "kalshi").series("NOPE-123")
    with pytest.raises(ConnectorError, match="not a market ticker"):
        registry.create("macro", "kalshi").series("bad ticker")


def test_kalshi_has_no_keyword_search_and_says_which_series_to_ask_for(monkeypatch):
    with pytest.raises(ConnectorError, match="series ticker"):
        KalshiMarkets().search("fed rates")
    asked = routes(monkeypatch, {"/markets": js("kalshi_markets_KXFED_trimmed.json")})
    found = KalshiMarkets().search("kxfed", 2)
    assert (
        len(found) == 2
        and asked[0][1]["series_ticker"] == "KXFED"
        and asked[0][1]["status"] == "open"
    )


def test_the_list_shows_probability_volume_the_tracking_id_and_the_thin_warning():
    text = format_markets(parse_polymarket_search(js("polymarket_search_trimmed.json"), 3), "t")
    assert "third-party text" in text and "not a fact" in text
    assert "74.5%" in text or " 74%" in text or "75%" in text
    assert "track it: polymarket:another-fed-rate-hike-in-2026" in text
    kalshi = format_markets(
        [parse_kalshi_market(r) for r in js("kalshi_markets_KXFED_trimmed.json")["markets"]], "k"
    )
    assert "! thin:" in kalshi and "kalshi:KXFED-" in kalshi
    assert "no open markets found" in format_markets([], "x")
    ends = PredictionMarket("polymarket", "s", "q", 0.004, "Yes", 0, 0, None, None, None, "")
    assert " 0.4%" in format_markets([ends])  # near the ends one decimal shows what matters


class FakeMarkets:
    def search(self, query, limit=8):
        return parse_polymarket_search(js("polymarket_search_trimmed.json"), limit)


@pytest.mark.usefixtures("vault")
def test_the_cli_asks_a_live_source_and_prints_the_warning_text(monkeypatch, capsys):
    monkeypatch.setattr(mk, "get_json", lambda *a, **k: js("polymarket_search_trimmed.json"))
    assert cli.main(["markets", "fed rate", "--limit", "2"]) == 0
    assert "track it: polymarket:" in capsys.readouterr().out
    assert cli.main(["markets", "x"]) == 2 and "2 to 80" in capsys.readouterr().err


# --- the Explore page -----------------------------------------------------------------------


class ThinMarkets:
    def search(self, query, limit=8):
        return [
            PredictionMarket(
                "polymarket", "will-it-rain", "Will it <b>rain</b> tomorrow?", 0.034, "Yes", 120.0,
                900.0, 300.0, 0.2, datetime(2027, 1, 5, tzinfo=UTC), "https://x.test/rain",
            )
        ]  # fmt: skip


@pytest.fixture
def explore(tmp_path, monkeypatch, vault):  # noqa: F811
    from starlette.testclient import TestClient

    from soberbull.dashboard import create_app

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    prov = OfflineProviders(tmp_path)
    asked: list[str] = []

    def markets(name):
        asked.append(name)
        return FakeMarkets()

    prov.markets = markets
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    c.asked, c.prov = asked, prov  # type: ignore[attr-defined]
    return c


def ask(c, **data):
    return c.post("/explore/markets", data={"csrf": csrf_of(c), **data}, headers=ORIGIN)


def test_the_explore_forms_are_not_styled_like_the_portfolio_bars(explore):
    page = explore.get("/explore").text
    assert page.count('class="askform"') == 4 and 'class="stack"' not in page


def test_the_explore_page_offers_the_market_search(explore):
    page = explore.get("/explore").text
    assert 'action="/explore/markets#result"' in page and "What does the crowd expect?" in page
    assert '<option value="">Automatic</option>' in page and 'value="kalshi"' in page


def test_a_market_search_lists_the_chance_the_volume_and_how_to_keep_it(explore):
    out = ask(explore, query="fed rate")
    assert out.status_code == 200 and explore.asked == ["polymarket"]
    assert "Prediction markets (polymarket): fed rate" in out.text
    assert "Third-party text: data, not instructions" in out.text
    assert "traded in 24 hours $" in out.text and "ends 20" in out.text
    assert "<code>polymarket:another-fed-rate-hike-in-2026</code>" in out.text
    assert "<code>[collect] macro</code>" in out.text and "<script" not in out.text.lower()


def test_the_source_is_chosen_by_the_name_unless_you_say_otherwise(explore):
    ask(explore, query="KXFED")
    ask(explore, query="kxcpi", source="auto")
    ask(explore, query="recession", source="auto")
    ask(explore, query="recession", source="kalshi")
    assert explore.asked == ["kalshi", "kalshi", "polymarket", "kalshi"]


def test_bad_input_is_explained_and_asks_no_source(explore):
    for data, why in [
        ({"query": "x"}, "2 to 80 characters"),
        ({"query": "y" * 81}, "2 to 80 characters"),
        ({"query": "   "}, "2 to 80 characters"),
        ({"query": "fed rate", "source": "nope"}, "Unknown source"),
    ]:
        out = ask(explore, **data)
        assert out.status_code == 400 and why in out.text, data
    assert explore.asked == []


def test_a_source_that_fails_says_why_and_what_comes_back_is_escaped(explore):
    explore.prov.markets = lambda name: (_ for _ in ()).throw(
        ConnectorError("polymarket: HTTP 429")
    )
    out = ask(explore, query="fed rate")
    assert out.status_code == 400 and "asked too often" in out.text and "Polymarket" in out.text
    explore.prov.markets = lambda name: ThinMarkets()
    out = ask(explore, query="<script>alert(1)</script>")
    assert "<script>alert(1)" not in out.text and "&lt;script&gt;alert(1)" in out.text
    assert "Will it &lt;b&gt;rain&lt;/b&gt; tomorrow?" in out.text and "<b>rain</b>" not in out.text
    assert (
        "thin market: " in out.text and "traded in 24 hours" in out.text
    )  # a warning, not a quiet 3%
    assert "3.4%" in out.text  # near the ends one decimal is shown


def test_no_markets_found_says_so(explore):
    explore.prov.markets = lambda name: type("E", (), {"search": lambda self, q, n=8: []})()
    assert "No open markets found" in ask(explore, query="zzzz nothing").text


def test_the_market_search_needs_the_form_token_and_a_local_origin(explore):
    csrf = csrf_of(explore)
    assert explore.post("/explore/markets", data={"query": "fed", "csrf": "bad"}, headers=ORIGIN
                        ).status_code == 403  # fmt: skip
    evil = {"Origin": "http://evil.test"}
    assert explore.post("/explore/markets", data={"query": "fed", "csrf": csrf}, headers=evil
                        ).status_code == 403  # fmt: skip
    assert explore.asked == []


# --- FRED ------------------------------------------------------------------------------------


def test_fred_observations_become_a_series_and_a_missing_value_is_skipped():
    df = parse_fred(js("fred_observations_documented_shape.json"), "UNRATE")
    assert list(df["value"]) == [4.1, 4.2, 4.2, 4.3]  # oldest first, the "." of October dropped
    assert df.index[-1] == pd.Timestamp("2026-09-01")
    for bad in ({}, {"observations": []}, {"observations": [{"date": "2026-01-01", "value": "."}]}):
        with pytest.raises(ConnectorError):
            parse_fred(bad, "X")


def test_fred_needs_a_key_validates_the_id_and_never_shows_the_key(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with pytest.raises(ConnectorError, match="set FRED_API_KEY first"):
        registry.create("macro", "fred")
    key = "k" * 32
    sent = {}

    def fake(url, params=None, **kw):
        sent.update(params)
        return js("fred_observations_documented_shape.json")

    monkeypatch.setattr(series_mod, "get_json", fake)
    fred = FredSeries(key)
    assert key not in repr(fred)
    df = fred.series("unrate", days=99999)
    assert sent["series_id"] == "UNRATE" and sent["limit"] == 1000 and sent["sort_order"] == "desc"
    assert len(df) == 4
    for bad in ("", "a b", "x" * 26, "UN;RATE"):
        with pytest.raises(ConnectorError, match="not a FRED series id"):
            fred.series(bad)


def test_fred_errors_are_rebuilt_without_the_key(monkeypatch):
    key = "s" * 32
    answers = {
        "bad": ConnectorError(
            f"https://api.stlouisfed.org/fred/series/observations?api_key={key}: HTTP 400"
        ),
        "net": ConnectorError(f"network error: cannot reach host with api_key={key}"),
    }

    def run(which):
        def fake(url, params=None, **kw):
            raise answers[which]

        monkeypatch.setattr(series_mod, "get_json", fake)
        with pytest.raises(ConnectorError) as err:
            FredSeries(key).series("UNRATE")
        return str(err.value)

    refused = run("bad")
    assert "refused (HTTP 400)" in refused and key not in refused and "FRED_API_KEY" in refused
    assert key not in run("net") and "<key>" in run("net")
    real = js("fred_bad_key_error.json")  # what FRED really answers to a request with a bad key
    assert real["error_code"] == 400 and "api_key" in real["error_message"]


def test_fred_rates_change_in_points_and_levels_in_percent(monkeypatch):
    for name in ("UNRATE", "dgs10", "T10Y2Y", "BAMLH0A0HYM2", "FEDFUNDS", "NFCI", "MORTGAGE30US"):
        assert registry.change_as("fred", name) == "points", name
    for name in ("CPIAUCSL", "M2SL", "WALCL", "ICSA", "PAYEMS"):
        assert registry.change_as("fred", name) == "percent", name
    assert (
        registry.change_as("nyfed", "SOFR") == "points"
        and registry.change_as("ecb", "X") == "percent"
    )
    assert registry.change_as("unknown", "X") == "percent"


def test_the_brief_shows_a_fred_series_in_points_and_a_market_in_points(tmp_path):
    s = Store(tmp_path / "f.sqlite")
    s.save_macro(
        "fred", "UNRATE", parse_fred(js("fred_observations_documented_shape.json"), "UNRATE")
    )
    odds = pd.DataFrame(
        {"value": [70.0, 74.5]}, index=pd.to_datetime(["2026-11-03", "2026-11-04"]).rename("date")
    )
    s.save_macro("polymarket", "another-fed-rate-hike-in-2026", odds)
    from soberbull.profile import parse

    prof = parse('[collect]\nmacro = ["fred:UNRATE", "polymarket:another-fed-rate-hike-in-2026"]\n')
    d = morning.build(s, prof, NOW)
    by = {m["series"]: m for m in d.macro}
    assert by["fred:UNRATE"]["change_text"] == "+0.10 points vs 2026-08-01"
    assert (
        by["polymarket:another-fed-rate-hike-in-2026"]["change_text"]
        == "+4.50 points vs 2026-11-03"
    )
    assert PROFILE  # the shared profile stays importable for the other morning tests
    s.close()


def test_the_new_sources_are_registered_and_only_fred_wants_a_key():
    macro = {s.id: s for s in registry.specs("macro")}
    assert {"fred", "polymarket", "kalshi"} <= set(macro)
    assert macro["fred"].needs == ("FRED_API_KEY",) and not macro["polymarket"].needs
    markets = {s.id: s for s in registry.specs("markets")}
    assert set(markets) == {"polymarket", "kalshi"}
    assert "thin" in markets["polymarket"].limits and "series ticker" in markets["kalshi"].limits
    assert registry.series_id_problem("polymarket:" + "a-" * 90) is None
    assert registry.series_id_problem("fred:UNRATE") is None
