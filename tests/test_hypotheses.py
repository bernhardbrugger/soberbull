"""Hypotheses: the engine never looks ahead, noise is not a find, a guess keeps its first date,
an AI only words it, and the page works without one."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from starlette.testclient import TestClient

from soberbull import cli, hypotheses, journal, profile, today
from soberbull.ai import hypotheses as ai_hyp
from soberbull.ai import providers, settings
from soberbull.analytics import hypothesis as hyp
from soberbull.dashboard import create_app
from soberbull.dashboard.hypotheses_view import card_html, chart_html
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
CONFIG = """
[defaults]
provider = "alphavantage"
benchmark = "MKT"
[watchlists]
main = ["AAA", "BBB"]
[portfolio.positions]
AAA = { shares = 77, cost = 61.5 }
"""


def walk(n=600, seed=1, end="2026-12-21"):
    index = pd.bdate_range(end=end, periods=n)
    return pd.Series(100 * np.cumprod(1 + hyp.noise(n, np.random.default_rng(seed))), index=index)


def planted(n=600, seed=2, lift=0.012):
    """After every day that falls 1.5% or more, the next two days get a lift."""
    r = hyp.noise(n, np.random.default_rng(seed), calm=True)
    for t in range(n - 2):
        if r[t] <= -0.015:
            r[t + 1] += lift
            r[t + 2] += lift
    return pd.Series(100 * np.cumprod(1 + r), index=pd.bdate_range(end="2026-12-21", periods=n))


def frame(close):
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close,
                         "volume": 1000.0}, index=close.index)  # fmt: skip


@pytest.fixture
def desk(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    for sym, close in (("AAA", planted()), ("BBB", walk(seed=4)), ("MKT", walk(seed=5))):
        st.save_bars("alphavantage", sym, frame(close), now="2026-12-22T01:00:00+00:00")
    yield st, profile.parse(CONFIG)
    st.close()


# ── the form of a guess ───────────────────────────────────────────────────────────────────────


def test_a_guess_reads_as_a_sentence_and_empty_numbers_take_the_listed_ones():
    g = hyp.make("AAA", "fall", "", None, "better", "5")
    assert (g.x, g.n, g.horizon) == (3.0, 1, 5)
    assert g.sentence == (
        "When AAA falls by 3% or more in a day, it does better than usual over the next 5 days."
    )
    w = hyp.make("AAA", "weekday", x=9, n=5, expect="worse", horizon=1, against="market")
    assert w.x is None  # a weekday has no size
    assert w.sentence == (
        "When AAA ends a Friday, it does worse than usual against its market over the next day."
    )
    assert hyp.make("AAA", "fall", "2,5").x == 2.5  # a decimal comma
    for k in hyp.KINDS:
        assert "{" not in hyp.make("AAA", k).sentence


@pytest.mark.parametrize(
    ("args", "words"),
    [
        ({"kind": "moon"}, "listed events"),
        ({"kind": "fall", "x": "lots"}, "is not a number"),
        ({"kind": "fall", "x": 0}, "from 0.5 to 50"),
        ({"kind": "fall", "x": "nan"}, "from 0.5 to 50"),
        ({"kind": "down_days", "n": 2.5}, "a whole number"),
        ({"kind": "fall", "horizon": 61}, "from 1 to 60"),
        ({"kind": "fall", "expect": "moon"}, "better or worse"),
        ({"kind": "fall", "against": "friends"}, "or with the market"),
    ],
)
def test_a_number_outside_its_range_is_refused_with_the_reason_not_bent(args, words):
    with pytest.raises(ValueError, match=re.escape(words)):
        hyp.make("AAA", **args)


# ── the engine ────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", list(hyp.KINDS))
def test_an_event_is_known_at_its_close_and_later_days_never_change_it(kind):
    close, market = walk(400), walk(400, seed=9)
    volume = pd.Series(np.random.default_rng(3).lognormal(10, 0.8, 400), index=close.index)
    dates = [f"{d:%Y-%m-%d}" for d in close.index[50:390:30]]
    g = hyp.make("AAA", kind)
    whole, first = hyp.happened(g, close, volume, market, dates)
    assert whole.any() and not whole[:first].any()
    for cut in (150, 260, 333):
        seen = [d for d in dates if d <= f"{close.index[cut - 1]:%Y-%m-%d}"]
        part, _ = hyp.happened(g, close[:cut], volume[:cut], market[:cut], seen)
        assert (part == whole[:cut]).all()


def test_a_filing_on_a_weekend_counts_from_the_next_trading_day():
    close = walk(100)
    monday = next(d for d in close.index[50:] if d.dayofweek == 0)
    dates = [f"{monday - timedelta(days=2):%Y-%m-%d}", "1999-01-01", "2030-01-01"]
    hit, first = hyp.happened(hyp.make("AAA", "filing"), close, dates=dates)
    assert [close.index[p] for p in np.flatnonzero(hit)] == [monday]
    assert close.index[first] == monday


def test_a_real_pattern_is_found_and_the_opposite_guess_is_not():
    r = hyp.test(hyp.make("AAA", "fall", 1.5, 1, "better", 2), planted())
    assert r.past.verdict == "held" and r.past.mean > r.past.usual and r.past.luck < 0.01
    other = hyp.test(hyp.make("AAA", "fall", 1.5, 1, "worse", 2), planted())
    assert other.past.verdict == "other"


def test_pure_noise_is_rarely_called_a_find():
    """A small version of `calibrate` (the full one: 600 histories, 5.3% and 4.1%)."""
    guesses = [hyp.make("A", "down_days", n=3, horizon=h, expect=e)
               for h in (1, 5) for e in hyp.EXPECT]  # fmt: skip
    found = hyp.calibrate(guesses, sims=60, days=500)
    judged = sum(n for n, _, _ in found.values())
    assert judged == 240
    assert sum(n * held for n, _, held in found.values()) / judged <= 0.10


def test_cases_never_overlap_and_end_before_the_guess_was_written():
    close = walk(400)
    written = f"{close.index[300]:%Y-%m-%d}"
    r = hyp.test(hyp.make("AAA", "up_days", n=2, horizon=10), close, written)
    at = {f"{d:%Y-%m-%d}": k for k, d in enumerate(close.index)}
    days = [at[c.day] for c in r.cases]
    assert min(np.diff(days)) >= 10
    assert max(d for d, c in zip(days, r.cases, strict=True) if not c.since) + 10 <= 300
    assert min(d for d, c in zip(days, r.cases, strict=True) if c.since) >= 300
    assert r.written == written


def test_new_prices_never_change_what_the_past_said():
    close = walk(500)
    g, written = hyp.make("AAA", "fall", 1, 1), f"{close.index[349]:%Y-%m-%d}"
    before = hyp.test(g, close[:350], written)
    after = hyp.test(g, close, written)
    assert before.past == after.past and before.since.n == 0 and after.since.n > 5
    assert after.running >= 0 and before.first == after.first


def test_every_further_try_raises_the_bar():
    g = hyp.make("AAA", "fall", 1.5, 1, "better", 2)
    one = hyp.test(g, planted(lift=0.006))
    assert one.past.verdict == "held"
    many = hyp.test(g, planted(lift=0.006), trials=2000)
    assert many.past.verdict == "luck" and many.past.luck == one.past.luck
    assert many.adjusted > hyp.ALPHA


def test_too_little_of_anything_is_said_and_not_judged():
    g = hyp.make("AAA", "fall", 20)
    assert hyp.test(g, walk()).past.verdict == "few"
    assert hyp.test(g, walk(40)).past.verdict == "short"
    assert hyp.test(g, walk(4)).past.verdict == "short"
    assert hyp.test(hyp.make("AAA", "fall", against="market"), walk()).past.verdict == "nomarket"
    assert hyp.test(hyp.make("AAA", "market_fall"), walk()).past.verdict == "nomarket"
    assert hyp.test(hyp.make("AAA", "volume"), walk()).past.n == 0  # no volumes stored


def test_against_the_market_takes_the_market_out():
    market = walk(seed=8)
    r = hyp.test(hyp.make("AAA", "fall", 1, against="market"), market * 2, market=market)
    assert r.past.n > 8 and abs(r.past.mean) < 1e-9


# ── writing guesses down ──────────────────────────────────────────────────────────────────────


def test_a_guess_is_kept_tested_and_counted_and_keeps_its_first_date(desk):
    st, prof = desk
    g = hyp.make("AAA", "fall", 1.5, 1, "better", 2)
    guess_id, new = hypotheses.add(st, prof, g, "  It   bounces. ", "you", NOW - timedelta(days=90))
    assert new and hypotheses.tried(st, "AAA") == 1
    assert st.guess_put_away(guess_id) and not st.guess_put_away(guess_id)
    board = hypotheses.build(st, prof, NOW)
    assert board.found == [] and board.away == 1
    assert hypotheses.add(st, prof, g, "again", "ai", NOW) == (guess_id, False)
    j = hypotheses.build(st, prof, NOW).found[0]
    assert j.words == "It bounces." and j.author == "you" and j.created.startswith("2026-09-23")
    assert j.result.past.verdict == "held" and j.result.since.n > 0
    assert hypotheses.tried(st, "AAA") == 1  # the same guess twice is one try
    hypotheses.add(st, prof, hyp.make("AAA", "fall", 1.6, 1, "better", 2), now=NOW)
    assert hypotheses.tried(st, "AAA") == 2 and hypotheses.tried(st, "BBB") == 0
    looks = journal.ledger(st, datetime.now(UTC), 3650)
    assert "AAA after a guess: falls by 1.5% or more in a day, then better, 2 days" in [
        x.name for x in looks
    ]


def test_a_guess_needs_prices_and_short_words(desk):
    st, prof = desk
    with pytest.raises(ValueError, match="No prices of NEW"):
        hypotheses.add(st, prof, hyp.make("NEW", "fall"), now=NOW)
    with pytest.raises(ValueError, match="under 500"):
        hypotheses.add(st, prof, hyp.make("AAA", "fall"), "x" * 501, now=NOW)
    assert st.guesses() == [] and hypotheses.tried(st, "AAA") == 0


def test_the_text_says_what_held_what_did_not_and_what_is_too_early(desk):
    st, prof = desk
    assert hypotheses.summary(hypotheses.Board()) == "No guess written down yet."
    hypotheses.add(st, prof, hyp.make("AAA", "fall", 1.5, 1, "better", 2), now=NOW)
    hypotheses.add(st, prof, hyp.make("BBB", "fall", 20), now=NOW)
    hypotheses.add(st, prof, hyp.make("BBB", "insider_buy"), now=NOW)
    out = hypotheses.text(hypotheses.build(st, prof, NOW))
    assert "3 guesses, 1 held up in the past. None has enough cases since" in out
    assert "Held up in the past. " in out and "It never happened in the stored history" in out
    assert "Too early to say, written 2026-12-21. No finished case yet." in out
    assert "not what comes next" in out and "-0.0%" not in out


def test_words_for_a_guess_that_passes_alone_but_not_among_many(desk):
    st, prof = desk
    p = hyp.Period(300, 20, 0.02, 0.001, 15, 0.03, True, "luck")
    g = hyp.make("AAA", "fall")
    j = hypotheses.Judged(1, "", "", "you", g, hyp.Result(g, p, trials=4, adjusted=0.12))
    assert "not after counting all 4 guesses tried on AAA" in hypotheses.past_words(j)
    j.result = hyp.Result(g, p, trials=1, adjusted=0.03)
    assert "did not hold in both halves" in hypotheses.past_words(j)
    j.result = None
    assert hypotheses.past_words(j) == "No prices of AAA are stored."
    assert hypotheses.since_words(j) == ""


def test_the_morning_says_when_a_new_case_begins(desk):
    st, prof = desk
    close = st.bars_as_of("alphavantage", "BBB")["close"]
    kind = "up_days" if close.iloc[-1] > close.iloc[-2] > close.iloc[-3] else "weekday"
    n = 2 if kind == "up_days" else close.index[-1].dayofweek + 1
    guess_id, _ = hypotheses.add(st, prof, hyp.make("BBB", kind, n=n, horizon=3), now=NOW)
    said = hypotheses.just_happened(st, prof, NOW)
    assert len(said) == 1 and f"guess #{guess_id}, checked after 3 trading days" in said[0]
    assert said[0].endswith("Not a signal.")
    assert said[0] in today.build(st, prof, NOW).watch
    assert hypotheses.just_happened(st, prof, NOW + timedelta(days=9)) == []  # old prices


# ── the AI only words it ──────────────────────────────────────────────────────────────────────


def fact(sym="AAA", market="MKT"):
    return hypotheses.Fact(sym, 600, "2024-09-03", "2026-12-21", market, {"earnings": 7})


def block(*items):
    return "Sure!\n```hypotheses\n" + json.dumps(list(items)) + "\n```"


def test_what_the_ai_is_told_holds_no_price_no_position_and_no_result(desk):
    st, prof = desk
    hypotheses.add(st, prof, hyp.make("AAA", "fall", 1.5, 1, "better", 2), "secret words", now=NOW)
    facts = hypotheses.facts(st, prof, NOW)
    assert [f.symbol for f in facts] == ["AAA", "BBB"] and facts[0].market == "MKT"
    sent = ai_hyp.facts_text(facts, [hypotheses.guess_of(r).sentence for r in st.guesses()])
    assert "AAA: 600 days of prices" in sent and "falls by 1.5% or more" in sent
    last = f"{st.bars_as_of('alphavantage', 'AAA')['close'].iloc[-1]:.1f}"
    for private in ("77", "61.5", last, "secret words", "held", "luck"):
        assert private not in sent, private
    assert all(f'"{k}"' in ai_hyp.system() for k in hyp.KINDS)


def test_an_answer_is_checked_field_by_field_and_the_rest_is_dropped():
    good = {"symbol": "aaa", "event": "fall", "x": 4, "n": 1, "expect": "worse", "horizon": 3,
            "why": "Because."}  # fmt: skip
    drafts, refused = ai_hyp.read(
        block(good, good, good | {"symbol": "ZZZ"}, good | {"event": "moon"}, good | {"x": 900},
              good | {"expect": "buy"}, good | {"horizon": "soon"}, "text"), [fact()])  # fmt: skip
    assert [d.guess.sentence for d in drafts] == [
        "When AAA falls by 4% or more in a day, it does worse than usual over the next 3 days."
    ]
    assert drafts[0].words == "Because." and len(refused) == 5
    assert ai_hyp.read(block(good | {"against": "market"}), [fact(market="")])[0] == []
    assert ai_hyp.read(json.dumps(good), [fact()])[0]  # a bare object is fine too
    with pytest.raises(providers.AIError, match="expected shape"):
        ai_hyp.read("I think it will rise.", [fact()])


@pytest.fixture
def ai(monkeypatch, tmp_path):
    """A provider on this machine that answers with whatever `ai.answer` holds."""

    class Box:
        answer, status, sent = "", 200, ""

    def handler(request: httpx.Request) -> httpx.Response:
        Box.sent = request.content.decode()
        return httpx.Response(Box.status, json={"choices": [{"message": {"content": Box.answer}}]})

    monkeypatch.setenv("SOBERBULL_ASSISTANT", str(tmp_path / "assistant.json"))
    monkeypatch.setattr(providers, "TRANSPORT", httpx.MockTransport(handler))
    settings.save("ollama", "llama")
    Box.answer, Box.status, Box.sent = "", 200, ""
    return Box


@pytest.fixture
def web(desk, tmp_path, monkeypatch, vault):  # noqa: F811
    prov = OfflineProviders(tmp_path)
    prov.profile_text = CONFIG
    config = tmp_path / "config.toml"
    config.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("SOBERBULL_CONFIG", str(config))
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "s.sqlite"))
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE,
                   follow_redirects=False)  # fmt: skip
    c.get(f"/?token={TOKEN}")
    return c


def post(c, path, **data):
    return c.post(path, data={"csrf": csrf_of(c), **data}, headers=ORIGIN)


IDEA = {"symbol": "BBB", "event": "down_days", "n": 3, "expect": "better", "horizon": 5,
        "why": "People <b>overreact</b>."}  # fmt: skip


def test_your_own_words_become_a_filled_form_and_nothing_is_tested_yet(web, ai, desk):
    ai.answer = block(IDEA)
    r = post(web, "/hypotheses/draft", words="BBB bounces after red days")
    assert r.status_code == 200 and "Read as:" in r.text and "<b>overreact" not in r.text
    assert '<option value="down_days" selected>' in r.text
    assert '<option value="BBB" selected>' in r.text and 'name="author" value="ai"' in r.text
    assert "BBB bounces after red days" in ai.sent and desk[0].guesses() == []
    fields = {"symbol": "BBB", "kind": "down_days", "n": "3", "x": "", "expect": "better",
              "horizon": "5", "against": "usual", "author": "ai",
              "words": "BBB bounces after red days"}  # fmt: skip
    r = post(web, "/hypotheses/test", **fields)
    assert r.status_code == 303 and re.search(r"msg=guess-new#g-\d+$", r.headers["location"])
    page = web.get("/hypotheses").text
    assert "set up by the AI" in page and "BBB bounces after red days" in page
    r = post(web, "/hypotheses/test", **fields)
    assert "msg=guess-known" in r.headers["location"]


def test_a_guess_that_cannot_be_tested_or_an_ai_that_fails_is_said_and_words_are_kept(web, ai):
    ai.answer = block({"cannot": "It needs <i>earnings</i> estimates."})
    r = post(web, "/hypotheses/draft", words="It beats estimates")
    assert "Not testable like this: It needs &lt;i&gt;earnings" in r.text
    assert "It beats estimates</textarea>" in r.text
    ai.answer = "no idea"
    r = post(web, "/hypotheses/draft", words="Hm")
    assert r.status_code == 502 and "did not have the expected shape" in r.text
    ai.status = 500
    r = post(web, "/hypotheses/suggest")
    assert r.status_code == 502 and "The AI could not answer" in r.text


def test_ideas_can_be_picked_or_tested_at_once_and_each_one_counts(web, ai, desk):
    st, _ = desk
    ai.answer = block(IDEA, IDEA | {"n": 4}, IDEA | {"event": "buy_now"})
    r = post(web, "/hypotheses/suggest")
    assert "The AI proposes" in r.text and r.text.count('name="pick"') == 2
    assert st.guesses() == []
    picks = re.findall(r'name="pick" value="([^"]*)"', r.text)
    import html

    r = post(web, "/hypotheses/test", pick=[html.unescape(picks[1])])
    assert r.status_code == 303
    assert [(g["n"], g["author"], g["words"]) for g in st.guesses()] == [
        (4, "idea", "People <b>overreact</b>.")
    ]
    assert "<b>overreact" not in web.get("/hypotheses").text
    r = post(web, "/hypotheses/suggest", run="1")
    assert r.status_code == 303 and len(st.guesses()) == 2 and hypotheses.tried(st, "BBB") == 2
    r = post(web, "/hypotheses/suggest")  # both were tested, so nothing new is left
    assert "could not answer" in r.text


def test_a_changed_proposal_is_checked_like_any_other_input(web, desk):
    bad = json.dumps(
        {"symbol": "BBB", "kind": "fall", "x": "999", "horizon": 5, "expect": "better"}
    )
    for pick in (bad, "[]", "{", "[1]", '{"symbol": "../x"}'):
        r = post(web, "/hypotheses/test", pick=pick)
        assert r.status_code == 400 and "could not be read" in r.text, pick
    r = post(web, "/hypotheses/test", symbol="BBB", kind="fall", x="999", expect="better",
             horizon="5")  # fmt: skip
    assert r.status_code == 400 and "from 0.5 to 50" in r.text and 'value="999"' in r.text
    assert desk[0].guesses() == []
    r = web.post("/hypotheses/test", data={"symbol": "BBB"}, headers=ORIGIN)  # no form token
    assert r.status_code in (400, 403) and desk[0].guesses() == []


def test_without_an_ai_the_form_still_works_and_says_what_is_missing(web, monkeypatch, tmp_path):
    monkeypatch.setenv("SOBERBULL_ASSISTANT", str(tmp_path / "none.json"))
    page = web.get("/hypotheses?symbol=bbb").text
    assert "This needs an AI provider" in page and "No guess written down yet." in page
    assert '<option value="BBB" selected>' in page and "<button disabled>Turn it" in page
    assert post(web, "/hypotheses/draft", words="x").status_code == 400
    assert post(web, "/hypotheses/suggest").status_code == 400
    settings.save("deepseek", "deepseek-chat")
    assert "No key is stored for" in web.get("/hypotheses").text


def test_without_prices_the_page_names_the_one_next_step(tmp_path, monkeypatch, vault):  # noqa: F811
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE)
    c.get(f"/?token={TOKEN}")
    page = c.get("/hypotheses").text
    assert "none are stored yet" in page and "A new guess" not in page


# ── the page, the picture and the other ways in ───────────────────────────────────────────────


def test_the_demo_shows_guesses_and_keeps_the_ai_switched_off(client):  # noqa: F811
    page = client.get("/hypotheses").text
    assert page.count('<article class="tdcell idea" id="g-') == 3
    assert "asking an AI is switched off" in page and "How a guess is tested" in page
    assert "/hypotheses?symbol=ACMEX" in client.get("/s/ACMEX").text
    r = post(client, "/hypotheses/away", id="1")
    assert r.status_code == 303
    page = client.get("/hypotheses").text
    assert 'id="g-1"' not in page and "1 put away; they still count as tries." in page


def test_each_case_is_a_bar_and_the_line_parts_before_from_after():
    g = hyp.make("AAA", "fall", expect="worse")
    cases = [hyp.Case("2026-01-05", 0.02, 0.01, False), hyp.Case("2026-02-05", -0.03, -0.04, False),
             hyp.Case("2026-03-05", -0.01, -0.02, True)]  # fmt: skip
    j = hypotheses.Judged(
        3, "2026-02-20T00:00:00", "<b>w</b>", "you", g, hyp.Result(g, cases=cases)
    )
    svg = chart_html(j)
    assert re.findall(r'<rect class="([^"]+)"', svg) == ["no", "yes", "yes new"]
    assert "3 cases, 2 went as expected, 1 since it was written" in svg
    bars = [float(x) for x in re.findall(r'<rect class="[^"]+" x="([\d.]+)"', svg)]
    mark = float(re.search(r'class="mark" x1="([\d.]+)"', svg)[1])
    assert bars[1] < mark < bars[2]
    assert "<b>w</b>" not in card_html(j, "")
    j.result.cases = []
    assert chart_html(j) == ""


def test_the_command_line_writes_lists_and_puts_away(web, ai, capsys, desk):
    assert cli.main(["hypotheses", "--events"]) == 0 and '"down_days"' in capsys.readouterr().out
    assert cli.main(["hypotheses", "--add", "BBB", "down_days", "--n", "3"]) == 0
    out = capsys.readouterr().out
    assert "When BBB falls 3 days in a row" in out and "1 guess, " in out
    ai.answer = block(IDEA | {"n": 5})
    assert cli.main(["hypotheses", "--suggest"]) == 0
    assert "Nothing was tested" in capsys.readouterr().out and len(desk[0].guesses()) == 1
    assert cli.main(["hypotheses", "--say", "red days", "--test"]) == 0
    assert "Read as: When BBB falls 5 days in a row" in capsys.readouterr().out
    assert len(desk[0].guesses()) == 2
    assert (
        cli.main(["hypotheses", "--away", "1"]) == 0
        and cli.main(["hypotheses", "--away", "1"]) == 1
    )
    ai.answer = "?"
    assert cli.main(["hypotheses", "--suggest"]) == 1


def test_a_test_over_mcp_counts_as_a_try_but_is_not_written_down(desk):
    st, prof = desk
    g = hyp.make("BBB", "down_days", n=3)
    first = hypotheses.try_once(st, prof, g, NOW)
    hypotheses.try_once(st, prof, g, NOW)
    second = hypotheses.try_once(st, prof, hyp.make("BBB", "down_days", n=4), NOW)
    assert first.result.trials == 1 and second.result.trials == 2 and st.guesses() == []
    assert "written" not in "\n".join(hypotheses.lines(second))
