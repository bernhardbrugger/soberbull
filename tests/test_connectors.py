from __future__ import annotations

import json

import pandas as pd
import pytest

from soberbull.connectors import CsvFolder, price_provider
from soberbull.connectors import base as base_mod
from soberbull.connectors.alphavantage import AlphaVantage, parse_daily
from soberbull.connectors.base import ConnectorError, get_json
from soberbull.connectors.binance import parse_klines
from soberbull.connectors.gdelt import parse_articles

from .conftest import FIX, load_bars


def test_binance_fixture_is_parsed_into_daily_bars():
    df = load_bars("BTCUSDT")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index.is_monotonic_increasing and df.index.tz is None
    assert len(df) == 300
    assert (df["high"] >= df["low"]).all()


def test_binance_empty_answer_is_an_error():
    with pytest.raises(ConnectorError):
        parse_klines([])


def test_alphavantage_shape_is_sorted_oldest_first():
    df = parse_daily(json.loads((FIX / "alphavantage_daily_documented_shape.json").read_text()))
    assert list(df.index) == [pd.Timestamp("2026-10-28"), pd.Timestamp("2026-10-29")]
    assert df["close"].tolist() == [101.5, 100.0]


def test_alphavantage_limit_note_is_reported_not_swallowed():
    with pytest.raises(ConnectorError, match="rate"):
        parse_daily({"Note": "API rate limit reached"})


def test_alphavantage_needs_a_key(monkeypatch):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    with pytest.raises(ConnectorError, match="ALPHAVANTAGE_API_KEY"):
        AlphaVantage()


def test_gdelt_skips_articles_with_a_broken_date():
    items = parse_articles(json.loads((FIX / "gdelt_artlist_documented_shape.json").read_text()))
    assert [i.title for i in items] == ["Example headline one", "Example headline two"]
    assert items[0].published.tzinfo is not None and items[0].provider == "gdelt"


def test_csv_folder_reads_bars(tmp_path):
    load_bars("ETHUSDT").rename_axis("date").to_csv(tmp_path / "ETHUSDT.csv")
    df = CsvFolder(tmp_path).daily("ethusdt", days=50)
    assert len(df) == 50
    with pytest.raises(ConnectorError):
        CsvFolder(tmp_path).daily("NOPE")


def test_unknown_provider_is_rejected():
    with pytest.raises(ConnectorError):
        price_provider("nope")


class _Resp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._p, self.text = status, payload, text

    def json(self):
        if self._p is None:
            raise ValueError("not json")
        return self._p


def test_get_json_backs_off_on_429_then_succeeds(monkeypatch):
    answers = iter([_Resp(429), _Resp(200, {"ok": 1})])
    sleeps: list[float] = []
    monkeypatch.setattr(base_mod.httpx, "get", lambda *a, **k: next(answers))
    monkeypatch.setattr(base_mod.time, "sleep", sleeps.append)
    assert get_json("https://x.test", wait=3.0) == {"ok": 1}
    assert sleeps == [3.0]


def test_get_json_gives_up_with_a_clear_message(monkeypatch):
    monkeypatch.setattr(base_mod.httpx, "get", lambda *a, **k: _Resp(429))
    monkeypatch.setattr(base_mod.time, "sleep", lambda s: None)
    with pytest.raises(ConnectorError, match="gave up after 3 tries"):
        get_json("https://x.test", retries=2)


def test_get_json_does_not_retry_client_errors(monkeypatch):
    calls = []
    monkeypatch.setattr(base_mod.httpx, "get", lambda *a, **k: calls.append(1) or _Resp(404))
    with pytest.raises(ConnectorError, match="HTTP 404"):
        get_json("https://x.test")
    assert len(calls) == 1


def test_get_json_reports_text_answers(monkeypatch):
    monkeypatch.setattr(
        base_mod.httpx, "get", lambda *a, **k: _Resp(200, None, "Please limit requests")
    )
    monkeypatch.setattr(base_mod.time, "sleep", lambda s: None)
    with pytest.raises(ConnectorError, match="not JSON"):
        get_json("https://x.test", retries=0)


def test_env_value_prefers_the_environment_and_can_fall_back_to_the_windows_user_environment(
    monkeypatch,
):
    from soberbull import envvars

    monkeypatch.setattr(envvars, "_registry_value", lambda name: "from-registry")
    monkeypatch.setattr(envvars.sys, "platform", "win32")
    monkeypatch.setenv("SOBERBULL_NO_REGISTRY", "1")
    monkeypatch.delenv("SOME_SETTING", raising=False)
    assert envvars.env_value("SOME_SETTING") is None
    monkeypatch.delenv("SOBERBULL_NO_REGISTRY")
    assert envvars.env_value("SOME_SETTING") == "from-registry"
    monkeypatch.setenv("SOME_SETTING", "from-env")
    assert envvars.env_value("SOME_SETTING") == "from-env"
    monkeypatch.setattr(envvars.sys, "platform", "linux")
    monkeypatch.delenv("SOME_SETTING")
    assert envvars.env_value("SOME_SETTING") is None
