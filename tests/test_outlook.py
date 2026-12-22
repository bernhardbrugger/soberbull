"""What could come next: counted without looking ahead, noise is rarely called clear, a reading is
fixed, scored fairly and labelled, and the page works without an AI."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest

from soberbull import cli, hypotheses, outlook, profile, today
from soberbull.ai import outlook as ai_outlook
from soberbull.ai import providers
from soberbull.analytics import hypothesis as hyp
from soberbull.connectors.base import NewsItem
from soberbull.dashboard import outlook_view as view
from soberbull.dashboard.today_view import page_body
from soberbull.providers import Providers

from .test_demo import client, demo_env, folder  # noqa: F401
from .test_hypotheses import (  # noqa: F401
    CONFIG,
    ai,
    desk,
    frame,
    planted,
    post,
    vault,
    walk,
    web,
)

EARLY = datetime(2026, 12, 22, 7, 0, tzinfo=UTC)  # Tuesday, before New York opens
LATER = datetime(2026, 12, 22, 16, 0, tzinfo=UTC)  # the same day, while it trades


def answer(**changes) -> str:
    raw = {"lean": "down", "horizon": 5, "confidence": "low", "why": "A <b>report</b> came out.",
           "priced": "Partly.", "against": "Earlier days gave no direction.",
           "watch": "The next report.", **changes}  # fmt: skip
    return f"```effect\n{json.dumps(raw)}\n```"


def row(day: str, start: str, **changes) -> dict:
    return {"symbol": "BBB", "provider": "P", "model": "m", "day": day, "start": start,
            "horizon": 5, "lean": "up", "confidence": "low", "why": "w", "priced": "",
            "against": "a", "watch": "", "market": "MKT", **changes}  # fmt: skip


# ── what usually followed ─────────────────────────────────────────────────────────────────────


def test_days_alike_moved_the_same_way_at_least_half_as_far():
    close = walk()
    size, spans = outlook.spans("X", -0.05, close, None)
    assert size == 2.5 and [s.horizon for s in spans] == [1, 5, 20]
    moves = close.pct_change()
    for s in spans:
        assert s.result.cases and all(moves[c.day] <= -0.025 for c in s.result.cases)
        assert s.low < 0 < s.high


def test_the_day_itself_and_what_came_after_it_are_never_a_case():
    close = walk()
    end = close.index[400]
    until = close[:end]
    changed = close.copy()
    changed.iloc[401:] *= 3
    first = outlook.spans("X", -0.03, until, None)
    assert first == outlook.spans("X", -0.03, changed[:end], None)
    assert all(pd.Timestamp(c.day) < end for s in first[1] for c in s.result.cases)


def test_a_real_pattern_is_clear_and_said_with_its_direction():
    _, spans = outlook.spans("X", -0.03, planted(1200), None)
    by = {s.horizon: s for s in spans}
    assert by[5].clear and by[5].result.guess.expect == "better"
    o = outlook.Outlook("X", "2026-12-21", -0.03, "2026-12-21", 1.5, "", spans)
    assert "did better than usual over the next 5 days, more than luck" in outlook.headline(o)
    assert "random days showed as much" in outlook.span_words(o, by[5])


def test_noise_is_rarely_called_clear():
    assert outlook.false_alarms(sims=60, days=700, seed=3) <= 0.1


def test_a_tiny_move_and_a_short_history_say_so_instead_of_judging():
    o = outlook.Outlook("X", "2026-12-21", 0.001, "2026-12-21")
    o.size, o.spans = outlook.spans("X", 0.001, walk(), None)
    assert o.spans == [] and "hardly moved" in outlook.headline(o)
    assert outlook.lines(o) == [outlook.headline(o)]
    assert "hardly moved" in view.spans_html(o)
    o.ret = -0.03
    o.size, o.spans = outlook.spans("X", -0.03, walk(30), None)
    assert "Too little price history" in outlook.headline(o)
    o.size, o.spans = outlook.spans("X", -0.3, walk(300), None)
    assert "Too few days like this" in outlook.headline(o) and "none" in outlook.headline(o)
    assert "never moved like this" in outlook.span_words(o, o.spans[0])


# ── from when a reading counts ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("symbol", "day", "now", "start"),
    [
        ("AAA", "2026-12-21", EARLY, "2026-12-21"),  # nobody could trade yet
        ("AAA", "2026-12-21", LATER, "2026-12-22"),  # the news may tell the move already
        ("AAA", "2026-12-18", datetime(2026, 12, 20, 12, tzinfo=UTC), "2026-12-18"),  # a Sunday
        ("AAA", "2026-12-18", LATER, "2026-12-22"),  # old prices
        ("SAP.DEX", "2026-12-21", EARLY, "2026-12-22"),  # its opening bell is not known here
        ("BTCUSDT", "2026-12-19", datetime(2026, 12, 20, 9, tzinfo=UTC), "2026-12-20"),
    ],
)
def test_a_reading_is_never_credited_for_a_move_it_could_see(symbol, day, now, start):
    coin = '[symbols.BTCUSDT]\nprovider = "binance"\n'
    r = profile.resolve(profile.parse(CONFIG + coin), symbol)
    assert outlook.count_from(r, day, now) == start
    assert date.fromisoformat(start) >= date.fromisoformat(day)


# ── the score ─────────────────────────────────────────────────────────────────────────────────


def test_a_reading_is_held_against_the_move_beyond_its_market(desk):  # noqa: F811
    st, prof = desk
    p = hypotheses.prices(st, prof, "BBB", EARLY)
    at = -30
    day = f"{p.close.index[at]:%Y-%m-%d}"
    move = p.close.iloc[at + 5] / p.close.iloc[at] - p.market.iloc[at + 5] / p.market.iloc[at]
    st.outlook_add(row(day, day, lean="up" if move > 0 else "down"))
    [r] = outlook.readings(st, prof, EARLY)
    assert r.move == pytest.approx(move) and r.right is True
    assert r.ended == f"{p.close.index[at + 5]:%Y-%m-%d}"
    assert outlook.result_words(r).startswith("Right: ") and "beyond MKT" in outlook.result_words(r)


def test_the_first_answer_stands(desk):  # noqa: F811
    st, prof = desk
    assert st.outlook_add(row("2026-12-21", "2026-12-21"))
    assert not st.outlook_add(row("2026-12-21", "2026-12-22", lean="down"))
    [r] = outlook.readings(st, prof, EARLY)
    assert r.lean == "up" and r.move is None and "Running: 0 of 5" in outlook.result_words(r)
    late = outlook.build(st, prof, "BBB", LATER)
    assert late.reading and not late.earlier  # asked in the morning, still the one in the evening


def test_a_reading_without_its_market_prices_is_left_open_not_guessed(desk):  # noqa: F811
    st, prof = desk
    st.outlook_add(row("2026-11-02", "2026-11-02"))
    alone = profile.parse(CONFIG.replace('benchmark = "MKT"\n', 'benchmark = "GONE"\n'))
    assert outlook.readings(st, alone, EARLY)[0].move is None


def reading(lean: str, move: float | None) -> outlook.Reading:
    return outlook.Reading(1, "BBB", "2026-12-01", "P", "2026-12-01", 5, lean, "low", "w", "",
                           "a", "", "", "MKT", move, "2026-12-08")  # fmt: skip


def test_the_score_leaves_out_what_did_not_lean_and_judges_only_enough():
    s = outlook.score([reading("up", 0.1), reading("down", 0.1), reading("unclear", 0.1),
                       reading("up", None)])  # fmt: skip
    assert (s.done, s.right, s.running, s.unclear) == (2, 1, 1, 1)
    assert "takes 20" in outlook.score_words(s)
    assert outlook.Score(4, 4).luck == pytest.approx(1 / 16)
    assert "more than luck explains" in outlook.score_words(outlook.Score(20, 18))
    assert "can be luck" in outlook.score_words(outlook.Score(20, 11))
    assert "nobody knows" in outlook.score_words(outlook.Score(running=2))


# ── what the AI gets and what it may answer ───────────────────────────────────────────────────


def test_what_is_sent_holds_the_news_and_the_counts_and_nothing_you_own(desk):  # noqa: F811
    st, prof = desk
    st.save_items(
        "news", [NewsItem("AAA wins a contract", "x", "https://x/1", EARLY, "w")], symbol="AAA"
    )
    sent = ai_outlook.facts_text(outlook.build(st, prof, "AAA", EARLY))
    assert "AAA wins a contract" in sent and "What followed before" in sent and "MKT" in sent
    assert "77" not in sent and "61.5" not in sent  # shares and what was paid


def test_an_answer_outside_the_form_is_refused_not_repaired():
    got = ai_outlook.read(answer(), "")
    assert (got.lean, got.horizon, got.confidence, got.strange) == ("down", 5, "low", "")
    for bad in (answer(lean="buy"), answer(horizon=7), answer(confidence="sure"),
                answer(against=""), answer(why=""), "I think it falls.", "[1]"):  # fmt: skip
        with pytest.raises(providers.AIError):
            ai_outlook.read(bad, "")


def test_numbers_it_was_not_given_are_named():
    words = answer(why="It fell 5.2% and could fall 12% to $61 in 10 days.")
    got = ai_outlook.read(words, "X -5.2% on Monday")
    assert got.strange == "12%, $61"  # the small count of days is no claim


# ── the page ──────────────────────────────────────────────────────────────────────────────────


def test_asking_keeps_one_reading_and_shows_it_as_an_opinion(web, ai, desk):  # noqa: F811
    st, _ = desk
    page = web.get("/next/AAA").text
    assert "Ask the AI (1 request)" in page and "Goes to Ollama" in page
    assert not re.search(r"<button[^>]* disabled>Ask the AI", page)
    ai.answer = answer()
    r = post(web, "/next/AAA/ask")
    assert r.status_code == 303 and r.headers["location"] == "/next/AAA?msg=next-new#ai"
    page = web.get("/next/AAA").text
    assert "Leans down" in page and "an opinion of an AI" in page and "low confidence" in page
    assert "A &lt;b&gt;report&lt;/b&gt; came out." in page and "<b>report" not in page
    ai.sent = ""
    assert post(web, "/next/AAA/ask").headers["location"].startswith("/next/AAA?msg=next-known")
    assert ai.sent == "" and len(st.outlooks()) == 1  # no second request
    assert "Leans down" in web.get("/next").text


def test_a_failed_or_useless_answer_is_said_and_nothing_is_kept(web, ai, desk):  # noqa: F811
    st, _ = desk
    ai.answer = "Buy it!"
    r = post(web, "/next/AAA/ask")
    assert r.status_code == 502 and "The AI could not answer: the answer did not have" in r.text
    ai.status = 429
    r = post(web, "/next/AAA/ask")
    assert r.status_code == 502 and "too many requests" in r.text and st.outlooks() == []


def test_without_an_ai_the_counts_are_there_and_the_button_is_off(web, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("SOBERBULL_ASSISTANT", str(tmp_path / "none.json"))
    page = web.get("/next/AAA").text
    assert "After days like this" in page and "choose one</a>. The counts work" in page
    assert re.search(r"<button[^>]* disabled>Ask the AI", page)
    assert post(web, "/next/AAA/ask").status_code == 400


def test_unknown_and_bad_symbols_and_an_empty_store_name_the_next_step(web):  # noqa: F811
    r = web.get("/next/ZZZZ")
    assert r.status_code == 404 and "/search?q=ZZZZ" in r.text
    assert web.get("/next/not%20a%20ticker!").status_code == 400
    assert post(web, "/next/ZZZZ/ask").status_code == 404
    assert "nobody knows whether the AI is any good" in web.get("/next").text


def test_strange_numbers_are_pointed_out_on_the_card():
    r = outlook.Reading(1, "X", "2026-12-01", "P", "2026-12-01", 1, "up", "low", "w", "", "a", "",
                        "12%, $61")  # fmt: skip
    assert "It wrote numbers it was not given: 12%, $61" in view.reading_html(r)
    assert "Treat them as invented" in "\n".join(outlook.reading_lines(r))


def test_the_demo_shows_a_scored_history_that_says_it_is_invented(client):  # noqa: F811
    page = client.get("/next").text
    assert "finished readings were right; a coin gets half" in page
    one = client.get("/next/ACMEX").text
    assert "no real AI, invented answer" in one and "After days like this" in one
    assert "asking an AI is switched off" in client.get("/next/HOOLI").text


def test_today_adds_one_line_after_the_reasons(desk):  # noqa: F811
    st, prof = desk
    t = today.build(st, prof, EARLY)
    assert [o.symbol for o in t.outlooks] == [r.symbol for r in t.reasons]
    assert [s.horizon for s in t.outlooks[0].spans] in ([], [5])
    page = page_body(t, lambda text, kind="": text, EARLY)
    assert "<b>And now?</b>" in page and 'href="/next/AAA"' in page
    assert "And now? (counted from the past" in today.text(t)


# ── the command line and MCP ──────────────────────────────────────────────────────────────────


def test_the_command_line_counts_asks_once_and_lists(web, ai, capsys):  # noqa: F811
    assert cli.main(["next", "AAA"]) == 0
    out = capsys.readouterr().out
    assert "What could come next: AAA" in out and "Not asked yet" in out
    ai.answer = answer()
    assert cli.main(["next", "AAA", "--ask"]) == 0
    assert "Leans down over 5 days, low confidence" in capsys.readouterr().out
    assert cli.main(["next", "AAA", "--ask"]) == 0
    assert "the first answer stands" in capsys.readouterr().out
    assert cli.main(["next"]) == 0
    assert "Leans down" in capsys.readouterr().out
    ai.answer = "no"
    assert cli.main(["next", "BBB", "--ask"]) == 1
    assert "could not help" in capsys.readouterr().err


async def test_over_mcp_it_reads_and_never_asks(web, ai, desk):  # noqa: F811
    from mcp import Client

    from soberbull.mcp_server import create_server

    async with Client(create_server(Providers())) as c:
        got = await c.call_tool("get_outlook", {"symbol": "AAA"})
        gone = await c.call_tool("get_outlook", {"symbol": "ZZZZ"})
    assert "What could come next: AAA" in got.content[0].text and ai.sent == ""
    assert "No prices of ZZZZ are stored" in gone.content[0].text


def test_ordinary_ranges_grow_with_the_horizon():
    _, spans = outlook.spans("X", 0.03, walk(900), walk(900, seed=9))
    widths = [s.high - s.low for s in spans]
    assert widths == sorted(widths) and np.all(np.array(widths) > 0)
    assert all(s.result.guess.against == "market" for s in spans)
    assert hyp.KINDS[spans[0].result.guess.kind].id == "rise"
