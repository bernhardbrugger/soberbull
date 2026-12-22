from __future__ import annotations

import json
from pathlib import Path

import pytest

from soberbull import registry
from soberbull.cache import JsonCache
from soberbull.connectors import twelvedata as td
from soberbull.connectors.base import ConnectorError
from soberbull.profile import parse

FIX = Path(__file__).parent / "fixtures"
SAMPLE = json.loads((FIX / "twelvedata_time_series_documented_shape.json").read_text())
ERRORS = json.loads((FIX / "twelvedata_error_documented_shapes.json").read_text())
KEY = "k-secret-123"


def test_the_documented_answer_becomes_daily_bars_oldest_first():
    df = td.parse_time_series(SAMPLE, "MU")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert [d.strftime("%Y-%m-%d") for d in df.index] == ["2026-07-13", "2026-07-14", "2026-07-15"]
    assert df.index.name == "date" and df["close"].iloc[-1] == pytest.approx(94.03)
    assert df["volume"].iloc[0] == 18002300.0 and df.dtypes.nunique() == 1  # strings became floats


def test_error_answers_carry_the_providers_own_message():
    with pytest.raises(ConnectorError, match="apikey parameter is incorrect"):
        td.parse_time_series(ERRORS["bad_key"])
    with pytest.raises(ConnectorError, match="symbol not found: ZZZZ"):
        td.parse_time_series(ERRORS["unknown_symbol"])
    with pytest.raises(ConnectorError, match="run out of API credits.*lower the budget"):
        td.parse_time_series(ERRORS["out_of_credits"])
    assert "**" not in str(
        pytest.raises(ConnectorError, td.parse_time_series, ERRORS["bad_key"]).value
    )


def test_odd_answers_are_refused_and_odd_rows_skipped():
    for bad in ([], "x", {}, {"values": []}, {"status": "ok", "values": [{"x": 1}]}):
        with pytest.raises(ConnectorError, match="twelvedata"):
            td.parse_time_series(bad)
    rows = [
        {"datetime": "2026-07-15 15:59:00", "close": "10", "open": "9", "high": "11", "low": "8"},
        {"datetime": "2026-07-14", "close": "n/a"},  # broken: left out
        {"datetime": "not a date", "close": "5"},  # broken: left out
        {"datetime": "2026-07-13", "close": "0"},  # a zero price is not a price
        {"datetime": "2026-07-12", "close": "7"},  # open, high, low and volume missing
    ]
    df = td.parse_time_series({"status": "ok", "values": rows})
    assert [d.strftime("%m-%d") for d in df.index] == ["07-12", "07-15"]  # time part dropped
    assert df.loc["2026-07-12"].tolist() == [7.0, 7.0, 7.0, 7.0, 0.0]
    assert df.loc["2026-07-15", "volume"] == 0.0


def test_the_connector_needs_a_key(monkeypatch):
    monkeypatch.delenv("TWELVEDATA_API_KEY", raising=False)
    with pytest.raises(ConnectorError, match="TWELVEDATA_API_KEY"):
        td.TwelveData()


@pytest.fixture
def client(tmp_path, monkeypatch):
    calls: list[dict] = []

    def fake_get_json(url, params=None, **kw):
        calls.append({"url": url, **params})
        return SAMPLE

    monkeypatch.setattr(td, "get_json", fake_get_json)
    monkeypatch.setattr(td.time, "sleep", lambda s: calls.append({"sleep": s}))
    monkeypatch.setattr(td, "_last_call", [0.0])
    c = td.TwelveData(api_key=KEY, cache=JsonCache(tmp_path / "cache"))
    c.calls = calls  # type: ignore[attr-defined]
    return c


def requests(client) -> list[dict]:
    return [c for c in client.calls if "url" in c]  # without the recorded waits


def test_a_request_asks_for_daily_bars_and_the_answer_is_cached(client):
    df = client.daily("mu", days=2)
    assert len(df) == 2 and df["close"].iloc[-1] == pytest.approx(94.03)  # the last two bars
    (call,) = requests(client)
    assert call["url"] == td.BASE and call["symbol"] == "MU" and call["interval"] == "1day"
    assert call["outputsize"] == 2 and call["apikey"] == KEY
    client.daily("MU", days=2)
    assert len(requests(client)) == 1  # the second question came from the cache
    client.daily("MU", days=3)
    assert len(requests(client)) == 2  # a different size is a different question
    client.daily("MU", days=999_999)
    assert requests(client)[-1]["outputsize"] == 5000  # the documented maximum


def test_requests_are_spaced_but_cached_answers_are_not(client):
    client.daily("MU")
    client.daily("NVDA")
    sleeps = [c["sleep"] for c in client.calls if "sleep" in c]
    assert len(sleeps) == 1 and 0 < sleeps[0] <= td.MIN_INTERVAL
    client.daily("MU")  # cached: no request, no wait
    assert len([c for c in client.calls if "url" in c]) == 2


def test_an_error_answer_is_not_cached(client, monkeypatch):
    monkeypatch.setattr(td, "get_json", lambda *a, **k: ERRORS["out_of_credits"])
    with pytest.raises(ConnectorError, match="credits"):
        client.daily("MU")
    monkeypatch.setattr(td, "get_json", lambda *a, **k: SAMPLE)
    assert len(client.daily("MU")) == 3  # the failure was not remembered


def test_the_key_never_appears_in_an_error(client, monkeypatch):
    def boom(url, params=None, **kw):
        raise ConnectorError(f"{url}?apikey={params['apikey']}: network error")

    monkeypatch.setattr(td, "get_json", boom)
    with pytest.raises(ConnectorError) as err:
        client.daily("MU")
    assert KEY not in str(err.value) and "<key>" in str(err.value)


def test_a_symbol_must_look_like_a_ticker(client):
    for bad in ("", "a b", "MU&apikey=x", "x" * 21):
        with pytest.raises(ConnectorError, match="not a ticker"):
            client.daily(bad)
    assert requests(client) == []
    client.daily("BRK.B")  # a share class stays a valid ticker
    assert requests(client)[-1]["symbol"] == "BRK.B"


def test_it_is_registered_as_run_live_and_usable_from_the_profile(monkeypatch):
    spec = registry.get("prices", "twelvedata")
    assert spec.needs == ("TWELVEDATA_API_KEY",) and spec.status == "works"
    assert "not checked" in spec.terms and "ran live once" in spec.limits.lower()
    assert registry.check_instance(spec, td.TwelveData(api_key="x")) == []
    prof = parse('[defaults]\nprovider = "twelvedata"\n')
    assert prof.defaults.provider == "twelvedata" and prof.collect.budgets["twelvedata"] == 300
    monkeypatch.delenv("TWELVEDATA_API_KEY", raising=False)
    with pytest.raises(ConnectorError, match="set TWELVEDATA_API_KEY"):
        registry.create("prices", "twelvedata")
    assert "twelvedata" in registry.format_connectors(registry.specs("prices"))
    with pytest.raises(ValueError, match="provider"):
        parse('[defaults]\nprovider = "nope"\n')


def test_the_setup_page_offers_a_card_for_the_key(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from soberbull.dashboard import create_app

    from .test_dashboard import BASE, TOKEN, OfflineProviders

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE)
    assert c.get(f"/?token={TOKEN}").status_code == 200
    page = c.get("/setup").text
    assert "TWELVEDATA_API_KEY" in page and "Twelve Data key" in page
