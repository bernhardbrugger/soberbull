"""Google Trends through SerpApi: the answer is parsed, searches are counted and capped, the key
never shows up in a message, and the source is wired into the profile, the Setup page and the
widget. The answer shape is the documented one; nothing here calls the live service."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from soberbull import registry
from soberbull.connectors import ConnectorError
from soberbull.connectors import trends as trends_mod
from soberbull.connectors.trends import GoogleTrends, parse_trends, term_from_id
from soberbull.profile import DEFAULT_BUDGETS, ProfileError, parse

FIX = Path(__file__).parent / "fixtures"
SAMPLE = json.loads((FIX / "serpapi_trends_documented_shape.json").read_text())


@pytest.fixture(autouse=True)
def _own_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("SERPAPI_MONTHLY_LIMIT", raising=False)
    monkeypatch.setenv("SERPAPI_API_KEY", "sk-test-key-123")


def test_a_timeline_becomes_a_daily_series_without_the_partial_last_point():
    df = parse_trends(SAMPLE, "Micron Technology")
    assert df.index.is_monotonic_increasing and df.index[0] == datetime(2026, 10, 20)
    assert len(df) == 29 and df["value"].max() == 100.0  # the 30th point was marked partial
    assert df["value"].iloc[-1] == 26.0


def test_odd_points_are_skipped_not_fatal_and_an_empty_answer_says_so():
    broken = {
        "interest_over_time": {
            "timeline_data": [
                "nonsense",
                {"timestamp": "x", "values": []},
                {"timestamp": "1760918400", "values": [{"extracted_value": 250}]},  # out of range
                {"timestamp": "1760918400", "values": [{"value": "<1"}]},
                {"timestamp": "1761004800", "values": [{"extracted_value": 40}]},
            ]
        }
    }
    df = parse_trends(broken, "x")
    assert list(df["value"]) == [1.0, 40.0]
    for payload, match in (
        ([], "not a JSON object"),
        ({}, "no interest data"),
        ({"interest_over_time": {"timeline_data": [{"partial_data": True}]}}, "no readable"),
        ({"error": "Invalid API key. Your API key should be here."}, "Invalid API key"),
        ({"error": "Google Trends hasn't returned any results for this query."}, "no data for"),
    ):
        with pytest.raises(ConnectorError, match=match):
            parse_trends(payload, "Zzzz")


def test_search_terms_are_checked_and_underscores_become_spaces():
    assert term_from_id("Micron_Technology") == "Micron Technology"
    assert term_from_id("AT&T") == "AT&T"
    for bad in ("", "a,b", "a b", "-x", "x" * 61, "a/b", "a;b"):
        with pytest.raises(ConnectorError, match="not a search term"):
            term_from_id(bad)
    assert registry.series_id_problem("google-trends:Micron_Technology") is None
    assert "search term" in (registry.series_id_problem("google-trends:a,b") or "")


class Fake:
    def __init__(self, payload=None, error=None):
        self.payload, self.error, self.calls = payload or SAMPLE, error, []

    def __call__(self, url, params=None, **kw):
        self.calls.append((url, dict(params or {}), kw))
        if self.error:
            raise ConnectorError(f"{url}: {self.error}")
        return self.payload


def test_one_search_asks_once_caches_for_the_next_time_and_counts_the_month(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(trends_mod, "get_json", fake)
    client = registry.create("macro", "google-trends")
    first = client.series("Micron_Technology")
    again = client.series("micron_technology")  # same term, other spelling: the cache answers
    assert len(first) == len(again) == 29 and len(fake.calls) == 1
    url, params, kw = fake.calls[0]
    assert url == "https://serpapi.com/search.json" and kw["retries"] == 0  # never repeated
    assert params["engine"] == "google_trends" and params["q"] == "Micron Technology"
    assert params["data_type"] == "TIMESERIES" and params["date"] == "today 3-m"
    assert trends_mod.searches_used() == 1
    client.series("Nvidia")
    assert trends_mod.searches_used() == 2


def test_the_monthly_limit_stops_before_serpapi_is_asked(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(trends_mod, "get_json", fake)
    monkeypatch.setenv("SERPAPI_MONTHLY_LIMIT", "2")
    client = GoogleTrends()
    client.series("A1")
    client.series("B2")
    with pytest.raises(ConnectorError, match="this month's 2 searches are used"):
        client.series("C3")
    assert len(fake.calls) == 2
    # a new month starts again at zero
    assert trends_mod.searches_used(datetime(2099, 1, 5, tzinfo=UTC)) == 0
    monkeypatch.setenv("SERPAPI_MONTHLY_LIMIT", "oops")
    assert trends_mod.monthly_limit() == trends_mod.DEFAULT_MONTHLY_LIMIT


def test_a_failure_is_counted_but_never_cached_and_the_key_never_appears(monkeypatch):
    monkeypatch.setattr(trends_mod, "get_json", Fake(error="HTTP 401 for sk-test-key-123"))
    client = GoogleTrends()
    with pytest.raises(ConnectorError) as err:
        client.series("Micron")
    assert "sk-test-key-123" not in str(err.value) and "<key>" in str(err.value)
    bad = Fake({"error": "Your account has run out of searches."})
    monkeypatch.setattr(trends_mod, "get_json", bad)
    with pytest.raises(ConnectorError, match="run out of searches"):
        client.series("Micron")
    assert len(bad.calls) == 1  # the earlier failure left nothing in the cache to answer from
    good = Fake()
    monkeypatch.setattr(trends_mod, "get_json", good)
    assert len(client.series("Micron")) == 29 and len(good.calls) == 1


def test_without_a_key_it_says_where_to_get_one(monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY")
    monkeypatch.setattr("soberbull.envvars.lookup", lambda name: (None, None))
    with pytest.raises(ConnectorError, match="SERPAPI_API_KEY"):
        registry.create("macro", "google-trends")


def test_the_source_is_registered_marked_experimental_and_has_a_small_default_budget():
    spec = registry.get("macro", "google-trends")
    assert spec.status == "experimental" and spec.needs == ("SERPAPI_API_KEY",)
    assert "leave this machine" in spec.terms and "100 searches a month" in spec.limits
    assert DEFAULT_BUDGETS["google-trends"] == 10
    assert registry.check_instance(spec, GoogleTrends(api_key="k")) == []
    prof = parse(
        '[collect]\nmacro = ["google-trends:Micron_Technology"]\n'
        "[symbols.MU]\nbenchmark = 'SMH'\n"
    )
    assert prof.collect.macro == ("google-trends:Micron_Technology",)
    with pytest.raises(ProfileError):
        parse('[collect]\nmacro = ["google-trends:a,b"]\n')
