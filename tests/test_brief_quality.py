from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from soberbull import morning
from soberbull.connectors.base import NewsItem
from soberbull.profile import parse
from soberbull.store import Store

NOW = datetime(2026, 11, 9, 12, tzinfo=UTC)


def test_a_headline_names_a_symbol_as_a_whole_word_or_by_its_query_text():
    assert morning.names_symbol("AMD shares jump after results", "AMD")
    assert morning.names_symbol(
        "1,546 Shares of Advanced Micro Devices, Inc. $AMD Purchased", "AMD"
    )
    assert morning.names_symbol("Why Nvidia stock fell", "NVDA", "Nvidia")
    assert morning.names_symbol("micron raises guidance", "MU", "Micron")
    assert not morning.names_symbol("How Aerospace Spin Off Will Impact Honeywell", "NVDA")
    assert not morning.names_symbol("MUSTANG sales rise", "MU")  # a prefix is not the symbol
    assert not morning.names_symbol("The AMDAHL law", "AMD")
    assert not morning.names_symbol("Nvidia", "NVDA")  # no query given: only the ticker counts
    assert not morning.names_symbol("a (b) c", "X", "(")  # a query is text, not a pattern


def item(title, published, url=None):
    return {"title": title, "published": published, "url": url or title}


def test_headlines_that_name_the_symbol_come_first_and_nothing_is_dropped_from_the_list():
    items = [
        item("Honeywell spin-off", "2026-11-08T10:00:00+00:00"),
        item("AMD wins a deal", "2026-11-07T10:00:00+00:00"),
        item("ETF holdings list", "2026-11-08T12:00:00+00:00"),
        item("AMD earnings preview", "2026-11-08T08:00:00+00:00"),
    ]
    ranked = morning.rank_news(items, "AMD", None, 3)
    assert [n["title"] for n in ranked] == [
        "AMD earnings preview",
        "AMD wins a deal",
        "ETF holdings list",  # the newest of the others fills the third place
    ]
    assert [n["names_symbol"] for n in ranked] == [True, True, False]
    assert len(items) == 4 and "names_symbol" not in items[0]  # the input is not changed


def prices(returns):
    index = pd.date_range(
        end=pd.Timestamp((NOW - timedelta(days=1)).date()), periods=len(returns) + 1
    )
    px = 100 * np.cumprod(np.concatenate([[1.0], 1 + returns]))
    return pd.DataFrame(
        {"open": px, "high": px, "low": px, "close": px, "volume": 1000.0}, index=index
    )


def test_two_symbols_that_are_each_others_benchmark_report_the_link_once(tmp_path):
    rng = np.random.default_rng(3)
    other = rng.normal(0, 0.01, 300)
    linked = 0.9 * other + rng.normal(0, 0.004, 300)
    broken = np.concatenate([linked[:280], rng.normal(0, 0.01, 20)])
    store = Store(tmp_path / "s.sqlite")
    store.save_bars("alphavantage", "AAA", prices(broken))
    store.save_bars("alphavantage", "BBB", prices(other))
    run = store.start_run("prices", NOW.isoformat(timespec="seconds"))
    store.finish_run(run)
    prof = parse(
        '[defaults]\nprovider = "alphavantage"\n[watchlists]\nw = ["AAA", "BBB"]\n'
        '[symbols.AAA]\nbenchmark = "BBB"\n[symbols.BBB]\nbenchmark = "AAA"\n'
    )
    digest = morning.build(store, prof, NOW)
    lines = [line for ls in digest.checks.values() for line in ls if "Co-movement" in line]
    assert len(lines) == 1 and "changed noticeably" in lines[0]
    # two symbols x two checks that always run, plus the pair once (not twice)
    assert digest.checks_run == 5
    assert "Co-movement" in digest.render() and digest.render().count("Co-movement") == 1
    store.close()


def test_the_brief_marks_headlines_that_do_not_name_the_symbol(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    store.save_bars("alphavantage", "NVDA", prices(np.random.default_rng(1).normal(0, 0.01, 90)))
    when = NOW - timedelta(hours=6)
    store.save_items(
        "news",
        [
            NewsItem("Honeywell spin-off", "x.com", "https://x/1", when, "alphavantage"),
            NewsItem("Why Nvidia stock rose", "x.com", "https://x/2", when, "alphavantage"),
        ],
        symbol="NVDA",
    )
    run = store.start_run("prices", NOW.isoformat(timespec="seconds"))
    store.finish_run(run)
    plain = parse('[defaults]\nprovider = "alphavantage"\n[watchlists]\nw = ["NVDA"]\n')
    named = parse(
        '[defaults]\nprovider = "alphavantage"\n[watchlists]\nw = ["NVDA"]\n'
        '[symbols.NVDA]\nquery = "Nvidia"\n'
    )
    text = morning.build(store, plain, NOW).render()
    assert (
        "[tagged NVDA; title does not name it]" in text and text.count("title does not name") == 2
    )
    better = morning.build(store, named, NOW).render()
    assert better.count("title does not name") == 1
    assert better.index("Why Nvidia stock rose") < better.index("Honeywell spin-off")
    store.close()
