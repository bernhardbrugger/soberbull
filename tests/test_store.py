from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from soberbull.cli import main
from soberbull.connectors.base import NewsItem
from soberbull.explain import explain_move
from soberbull.store import Store

from .conftest import FixtureNews, load_bars

T1, T2, T3 = "2026-11-01T10:00:00+00:00", "2026-11-02T10:00:00+00:00", "2026-11-03T10:00:00+00:00"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    yield s
    s.close()


def test_bars_are_written_once_and_revisions_keep_the_old_version(store):
    bars = load_bars("BTCUSDT").tail(10)
    assert store.save_bars("p", "btcusdt", bars, now=T1) == {"new": 10, "revised": 0}
    assert store.save_bars("p", "BTCUSDT", bars, now=T2) == {"new": 0, "revised": 0}
    changed = bars.copy()
    changed.iloc[-1, changed.columns.get_loc("close")] *= 1.5
    assert store.save_bars("p", "BTCUSDT", changed, now=T3) == {"new": 0, "revised": 1}
    last = bars.index[-1]
    assert store.bars_as_of("p", "BTCUSDT", as_of=T2).loc[last, "close"] == pytest.approx(
        bars.loc[last, "close"]
    )
    assert store.bars_as_of("p", "BTCUSDT").loc[last, "close"] == pytest.approx(
        changed.loc[last, "close"]
    )
    assert len(store.bars_as_of("p", "BTCUSDT", as_of="2000-01-01")) == 0
    assert store.info()["price_observations"] == 11


def test_items_keep_their_first_seen_time_and_update_the_rest(store):
    def item(sent):
        return NewsItem(
            "T",
            "x.com",
            "https://x.com/a",
            datetime(2026, 10, 30, tzinfo=UTC),
            "av",
            sentiment=sent,
            sentiment_label="Bearish",
            relevance=0.7,
        )

    assert store.save_items("news", [item(-0.2)], now=T1) == 1
    assert store.save_items("news", [item(-0.3)], now=T2) == 0
    assert store.first_seen("news", "av", "https://x.com/a") == T1
    row = store.db.execute("SELECT sentiment, last_seen FROM items").fetchone()
    assert row == (-0.3, T2)
    assert store.first_seen("news", "av", "https://nope") is None
    assert store.save_items("filing", [item(None)], now=T2) == 1
    assert store.info()["news"] == 1 and store.info()["filings"] == 1


def test_explain_move_remembers_what_it_fetched(prices, store):
    item = NewsItem("N", "b.com", "https://b.com/2", datetime(2026, 4, 15, tzinfo=UTC), "x")
    explain_move(
        "BTCUSDT",
        prices,
        day="2026-04-15",
        benchmark="ETHUSDT",
        peers=["SOLUSDT"],
        news=FixtureNews([item]),
        query="bitcoin",
        store=store,
    )
    info = store.info()
    assert info["symbols"] == 3 and info["news"] == 1 and info["price_observations"] == 900


def test_cli_store_flag_and_info(tmp_path, capsys):
    for s in ("BTCUSDT", "ETHUSDT"):
        load_bars(s).rename_axis("date").to_csv(tmp_path / f"{s}.csv")
    db = tmp_path / "cli.sqlite"
    code = main(
        [
            "explain-move",
            "BTCUSDT",
            "--provider",
            "csv",
            "--csv-dir",
            str(tmp_path),
            "--date",
            "2026-04-15",
            "--benchmark",
            "ETHUSDT",
            "--no-news",
            "--store",
            str(db),
        ]
    )
    capsys.readouterr()
    assert code == 0 and db.exists()
    assert main(["store-info", "--store", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["symbols"] == 2
