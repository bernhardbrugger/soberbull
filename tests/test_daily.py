"""Daily questions: a yes or no about the next close, kept as given and settled by stored prices."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import pytest

from soberbull import basket, cli, daily
from soberbull.profile import parse
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
PROFILE = parse(
    "[defaults]\nprovider = 'alphavantage'\n[watchlists]\nw = ['MU', 'NVDA']\n"
    "[portfolio.positions]\nAMD = { shares = 3 }\nMU = { shares = 2 }\n"
)


def put(store: Store, symbol: str, closes: list[float], end: str = "2026-12-01") -> None:
    index = pd.date_range(end=pd.Timestamp(end), periods=len(closes), freq="D")
    frame = pd.DataFrame(
        {"open": closes, "high": closes, "low": closes, "close": closes, "volume": 1.0},
        index=index,
    )
    store.save_bars("alphavantage", symbol, frame)


@pytest.fixture
def store(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    put(st, "MU", [100.0, 101.0, 102.0, 103.0])  # last close 2026-12-01
    put(st, "AMD", [50.0, 51.0, 52.0], end="2026-11-20")  # twelve days old
    yield st
    st.close()


# ── the question ─────────────────────────────────────────────────────────────────────────────


def test_what_gets_a_question_is_what_you_hold_then_what_you_watch():
    assert daily.symbols_of(PROFILE) == ["AMD", "MU", "NVDA"]
    many = parse("[watchlists]\nw = [" + ", ".join(f"'S{i}'" for i in range(40)) + "]\n")
    assert len(daily.symbols_of(many)) == daily.MAX_SYMBOLS


def test_a_question_is_open_only_against_a_fresh_close_and_says_why_not_otherwise(store):
    qs = {q.symbol: q for q in daily.questions(store, PROFILE, NOW)}
    assert qs["MU"].open and qs["MU"].day == "2026-12-01" and qs["MU"].close == 103.0
    assert "12 days old: collect first" in qs["AMD"].reason and not qs["AMD"].open
    assert qs["NVDA"].reason == "no prices stored yet"


def test_an_answer_is_kept_once_and_the_reasons_it_is_refused_are_plain(store):
    kept = daily.answer(store, PROFILE, "mu", "yes", NOW)
    assert kept.symbol == "MU" and kept.answered == "yes" and kept.day == "2026-12-01"
    assert daily.questions(store, PROFILE, NOW)[1].answered == "yes"
    with pytest.raises(ValueError, match="already answered YES for 2026-12-01"):
        daily.answer(store, PROFILE, "MU", "no", NOW)  # an answer is never replaced
    with pytest.raises(ValueError, match="Answer yes or no"):
        daily.answer(store, PROFILE, "MU", "maybe", NOW)
    with pytest.raises(ValueError, match="not in your portfolio"):
        daily.answer(store, PROFILE, "TSLA", "yes", NOW)
    with pytest.raises(ValueError, match="collect first"):
        daily.answer(store, PROFILE, "AMD", "yes", NOW)
    with pytest.raises(ValueError, match="no prices stored yet"):
        daily.answer(store, PROFILE, "NVDA", "no", NOW)
    assert len(store.daily_for()) == 1


# ── settled by the prices ────────────────────────────────────────────────────────────────────


def test_an_answer_is_settled_by_the_first_close_after_its_day(store):
    store.daily_add("MU", "2026-11-28", 100.0, "yes")  # next close 101: up
    store.daily_add("MU", "2026-11-29", 101.0, "no")  # next close 102: up, so No is wrong
    store.daily_add("MU", "2026-12-01", 103.0, "yes")  # nothing after it yet
    by_day = {c.asked_day: c for c in daily.calls(store, PROFILE, NOW)}
    first, second, third = by_day["2026-11-28"], by_day["2026-11-29"], by_day["2026-12-01"]
    assert first.hit and first.next_day == "2026-11-29" and first.change == pytest.approx(0.01)
    assert second.hit is False and second.went_up
    assert third.hit is None and not third.settled and third.change is None
    s = daily.score(list(by_day.values()))
    assert (s.settled, s.hits, s.open, s.up_share) == (2, 1, 1, 1.0)


def test_a_flat_close_counts_as_not_higher(tmp_path):
    st = Store(tmp_path / "f.sqlite")
    put(st, "MU", [100.0, 100.0, 100.0])
    st.daily_add("MU", "2026-11-30", 100.0, "no")
    st.daily_add("MU", "2026-11-29", 100.0, "yes")
    done = {c.asked_day: c for c in daily.calls(st, PROFILE, NOW)}
    assert done["2026-11-30"].hit and done["2026-11-29"].hit is False
    st.close()


def test_the_binomial_chance_is_exact():
    assert daily.binomial_two_sided(10, 20) == 1.0  # exactly half: nothing to see
    assert daily.binomial_two_sided(20, 20) == pytest.approx(2 / 2**20)
    assert daily.binomial_two_sided(15, 20) == pytest.approx(0.0414, abs=1e-4)
    assert daily.binomial_two_sided(5, 20) == daily.binomial_two_sided(15, 20)  # both tails


def make_calls(hits: int, n: int) -> list[daily.Call]:
    return [
        daily.Call(i, "MU", f"d{i}", 100.0, "yes", "n", 101.0 if i < hits else 99.0)
        for i in range(n)
    ]


def test_the_score_is_put_next_to_what_luck_gives_and_says_when_it_is_too_early():
    assert daily.score_words(daily.score([])) == [
        "Nothing settled yet: an answer is settled by the next close that is stored."
    ]
    few = " ".join(daily.score_words(daily.score(make_calls(7, 10))))
    assert "7 of 10 settled answers were right (70%)" in few
    assert "Saying Yes every time would have scored 70%" in few and "No every time 30%" in few
    assert "Too few answers to say anything" in few and "runs of" not in few
    enough = " ".join(daily.score_words(daily.score(make_calls(15, 20))))
    assert "in 4% of runs of 20 answers" in enough and "not a forecast" in enough
    assert "Too few" not in enough


# ── the same in every place ──────────────────────────────────────────────────────────────────


def test_the_text_lists_questions_answers_and_the_score(store):
    store.daily_add("MU", "2026-11-28", 100.0, "yes")
    daily.answer(store, PROFILE, "MU", "no", NOW)
    out = daily.daily_text(store, PROFILE, NOW)
    assert "AMD      not asked: its last close is 12 days old" in out
    assert "MU       NO  kept for 2026-12-01" in out and "NVDA     not asked: no prices" in out
    assert "2026-11-28 MU       YES right (+1.0% on 2026-11-29)" in out
    assert "2026-12-01 MU       NO  waiting" in out and "not a forecast and not advice" in out


def test_the_basket_lists_the_answers_with_how_they_turned_out(store):
    store.daily_add("MU", "2026-11-28", 100.0, "yes")
    daily.answer(store, PROFILE, "MU", "no", NOW)
    texts = [e.text for e in basket.timeline(store, "MU", NOW, prof=PROFILE) if e.kind == "guess"]
    assert texts == [
        "You said NO against the close of 103.00; waiting for the next close.",
        "You said YES against the close of 100.00: right, it closed 101.00 on 2026-11-29 (+1.0%).",
    ]
    assert not [e for e in basket.timeline(store, "MU", NOW) if e.kind == "guess"]  # no profile


def test_the_command_line_lists_answers_and_refuses_politely(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text("[watchlists]\nw = ['MU']\n[defaults]\nprovider = 'alphavantage'\n")
    path = str(tmp_path / "s.sqlite")
    base = ["--config", str(cfg)]
    assert cli.main([*base, "daily", "--store", path]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out
    st = Store(path)
    put(
        st,
        "MU",
        [100.0, 101.0],
        end=(datetime.now(UTC) - pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
    )
    st.close()
    assert cli.main([*base, "daily", "--store", path]) == 0
    assert "open: close 101.00" in capsys.readouterr().out
    assert cli.main([*base, "daily", "mu", "--store", path]) == 2
    assert "Say yes or no" in capsys.readouterr().out
    assert cli.main([*base, "daily", "mu", "yes", "--store", path]) == 0
    assert "Kept: MU YES" in capsys.readouterr().out
    assert cli.main([*base, "daily", "MU", "no", "--store", path]) == 2
    assert "already answered YES" in capsys.readouterr().out


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def test_the_page_asks_a_question_per_stock_and_keeps_the_answer(client):  # noqa: F811
    page = client.get("/daily").text
    assert "<h1>Daily questions</h1>" in page and 'id="q-ACMEX"' in page
    assert page.count('name="answer" value="yes"') >= 3 and "How often you were right" in page
    assert "not a forecast from the program" in page and "<script" not in page.lower()
    token = csrf_of(client)
    r = client.post("/daily/answer", data={"csrf": token, "symbol": "acmex", "answer": "yes"},
                    headers=ORIGIN)  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/daily?msg=daily-kept#q-ACMEX"
    kept = client.get(r.headers["location"]).text
    assert "Answer kept." in kept and "You said <b>YES</b> against the close of" in kept
    assert "your answer, still waiting" in kept  # the mark on the chart, grey until settled
    assert "waiting" in kept and "<h2>History</h2>" in kept
    again = client.post("/daily/answer", data={"csrf": token, "symbol": "ACMEX", "answer": "no"},
                        headers=ORIGIN)  # fmt: skip
    assert again.status_code == 400 and "already answered YES" in again.text


def test_a_bad_answer_a_stranger_and_a_missing_token_are_refused(client):  # noqa: F811
    token = csrf_of(client)
    for symbol, choice, words in (
        ("ACMEX", "maybe", "Answer yes or no"),
        ("TSLA", "yes", "not in your portfolio"),
    ):
        r = client.post("/daily/answer", data={"csrf": token, "symbol": symbol, "answer": choice},
                        headers=ORIGIN)  # fmt: skip
        assert r.status_code == 400 and words in r.text
    no_token = client.post(
        "/daily/answer", data={"symbol": "ACMEX", "answer": "yes"}, headers=ORIGIN
    )
    assert no_token.status_code == 403


def test_settled_answers_are_marked_on_the_chart_and_scored(client, folder):  # noqa: F811
    st = Store(folder / "store.sqlite")
    last = st.bars_as_of("alphavantage", "ACMEX").iloc[-12:]  # calendar days before the end
    for day, row in list(last.iterrows())[:-1]:
        st.daily_add(
            "ACMEX", f"{day:%Y-%m-%d}", float(row["close"]), "yes", f"{day:%Y-%m-%d}T12:00:00"
        )
    st.close()
    page = client.get("/daily").text
    assert "right</span>" in page or "wrong</span>" in page
    assert "settled answers were right" in page and "Too few answers to say anything" in page
    assert "your answer was right" in page or "your answer was wrong" in page
    assert "ACMEX with your answers" in page and "<h2>History</h2>" in page


def test_the_portfolio_mentions_the_questions_and_the_basket_lists_the_answer(client):  # noqa: F811
    assert "Daily questions: " in client.get("/portfolio").text
    assert "open" in client.get("/portfolio").text.split("Daily questions: ")[1][:20]
    token = csrf_of(client)
    client.post(
        "/daily/answer", data={"csrf": token, "symbol": "ACMEX", "answer": "no"}, headers=ORIGIN
    )
    basket_page = client.get("/s/ACMEX/basket").text
    assert "Your daily answer" in basket_page and "You said NO against the close of" in basket_page
    assert 'href="/daily"' in client.get("/portfolio").text


def test_without_stocks_or_prices_the_page_says_how_to_start(tmp_path, monkeypatch, vault):  # noqa: F811
    from starlette.testclient import TestClient

    from soberbull.dashboard import create_app

    from .test_dashboard import BASE, TOKEN, OfflineProviders

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "none.sqlite"))
    prov = OfflineProviders(tmp_path)
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    assert "Nothing collected yet" in c.get("/daily").text  # MU is watched, but no store
    answer = c.post("/daily/answer", data={"csrf": csrf_of(c), "symbol": "MU", "answer": "yes"},
                    headers=ORIGIN)  # fmt: skip
    assert answer.status_code == 400 and "Nothing collected yet" in answer.text
    prov.profile_text = "store = false\n"
    assert "No stocks yet" in c.get("/daily").text
