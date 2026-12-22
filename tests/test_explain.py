from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from soberbull import DISCLAIMER
from soberbull.cli import main
from soberbull.connectors.base import NewsItem
from soberbull.explain import explain_move

from .conftest import FixtureNews, load_bars

DAY = "2026-04-15"


def kinds(brief):
    return [f.kind for f in brief.findings]


def test_full_brief_from_recorded_bars(prices):
    brief = explain_move("BTCUSDT", prices, day=DAY, benchmark="ETHUSDT", peers=["SOLUSDT", "NOPE"])
    assert kinds(brief) == ["size", "volume", "market", "peers", "regime", "analogs"]
    assert any("NOPE" in w for w in brief.warnings)
    text = brief.render()
    assert DISCLAIMER in text and "Sources:" in text
    assert json.loads(json.dumps(brief.to_dict()))["day"] == DAY


def test_the_judged_move_does_not_depend_on_later_data(prices):
    a = explain_move("BTCUSDT", prices, day=DAY)

    class Truncated:
        name = "trunc"

        def daily(self, symbol, days=400):
            df = load_bars(symbol)
            return df[df.index <= DAY]

    b = explain_move("BTCUSDT", Truncated(), day=DAY)
    assert a.findings[0].data == b.findings[0].data


def test_missing_day_is_a_clear_error(prices):
    with pytest.raises(ValueError, match="no bar"):
        explain_move("BTCUSDT", prices, day="2019-01-01")


def test_news_failure_is_a_warning_not_a_crash(prices):
    brief = explain_move(
        "BTCUSDT", prices, day=DAY, news=FixtureNews(error="HTTP 429"), query="bitcoin"
    )
    assert any("news unavailable" in w for w in brief.warnings)
    assert brief.news == []


def test_news_without_query_says_so(prices):
    brief = explain_move("BTCUSDT", prices, day=DAY, news=FixtureNews())
    assert any("--query" in w for w in brief.warnings)


def test_headlines_are_sorted_newest_first_and_not_scored(prices):
    old = NewsItem("Old", "a.com", "https://a.com/1", datetime(2026, 4, 14, tzinfo=UTC), "x")
    new = NewsItem("New", "b.com", "https://b.com/2", datetime(2026, 4, 15, tzinfo=UTC), "x")
    brief = explain_move("BTCUSDT", prices, day=DAY, news=FixtureNews([old, new]), query="bitcoin")
    assert [n.title for n in brief.news] == ["New", "Old"]
    assert "not scored" in brief.render()


def test_cli_runs_end_to_end_on_csv(tmp_path, capsys):
    for s in ("BTCUSDT", "ETHUSDT"):
        load_bars(s).rename_axis("date").to_csv(tmp_path / f"{s}.csv")
    code = main(
        [
            "explain-move",
            "BTCUSDT",
            "--provider",
            "csv",
            "--csv-dir",
            str(tmp_path),
            "--date",
            DAY,
            "--benchmark",
            "ETHUSDT",
            "--no-news",
            "--json",
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["symbol"] == "BTCUSDT" and out["disclaimer"] == DISCLAIMER


def test_cli_reports_errors_without_a_traceback(tmp_path, capsys):
    code = main(
        ["explain-move", "BTCUSDT", "--provider", "csv", "--csv-dir", str(tmp_path), "--no-news"]
    )
    assert code == 2 and "error:" in capsys.readouterr().err


def test_benchmark_verdict_handles_every_direction():
    from soberbull.explain import benchmark_verdict

    assert "largely consistent" in benchmark_verdict(-0.05, -0.045)
    assert "only partly" in benchmark_verdict(-0.05, -0.02)
    assert "mostly specific" in benchmark_verdict(-0.05, -0.005)
    assert "opposite" in benchmark_verdict(-0.05, 0.02)
    assert "fell much less" in benchmark_verdict(-0.053, -0.109)
    assert "rose much less" in benchmark_verdict(0.02, 0.05)
    assert benchmark_verdict(0.0, 0.01) == "no move to explain"


def test_a_headline_with_a_sentiment_but_no_relevance_still_renders():
    from datetime import timedelta

    import pandas as pd

    from soberbull.explain import Brief

    when = datetime(2026, 4, 15, 12, tzinfo=UTC)
    brief = Brief(symbol="MU", day=pd.Timestamp("2026-04-15"), sources=["x"])
    brief.news = [
        NewsItem("Scored but unranked", "x.com", "https://x/1", when, "p",
                 sentiment=-0.3, sentiment_label="Bearish", relevance=None),
        NewsItem("Fully scored", "x.com", "https://x/2", when - timedelta(hours=1), "p",
                 sentiment=0.2, sentiment_label="Bullish", relevance=0.5),
    ]  # fmt: skip
    text = brief.render()
    assert "[Bearish -0.30]" in text and "[Bullish +0.20, relevance 0.50]" in text
    assert "(SEC EDGAR, primary source)" not in text  # no filings: no heading


def test_the_filings_heading_names_where_they_come_from():
    import pandas as pd

    from soberbull.explain import Brief

    when = datetime(2026, 4, 15, 12, tzinfo=UTC)
    item = NewsItem("8-K", "sec.gov", "https://sec/1", when, "sec")
    brief = Brief(symbol="MU", day=pd.Timestamp("2026-04-15"), filings=[item], sources=["x"])
    assert "Filings in the window (SEC EDGAR, primary source):" in brief.render()
    brief.filings_label = "invented demo filings, not SEC data"
    assert "Filings in the window (invented demo filings, not SEC data):" in brief.render()
