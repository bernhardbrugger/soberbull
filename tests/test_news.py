from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from soberbull.cache import JsonCache
from soberbull.cli import news_provider
from soberbull.connectors import AlphaVantageNews, ConnectorError, NasdaqRss
from soberbull.connectors import alphavantage as av_mod
from soberbull.connectors import rss as rss_mod
from soberbull.connectors.alphavantage import parse_news
from soberbull.connectors.base import NewsItem
from soberbull.connectors.rss import parse_rss
from soberbull.explain import Brief

from .conftest import FIX

AV = json.loads((FIX / "alphavantage_news_MU_trimmed.json").read_text())
RSS = (FIX / "nasdaq_rss_MU_metadata_only.xml").read_text(encoding="utf-8")
ALL = (datetime(2000, 1, 1, tzinfo=UTC), datetime(2100, 1, 1, tzinfo=UTC))


def test_alphavantage_news_takes_the_sentiment_of_the_asked_ticker_only():
    items = parse_news(AV, "MU")
    assert len(items) == len(AV["feed"])
    first = items[0]
    assert first.provider == "alphavantage" and first.published.tzinfo is not None
    expected = next(t for t in AV["feed"][0]["ticker_sentiment"] if t["ticker"] == "MU")
    assert first.sentiment == pytest.approx(float(expected["ticker_sentiment_score"]))
    assert first.relevance == pytest.approx(float(expected["relevance_score"]))
    assert first.sentiment_label == expected["ticker_sentiment_label"]
    other = parse_news(AV, "ZZZZ")
    assert all(i.sentiment is None for i in other)


def test_alphavantage_news_edge_answers():
    assert parse_news({"Information": "No articles found for these filters"}, "MU") == []
    with pytest.raises(ConnectorError, match="no feed"):
        parse_news({"Information": "rate limit"}, "MU")
    broken = {"feed": [{"title": "x", "time_published": "garbage"}]}
    assert parse_news(broken, "MU") == []


def test_alphavantage_news_search_filters_the_window_and_caches(tmp_path, monkeypatch):
    calls = []

    def fake(url, params=None, **kw):
        calls.append(params["function"])
        return AV

    monkeypatch.setattr(av_mod, "get_json", fake)
    client = AlphaVantageNews(api_key="k", cache=JsonCache(tmp_path))
    client.min_interval = 0
    got = client.search("mu", *ALL)
    assert got and len(got) <= 15
    assert client.search("MU", *ALL)
    assert calls == ["NEWS_SENTIMENT"]
    day = datetime(2001, 1, 1, tzinfo=UTC)
    assert client.search("MU", day, day) == []


def test_rss_items_are_filtered_by_window_and_unescaped():
    items = parse_rss(RSS, "nasdaq-rss", *ALL)
    assert items and all(i.url.startswith("https://www.nasdaq.com/") for i in items)
    assert all(i.publisher for i in items) and all("&amp;" not in i.title for i in items)
    assert (
        parse_rss(
            RSS, "nasdaq-rss", datetime(2001, 1, 1, tzinfo=UTC), datetime(2001, 1, 2, tzinfo=UTC)
        )
        == []
    )


def test_rss_refuses_entity_tricks_and_bad_xml():
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel/></rss>'
    with pytest.raises(ConnectorError, match="refused"):
        parse_rss(bomb, "x", *ALL)
    with pytest.raises(ConnectorError, match="not valid XML"):
        parse_rss("<rss><channel>", "x", *ALL)
    assert parse_rss("<rss></rss>", "x", *ALL) == []


def test_nasdaq_search_asks_for_the_symbol(monkeypatch):
    seen = {}

    def fake(url, params=None, **kw):
        seen.update(params)
        return RSS

    monkeypatch.setattr(rss_mod, "get_text", fake)
    assert NasdaqRss().search("mu", *ALL, limit=2)
    assert seen == {"symbol": "MU"}


def test_cli_news_choice():
    assert news_provider("none", False) is None
    assert news_provider("gdelt", True) is None
    assert news_provider("nasdaq", False).name == "nasdaq-rss"


def test_brief_shows_provider_sentiment_and_says_whose_it_is():
    item = NewsItem(
        "Chip stocks slide",
        "x.com",
        "https://x.com/a",
        datetime(2026, 10, 30, tzinfo=UTC),
        "alphavantage",
        publisher="X",
        sentiment=-0.21,
        sentiment_label="Somewhat-Bearish",
        relevance=0.76,
    )
    import pandas as pd

    b = Brief(symbol="MU", day=pd.Timestamp("2026-10-30"), news=[item], sources=["s"])
    text = b.render()
    assert "provider's own score, not ours" in text and "Somewhat-Bearish -0.21" in text
    assert b.to_dict()["news"][0]["sentiment"] == -0.21
