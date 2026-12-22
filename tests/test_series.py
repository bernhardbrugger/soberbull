from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from soberbull import cli, collector, registry
from soberbull.connectors import ConnectorError
from soberbull.connectors import hackernews as hn_mod
from soberbull.connectors import series as series_mod
from soberbull.connectors.hackernews import parse_hn
from soberbull.connectors.series import (
    parse_fng,
    parse_nyfed,
    parse_treasury,
    parse_wikipedia,
)
from soberbull.profile import ProfileError, parse

FIX = Path(__file__).parent / "fixtures"


def text(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def js(name: str):
    return json.loads(text(name))


def test_nyfed_rates_become_a_dated_series_and_the_target_range_is_separate():
    sofr = parse_nyfed(js("nyfed_sofr_trimmed.json"), "percentRate", "SOFR")
    assert list(sofr["value"].tail(2)) == [3.95, 3.95] and sofr.index.is_monotonic_increasing
    assert sofr.index[-1] == pd.Timestamp("2026-11-02")
    upper = parse_nyfed(js("nyfed_effr_trimmed.json"), "targetRateTo", "EFFR_TARGET_UPPER")
    lower = parse_nyfed(js("nyfed_effr_trimmed.json"), "targetRateFrom", "EFFR_TARGET_LOWER")
    assert upper["value"].iloc[-1] - lower["value"].iloc[-1] == pytest.approx(0.25)
    for bad in ({}, {"refRates": []}, {"refRates": [{"effectiveDate": "2026-11-02"}]}):
        with pytest.raises(ConnectorError):
            parse_nyfed(bad, "percentRate", "SOFR")


def test_the_yield_curve_gives_one_tenor_or_a_spread_in_percentage_points():
    csv = text("treasury_yield_curve_trimmed.csv")
    ten = parse_treasury(csv, "10Y")
    assert ten["value"].iloc[-1] == 4.95 and ten.index[-1] == pd.Timestamp("2026-11-03")
    spread = parse_treasury(csv, "10Y-2Y")
    assert spread["value"].iloc[-1] == pytest.approx(4.95 - 4.61)
    assert spread.index.is_monotonic_increasing and len(spread) == 11
    for bad in ("11Y", "10Y-", "x", "10Y-2Y-3Y", ""):
        with pytest.raises(ConnectorError, match="tenor"):
            parse_treasury(csv, bad)
    with pytest.raises(ConnectorError, match="not the expected CSV"):
        parse_treasury("<html>maintenance</html>", "10Y")


def test_fear_and_greed_and_wikipedia_views_are_parsed():
    fng = parse_fng(js("fng_trimmed.json"))
    assert list(fng["value"]) == [30.0, 34.0, 37.0, 26.0, 34.0]  # oldest first
    assert fng.index[-1] == pd.Timestamp("2026-11-04")
    views = parse_wikipedia(js("wikipedia_pageviews_trimmed.json"), "Micron_Technology")
    assert views["value"].iloc[-1] == 1157 or len(views) > 5
    assert views.index[0] == pd.Timestamp("2026-10-20") and views["value"].min() > 0
    with pytest.raises(ConnectorError):
        parse_fng({"data": []})
    with pytest.raises(ConnectorError):
        parse_wikipedia({"items": [{"timestamp": "x", "views": "y"}]}, "A")


def test_hacker_news_titles_must_contain_the_name_as_a_whole_word():
    payload = js("hackernews_search_trimmed.json")
    # The search is fuzzy: "Micron" also found Microsoft titles, all of which are dropped
    assert parse_hn(payload, "Micron") == []
    found = parse_hn(payload, "windows")
    assert [i.title.split(" – ")[0] for i in found] == ["Show HN: Gesture Studio"]
    item = found[0]
    assert item.provider == "hackernews" and item.published.tzinfo is not None
    assert "points" in item.publisher and item.url.startswith("https://apps.microsoft.com")
    assert parse_hn(payload, "soft") == []  # "Microsoft" is not the word "soft"
    with pytest.raises(ConnectorError):
        parse_hn({"hits": "nope"}, "x")


def test_hacker_news_sends_a_bounded_title_only_query_and_refuses_odd_texts(monkeypatch):
    seen = {}

    def fake(url, params=None, **kw):
        seen.update(params)
        return js("hackernews_search_trimmed.json")

    monkeypatch.setattr(hn_mod, "get_json", fake)
    now = datetime(2026, 11, 4, tzinfo=UTC)
    reg = registry.create("news", "hackernews")
    reg.search("Windows", now.replace(day=1), now, 5)
    assert seen["restrictSearchableAttributes"] == "title" and seen["tags"] == "story"
    assert seen["hitsPerPage"] == 20 and "created_at_i>" in seen["numericFilters"]
    for bad in ("", "ab", "x" * 61):
        with pytest.raises(ConnectorError, match="3 to 60"):
            reg.search(bad, now, now)


def test_wikipedia_asks_with_an_encoded_title_and_explains_a_missing_article(monkeypatch):
    urls = []

    def fake(url, *a, **k):
        urls.append(url)
        raise ConnectorError(f"{url}: HTTP 404")

    monkeypatch.setattr(series_mod, "get_json", fake)
    with pytest.raises(ConnectorError, match="exact article title"):
        registry.create("macro", "wikipedia").series("AT&T_(company)")
    with pytest.raises(ConnectorError, match="not an article title"):
        registry.create("macro", "wikipedia").series("a/b")
    assert len(urls) == 1 and "AT%26T_%28company%29" in urls[0]  # encoded; "a/b" sent nothing
    with pytest.raises(ConnectorError, match="exact article title"):
        registry.create("macro", "wikipedia").series("Micron_Technology_xx")
    assert "Micron_Technology_xx" in urls[-1] and "/daily/" in urls[-1]


def test_series_ids_name_their_source_and_ecb_ids_keep_working():
    assert registry.split_series("nyfed:SOFR") == ("nyfed", "SOFR")
    assert registry.split_series("EXR/D.USD.EUR.SP00.A") == ("ecb", "EXR/D.USD.EUR.SP00.A")
    assert registry.split_series("wikipedia:Micron_Technology") == (
        "wikipedia",
        "Micron_Technology",
    )
    ok = ["EXR/D.USD.EUR.SP00.A", "nyfed:SOFR", "treasury:10Y-2Y", "fng:crypto", "wikipedia:AT&T"]
    assert [registry.series_id_problem(s) for s in ok] == [None] * 5
    for bad in ("mars:X", "ecb:", "nyfed:" + "x" * 201, "SOFR", 7, "nyfed:a b"):
        assert registry.series_id_problem(bad), bad


def test_the_profile_checks_series_ids_and_extra_news_sources():
    prof = parse(
        '[collect]\nmacro = ["nyfed:SOFR", "EXR/D.USD.EUR.SP00.A"]\nextra_news = ["hackernews"]\n'
    )
    assert prof.collect.macro == ("nyfed:SOFR", "EXR/D.USD.EUR.SP00.A")
    assert prof.collect.extra_news == ("hackernews",)
    with pytest.raises(ProfileError) as err:
        parse('[collect]\nmacro = ["mars:X", "SOFR"]\nextra_news = ["nope"]\n')
    message = str(err.value)
    assert "unknown source 'mars'" in message and "SOFR" in message and "extra_news" in message


def test_collection_plans_each_series_with_its_own_source_and_extra_news_with_search_text():
    prof = parse(
        '[defaults]\nprovider = "alphavantage"\nnews = "alphavantage"\n'
        '[watchlists]\nw = ["MU", "NVDA", "BTCUSDT", "AB"]\n[symbols.MU]\nquery = "Micron"\n'
        '[collect]\nmacro = ["nyfed:SOFR", "EXR/D.USD.EUR.SP00.A", "fng:crypto"]\n'
        'extra_news = ["hackernews"]\n'
    )
    labels = [t.label for t in collector.plan(prof, what=("news", "macro"))]
    assert "macro/nyfed:SOFR" in labels and "macro/ecb:EXR/D.USD.EUR.SP00.A" in labels
    assert "macro/fng:crypto" in labels
    hn = [t for t in collector.plan(prof, what=("news",)) if t.source == "hackernews"]
    assert {(t.key, t.query) for t in hn} == {("MU", "Micron"), ("NVDA", "NVDA")}
    # crypto pairs and tickers shorter than three letters say too little to search for


def test_the_macro_command_takes_a_source_prefix(monkeypatch, capsys):
    monkeypatch.setattr(series_mod, "get_json", lambda *a, **k: js("nyfed_sofr_trimmed.json"))
    assert cli.main(["macro", "nyfed:SOFR", "--last", "3"]) == 0
    out = capsys.readouterr().out
    assert "SOFR" in out and "3.95" in out and "nyfed" in out
    assert cli.main(["macro", "nyfed:NOPE"]) == 2
    assert "is not one of" in capsys.readouterr().err


def test_every_new_source_is_registered_with_terms_and_limits():
    macro = {s.id: s for s in registry.specs("macro")}
    assert {"ecb", "nyfed", "treasury", "fng", "wikipedia"} <= set(macro)
    assert macro["nyfed"].change_as == "points" and macro["wikipedia"].change_as == "percent"
    assert "hackernews" in {s.id for s in registry.specs("news")}
    for s in [*macro.values(), registry.get("news", "hackernews")]:
        assert s.terms.strip() and s.limits.strip()
        assert (s.needs == ("FRED_API_KEY",)) == (s.id == "fred")  # only FRED wants a key
