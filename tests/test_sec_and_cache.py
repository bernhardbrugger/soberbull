from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from soberbull.cache import JsonCache
from soberbull.connectors import AlphaVantage, ConnectorError, SecFilings
from soberbull.connectors import alphavantage as av_mod
from soberbull.connectors import sec as sec_mod
from soberbull.connectors.sec import describe, parse_recent

from .conftest import FIX

SUB = json.loads((FIX / "sec_submissions_MU_trimmed.json").read_text())
TICKERS = json.loads((FIX / "sec_company_tickers_trimmed.json").read_text())


def window(start: str, end: str):
    return (
        datetime.fromisoformat(start).replace(tzinfo=UTC),
        datetime.fromisoformat(end).replace(tzinfo=UTC),
    )


def test_recent_filings_are_filtered_to_the_window_and_linked_to_the_index():
    rec = SUB["filings"]["recent"]
    when = rec["acceptanceDateTime"][0][:10]
    since, until = window(f"{when}T00:00:00", f"{when}T23:59:59")
    items = parse_recent(SUB, since, until)
    assert items and all(since <= i.published < until for i in items)
    assert items[0].url.startswith("https://www.sec.gov/Archives/edgar/data/723125/")
    assert items[0].url.endswith("-index.htm") and items[0].provider == "sec"
    assert parse_recent(SUB, *window("2000-01-01T00:00:00", "2000-01-02T00:00:00")) == []


def test_describe_names_the_eight_k_items_in_words():
    assert "results of operations (earnings)" in describe("8-K", "2.02,9.01", "")
    assert "item 9.99" in describe("8-K", "9.99", "")
    assert describe("4", "", "") == "Form 4 (insider transaction report)"
    assert describe("S-8", "", "registration") == "S-8 (registration)"


def test_sec_needs_a_contact_and_says_how_to_set_it(monkeypatch):
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    with pytest.raises(ConnectorError, match="SOBERBULL_CONTACT"):
        SecFilings()


def test_sec_search_resolves_the_ticker_and_sends_the_contact_only_as_a_header(
    tmp_path, monkeypatch
):
    seen: list[dict] = []

    def fake(url, params=None, *, headers=None, **kw):
        seen.append({"url": url, "headers": headers})
        return TICKERS if "company_tickers" in url else SUB

    monkeypatch.setattr(sec_mod, "get_json", fake)
    monkeypatch.setattr(sec_mod.time, "sleep", lambda s: None)
    client = SecFilings(contact="Test Person test@example.com", cache=JsonCache(tmp_path))
    since, until = window("2000-01-01T00:00:00", "2100-01-01T00:00:00")
    assert len(client.search("mu", since, until, limit=3)) == 3
    assert "CIK0000723125" in seen[-1]["url"]
    assert all("test@example.com" not in h["url"] for h in seen)
    assert "test@example.com" in seen[0]["headers"]["User-Agent"]
    client.search("MU", since, until)
    assert sum("company_tickers" in h["url"] for h in seen) == 1
    with pytest.raises(ConnectorError, match="no US-listed company"):
        client.search("ZZZZ", since, until)


def test_cache_returns_fresh_values_expires_old_ones_and_hides_keys(tmp_path):
    c = JsonCache(tmp_path, ttl_seconds=60)
    key = "https://x.test/?apikey=SECRET123"
    c.put(key, {"a": 1})
    assert c.get(key) == {"a": 1}
    assert all("SECRET123" not in p.name for p in tmp_path.iterdir())
    assert JsonCache(tmp_path, ttl_seconds=-1).get(key) is None
    assert JsonCache(tmp_path / "missing").get("nope") is None


def test_alphavantage_uses_the_cache_and_does_not_store_error_answers(tmp_path, monkeypatch):
    payload = json.loads((FIX / "alphavantage_daily_documented_shape.json").read_text())
    calls: list[str] = []
    answers = iter([{"Information": "rate limit"}, payload])

    def fake(url, params=None, **kw):
        calls.append(params["symbol"])
        return next(answers)

    monkeypatch.setattr(av_mod, "get_json", fake)
    av = AlphaVantage(api_key="k", cache=JsonCache(tmp_path))
    av.min_interval = 0
    with pytest.raises(ConnectorError, match="rate limit"):
        av.daily("xyz")
    assert len(av.daily("xyz")) == 2
    assert len(av.daily("XYZ")) == 2
    assert calls == ["XYZ", "XYZ"]
