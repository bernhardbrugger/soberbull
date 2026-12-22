"""The Explore and Runs pages say things in plain words; these keep the wording honest."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from soberbull import readable
from soberbull.connectors.base import Event
from soberbull.dashboard.results import events_html, series_html
from soberbull.explain import Brief, Finding
from soberbull.explain_plain import story

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)


def test_a_failure_gets_a_reason_a_person_can_act_on():
    f = readable.failure_words
    assert "asked too often" in f("https://api.x.com/q: HTTP 429")
    assert "api.x.com" in f("https://api.x.com/q: HTTP 429")
    assert "key" in f("https://api.x.com/q: HTTP 403")
    assert "try again later" in f("https://api.x.com/q: HTTP 503")
    assert "Polymarket" in f("polymarket: HTTP 429")
    assert "offline" in f("https://h.org/x: gave up after 3 tries (network error: getaddrinfo)")
    assert "did not answer in time" in f("https://h.org/x: gave up after 3 tries (timed out)")
    assert "unexpected error happened (KeyError)" in f("KeyError")
    # a message that already reads as a sentence is left alone
    assert f("sec: no US-listed company with ticker ZZZ") == (
        "sec: no US-listed company with ticker ZZZ."
    )


def test_times_are_said_the_way_people_say_them():
    f = readable.ago
    assert f("2026-11-19T11:59:00+00:00", NOW) == "just now"
    assert f("2026-11-19T09:00:00+00:00", NOW) == "3 hours ago"
    assert f("2026-11-17T12:00:00+00:00", NOW) == "2 days ago"
    assert f("2026-10-01T12:00:00+00:00", NOW) == "on 01 Oct 2026"


def test_the_last_collection_is_one_sentence():
    run = {"started": "2026-11-19T09:00:00+00:00", "ok": 4, "failed": 1, "skipped": 0}
    text = readable.run_story(run, [], NOW)
    assert "3 hours ago" in text and "4 of 5" in text and "1 failed" in text
    ok = {"started": "2026-11-19T09:00:00+00:00", "ok": 3, "failed": 0, "skipped": 0}
    assert "all 3 requests worked" in readable.run_story(ok, [], NOW)
    assert "Nothing has been collected" in readable.run_story(None, [], NOW)


def test_targets_and_the_store_have_plain_names():
    assert readable.target_words("news", "alphavantage", "HOOLI") == (
        "news for HOOLI from Alpha Vantage"
    )
    assert "10 years minus 2 year" in readable.target_words("macro", "treasury", "10Y-2Y")
    rows = dict(readable.store_rows({"price_observations": 1200, "symbols": 4, "runs": 2}))
    assert rows["Daily prices"] == "1,200 bars for 4 symbols"
    assert "News" not in rows and rows["Collections so far"] == "2"


def make_brief() -> Brief:
    b = Brief(symbol="ACME", day=pd.Timestamp("2026-11-18"))
    b.findings = [
        Finding("size", "tech", {"ret": -0.052, "z": -2.9, "percentile": 1.0}),
        Finding("volume", "tech", {"volume_ratio": 3.4}),
        Finding(
            "market",
            "tech",
            {"benchmark_ret": 0.004, "expected": 0.005, "beta": 1.3, "abnormal": -0.057},
        ),
        Finding("peers", "tech", {"peer_moves": {"AA": 0.011, "BB": 0.006}, "median": 0.008}),
        Finding("regime", "tech", {"vol_ratio": 2.0, "drawdown_60d": -0.196}),
        Finding(
            "analogs", "tech", {"analogs": [{"forward_return": 0.01}, {"forward_return": -0.02}]}
        ),
    ]
    return b


def test_the_why_answer_reads_as_sentences_and_keeps_the_technical_text_as_a_tooltip():
    s = story(make_brief(), "DEMO")
    assert s.headline == "ACME fell 5.2% on 2026-11-18: a much larger move than usual."
    by = {p.question: p for p in s.points}
    assert "Far more trading than usual (3.4×" in by["Was there unusual trading?"].answer
    assert "went the other way" in by["Was it the market?"].answer
    assert by["Did similar companies move too?"].answer.startswith("No:")
    assert "unusually jumpy" in by["Is it unusually jumpy?"].answer
    assert "not a forecast" in by["What happened after similar stretches?"].answer
    assert all(p.tip for p in s.points)
    assert "z =" not in " ".join(p.answer for p in s.points)


def test_a_macro_series_shows_its_plain_name_value_and_meaning():
    df = pd.DataFrame(
        {"value": [0.20, 0.31, 0.25]},
        index=pd.to_datetime(["2026-11-17", "2026-11-18", "2026-11-19"]),
    )
    html = series_html("treasury:10Y-2Y", df, "treasury", "10Y-2Y")
    assert "Yield curve" in html and "0.25" in html
    assert "since the reading before" in html and "2026-11-19" in html


def test_events_say_how_many_and_the_biggest_and_escape_titles():
    ev = [
        Event("a", "usgs", "earthquake", "M 5.1 near <b>X</b>", datetime(2026, 11, 18, tzinfo=UTC),
              10.0, 20.0, 5.1, "M", "https://example.org/q"),
        Event("b", "usgs", "earthquake", "M 2.0 near Y", datetime(2026, 11, 17, tzinfo=UTC),
              None, None, 2.0, "M", ""),
    ]  # fmt: skip
    html = events_html(ev, "usgs", 3)
    assert "2 events reported" in html and "the largest: M 5.1 near &lt;b&gt;X" in html
    assert "<b>X</b>" not in html
    assert "Nothing was reported" in events_html([], "usgs", 3)
