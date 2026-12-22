"""Ask your desk: plain questions answered from the store, never guessed."""

from __future__ import annotations

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd

from soberbull import ask, ask_window, cli, profile
from soberbull.connectors.base import InsiderTrade, NewsItem
from soberbull.dashboard.ask_view import answer_html
from soberbull.store import Store

from .test_dashboard import csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

DAYS = pd.bdate_range("2025-01-01", periods=300)
PROFILE = '[symbols.ACME]\nnews = "none"\n[symbols.ALL]\nnews = "none"\n'


def stored(tmp_path, with_prices: bool = True, n: int = 300):
    store = Store(tmp_path / "s.sqlite")
    if with_prices:
        close = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, n))),
                          index=DAYS[-n:])  # fmt: skip
        frame = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close, "volume": 100.0}
        )
        store.save_bars("alphavantage", "ACME", frame)
    return store, profile.parse(PROFILE)


def test_a_question_is_told_from_a_company_name():
    for q in ("what changed?", "Why did MU fall", "how is my portfolio doing today", "MU up?"):
        assert ask.looks_like_question(q), q
    for q in ("MU", "Deutsche Bank", "nvidia corp", "", "   "):
        assert not ask.looks_like_question(q), q


def test_only_your_own_symbols_are_named_and_ordinary_words_are_not_tickers():
    own = {"ACME", "ALL", "F"}
    assert ask.named_symbol("how is ACME doing", own) == "ACME"
    assert ask.named_symbol("how is acme doing?", own) == "ACME"
    assert ask.named_symbol("how is ALL doing", own) == "ALL"
    assert ask.named_symbol("what is all this", own) == ""  # an ordinary word
    assert ask.named_symbol("is F a good idea", own) == ""  # one letter: use the search
    assert ask.named_symbol("how is NVDA", own) == ""  # not yours
    assert ask.named_symbol("ACME.", own) == "ACME"


def test_a_symbol_question_gives_the_close_the_day_and_its_source(tmp_path):
    store, prof = stored(tmp_path)
    ans = ask.answer(store, prof, "How is ACME doing?")
    text = ans.render()
    assert ans.topic == "symbol" and ans.symbol == "ACME"
    assert "ACME closed at" in text and "on the day" in text and "over 5 days" in text
    assert "From: stored prices" in text and "not a forecast" in text
    assert ("Open ACME", "/s/ACME") in ans.links
    store.close()


def test_a_symbol_without_prices_says_so_instead_of_guessing(tmp_path):
    store, prof = stored(tmp_path, with_prices=False)
    text = ask.answer(store, prof, "how is ACME doing").render()
    assert "No stored prices for ACME yet" in text
    store.close()


def test_what_changed_and_what_is_coming_up_have_their_answers_and_their_empty_states(tmp_path):
    store, prof = stored(tmp_path)
    changed = ask.answer(store, prof, "what changed since yesterday?")
    assert changed.topic == "changed" and "From: the morning digest" in changed.render()
    assert any(x for x in changed.lines)
    ahead = ask.answer(store, prof, "what is coming up?")
    assert ahead.topic == "ahead" and "Nothing dated in the next 60 days" in ahead.render()
    store.close()
    (tmp_path / "e").mkdir()
    bare, bare_prof = stored(tmp_path / "e", with_prices=False)
    none = ask.answer(bare, bare_prof, "what changed today")
    assert "No symbols with stored prices yet" in none.render()
    bare.close()


def test_the_portfolio_question_asks_for_positions_when_there_are_none(tmp_path):
    store, prof = stored(tmp_path)
    text = ask.answer(store, prof, "how is my portfolio?").render()
    assert "No positions in your profile yet" in text
    store.close()


def test_no_store_and_no_match_are_both_answered_in_words(tmp_path):
    prof = profile.parse(PROFILE)
    nothing = ask.answer(None, prof, "what changed today")
    assert nothing.title == "Nothing collected yet" and "Run a collection" in nothing.render()
    lost = ask.answer(None, prof, "tell me a joke about pelicans")
    assert lost.topic == "unknown" and "Try: " in lost.render()
    assert ("Ask the Assistant", "/assistant") in lost.links
    assert "Try: How is ACME doing?" in lost.render()  # one of your own symbols


def test_the_command_line_asks_the_same_way(tmp_path, capsys):
    store, _ = stored(tmp_path)
    store.close()
    cfg = tmp_path / "c.toml"
    cfg.write_text(PROFILE)
    args = ["--config", str(cfg), "ask", "--store", str(tmp_path / "s.sqlite")]
    assert cli.main([*args, "how", "is", "ACME", "doing"]) == 0
    assert "ACME closed at" in capsys.readouterr().out
    assert (
        cli.main(
            ["--config", str(cfg), "ask", "--store", str(tmp_path / "no.sqlite"), "what changed"]
        )
        == 0
    )
    assert "Nothing collected yet" in capsys.readouterr().out


# ── time words, insiders, headlines and filings ────────────────────────────────────────────────

NOW = datetime(2026, 2, 27, 12, 0, tzinfo=UTC)  # a Friday; the stored prices end on 2026-02-23


def test_the_time_words_become_a_dated_window_and_unclear_ones_become_none():
    wed = date(2026, 12, 16)
    assert ask_window.window_of("how did MU do since Monday", wed).since == date(2026, 12, 14)
    assert ask_window.window_of("since monday", date(2026, 12, 14)).days == 7  # a week, not zero
    assert ask_window.window_of("the last 3 weeks", wed).days == 21
    assert ask_window.window_of("anything this week?", wed).days == 7
    assert ask_window.window_of("this month", wed).days == 30
    assert ask_window.window_of("in the last 900 days", wed).days == 365  # capped, and says so
    assert "since Wed 2026-12-09" in ask_window.window_of("last week", wed).label
    for q in ("what changed today", "and yesterday?", "how is MU", ""):
        assert ask_window.window_of(q, wed) is None, q


def test_a_move_runs_from_the_last_close_before_the_window_and_never_guesses_further_back():
    close = pd.Series([10.0, 11.0, 12.0, 15.0], index=pd.bdate_range("2026-02-02", periods=4))
    mv = ask_window.move_over(close, date(2026, 2, 3))
    assert mv is not None and mv.base == 11.0 and mv.last == 15.0
    assert round(mv.change, 4) == round(15 / 11 - 1, 4)
    assert ask_window.move_over(close, date(2026, 1, 1)) is None  # history starts later
    assert ask_window.move_over(close, date(2026, 3, 1)) is None  # nothing after the start
    assert ask_window.move_over(close.iloc[:1], date(2026, 2, 3)) is None


def test_a_symbol_and_the_watchlist_can_be_asked_over_a_span(tmp_path):
    store, prof = stored(tmp_path)
    one = ask.answer(store, prof, "How did ACME do since Monday?", NOW).render()
    assert "ACME went from" in one and "over since Monday 2026-02-23" in one
    many = ask.answer(store, prof, "what moved in the last 30 days?", NOW)
    assert many.title == "What moved" and many.lines[1].startswith("ACME ")
    assert "ALL" not in " ".join(many.lines)  # no stored prices: left out, not invented
    store.close()
    (tmp_path / "short").mkdir()
    short, _ = stored(tmp_path / "short", n=40)
    early = ask.answer(short, prof, "how did ACME do in the last 3 months", NOW).render()
    assert "stored history of ACME starts on" in early
    short.close()
    assert "the most I look back" in ask_window.window_of("last 500 days", NOW.date()).label


def insider(code: str = "P", owner: str = "Jane Doe", sym: str = "ACME") -> InsiderTrade:
    return InsiderTrade(
        "acc-1", sym, owner, "CFO", code, "2026-02-20", "2026-02-23", 100.0, 80.0, 8000.0,
        code == "P", code == "S", 1000.0, "",
    )  # fmt: skip


def test_insiders_are_answered_for_a_window_and_say_so_when_nothing_is_stored(tmp_path):
    store, prof = stored(tmp_path)
    none = ask.answer(store, prof, "Did insiders buy anything in the last 30 days?", NOW)
    assert none.topic == "insiders" and "No open-market insider trades stored" in none.render()
    store.save_insiders([insider(), insider("A", "Award Guy")])
    some = ask.answer(store, prof, "Did the CEO or CFO of ACME buy anything lately?", NOW)
    text = some.render()
    assert "ACME: 1 insider(s) bought on the open market" in text
    assert "Award" not in text  # an award is routine and left out
    short = ask.answer(store, prof, "insiders of ACME in the last 2 days", NOW).render()
    assert "No open-market insider trades stored for ACME" in short
    store.close()


def test_headlines_and_filings_come_from_the_store_newest_first_and_are_labelled(tmp_path):
    store, prof = stored(tmp_path)
    miss = ask.answer(store, prof, "What are the headlines for ACME?", NOW).render()
    assert "No headlines stored for ACME" in miss

    def item(title, day, n):
        return NewsItem(
            title, "Wire", f"https://n.example/{n}", datetime(2026, 2, day, tzinfo=UTC), "nasdaq"
        )

    store.save_items(
        "news", [item("Old news <b>item</b>", 22, 1), item("Newer item", 25, 2)], symbol="ACME"
    )
    news = ask.answer(store, prof, "any news on ACME this week?", NOW)
    assert news.topic == "news" and news.lines[0].startswith("ACME 2026-02-25 Wire: Newer item")
    assert news.lines[1].startswith("ACME 2026-02-22") and "third-party text" in news.lines[-1]
    html = answer_html(news)
    assert "<b>item</b>" not in html and "&lt;b&gt;item&lt;/b&gt;" in html  # shown, never run
    eight_k = NewsItem(
        "8-K current report: results of operations", "sec.gov", "https://s.example/8k",
        datetime(2026, 2, 24, tzinfo=UTC), "sec",
    )  # fmt: skip
    store.save_items("filing", [eight_k], symbol="ACME")
    filings = ask.answer(store, prof, "Any SEC filings for ACME this week?", NOW).render()
    assert "ACME 2026-02-24: 8-K" in filings
    quiet = ask.answer(store, prof, "any filings for ACME in the last 1 days", NOW).render()
    assert "No filings stored for ACME" in quiet
    store.close()


def test_news_is_no_longer_a_what_changed_question_and_the_old_answers_still_work(tmp_path):
    assert ask.topic_of("what is the news") == "news"
    assert ask.topic_of("what changed since yesterday") == "changed"
    assert ask.topic_of("what is coming up") == "ahead"
    assert ask.topic_of("any insider buying") == "insiders"
    store, prof = stored(tmp_path)
    assert ask.answer(store, prof, "what changed since yesterday?", NOW).title == "What changed"
    store.close()


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def test_the_page_answers_from_the_demo_and_shows_what_can_be_asked(client):  # noqa: F811
    first = client.get("/ask")
    assert (
        first.status_code == 200 and "Things to ask" in first.text and "<script" not in first.text
    )
    one = client.get("/ask", params={"q": "How is ACMEX doing?"}).text
    assert "ACMEX closed at" in one and "From: stored prices" in one and 'href="/s/ACMEX"' in one
    changed = client.get("/ask", params={"q": "what changed since yesterday?"}).text
    assert "<h2>What changed</h2>" in changed
    book = client.get("/ask", params={"q": "how is my portfolio?"}).text
    assert "Your portfolio" in book and "it was worth" in book
    ahead = client.get("/ask", params={"q": "what is coming up?"}).text
    assert "<h2>Coming up</h2>" in ahead


def test_the_page_answers_the_new_questions(client):  # noqa: F811
    for q, title in (
        ("Did insiders buy anything in the last 30 days?", "<h2>Insiders</h2>"),
        ("What are the headlines for ACMEX?", "<h2>Headlines</h2>"),
        ("Any filings for ACMEX this week?", "<h2>Filings</h2>"),
        ("How did ACMEX do since Monday?", "<h2>ACMEX</h2>"),
        ("What moved in the last 30 days?", "<h2>What moved</h2>"),
    ):
        r = client.get("/ask", params={"q": q})
        assert r.status_code == 200 and title in r.text, q


def test_a_question_nobody_understands_lists_what_can_be_asked(client):  # noqa: F811
    page = client.get("/ask", params={"q": "tell me a joke about pelicans"}).text
    assert "did not understand" in page and "Things to ask" in page and "/assistant" in page


def test_the_question_is_escaped_and_capped(client):  # noqa: F811
    evil = client.get("/ask", params={"q": '"><script>alert(1)</script>'}).text
    assert "<script>alert(1)</script>" not in evil
    long = client.get("/ask", params={"q": "what " * 100})
    assert long.status_code == 400 and "under 200 characters" in long.text


def test_the_header_search_hands_a_question_to_the_desk_and_keeps_names_as_names(client):  # noqa: F811
    r = client.get("/search", params={"q": "what changed today?"})
    assert r.status_code == 303 and r.headers["location"].startswith("/ask?q=what+changed")
    assert client.get("/search", params={"q": "Deutsche Bank"}).status_code == 200
    assert "Find a stock or ask" in client.get("/ask").text
