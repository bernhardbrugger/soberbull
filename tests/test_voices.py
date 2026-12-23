"""Voices: read from the real shape of the published file, measured only from the day the public
could know, and shown with every state. All people, quotes and trades here are invented."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import pytest

from soberbull import cli, collector, profile, today, voices
from soberbull.connectors import ConnectorError
from soberbull.connectors import voices as conn
from soberbull.connectors.voices import CapitolStreetBets, Voice
from soberbull.dashboard import voices_view as view
from soberbull.dashboard.today_view import page_body

from .test_demo import client, demo_env, folder  # noqa: F401
from .test_hypotheses import CONFIG, desk, frame, post, vault, web  # noqa: F401

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)

FILING = {"bioguide_id": "X000001", "name": "Pat <b>Placeholder</b>", "chamber": "House",
          "party": "None", "state": "XX", "side": "sell", "symbol": "AAA", "asset_name": "Aaa Inc",
          "amount": "$1K–$15K", "transaction_date": "2026-10-20", "filed_date": "2026-11-20",
          "lag_days": 31, "late": False}  # fmt: skip


def voice(day="2026-11-20", **changes) -> Voice:
    raw = {"source": "a-show", "id": day, "symbol": "AAA", "who": "Nora", "place": "Show",
           "lean": "up", "day": day, **changes}  # fmt: skip
    return Voice(**raw)


@pytest.fixture
def wire(monkeypatch):
    """Answers instead of the network; `wire.seen` holds what was asked."""

    class Box:
        seen: list = []
        answer: object = None

    def fake(url, params=None, headers=None, **kw):
        Box.seen.append((url, params, headers))
        if isinstance(Box.answer, Exception):
            raise Box.answer
        return Box.answer(params) if callable(Box.answer) else Box.answer

    Box.seen, Box.answer = [], None
    monkeypatch.setattr(conn, "get_json", fake)
    return Box


# ── the source ───────────────────────────────────────────────────────────────────────────


def test_a_disclosure_counts_from_the_day_it_was_filed(wire):
    odd = [FILING | {"side": "exchange"}, FILING | {"symbol": "no ticker"}, "junk"]
    wire.answer = {"sample": False, "filings": [FILING, FILING, *odd]}
    (v,) = CapitolStreetBets().voices()
    assert (v.day, v.acted, v.lean) == ("2026-11-20", "2026-10-20", "down")
    assert v.weight == "$1K–$15K"
    assert v.place == "House, XX" and v.url.endswith("#/member/X000001")
    assert CapitolStreetBets().voices() == [v] and len(wire.seen) == 1  # the second from the cache


def test_a_report_filed_before_its_own_trade_counts_from_the_trade():
    typo = FILING | {"filed_date": "2026-10-27", "transaction_date": "2026-10-28"}
    (v,) = conn.parse_league({"sample": False, "filings": [typo]})
    assert v.day == v.acted == "2026-10-28"


@pytest.mark.parametrize("body", [{"sample": True, "filings": [FILING]}, {"filings": [FILING]}])
def test_the_invented_sample_league_is_refused(wire, body):
    wire.answer = body
    with pytest.raises(ConnectorError, match="sample league"):
        CapitolStreetBets().voices()


@pytest.mark.parametrize("body", [[], {}, {"sample": False, "filings": 3}])
def test_another_shape_is_an_error_not_an_empty_list(wire, body):
    wire.answer = body
    with pytest.raises(ConnectorError, match="filings"):
        CapitolStreetBets().voices()


def test_a_repository_that_is_none_is_refused():
    with pytest.raises(ConnectorError, match="not a repository"):
        CapitolStreetBets(repo="../../etc")


# ── the profile, the store and the collection ─────────────────────────────────────────────────


def test_the_profile_takes_known_sources_only(tmp_path):
    got = profile.parse('[collect]\nvoices = ["capitol-street-bets", "capitol-street-bets"]\n')
    assert got.collect.voices == ("capitol-street-bets",)
    for bad in ('voices = ["cnbc"]', 'voices = "capitol-street-bets"', "voices = [1]"):
        with pytest.raises(profile.ProfileError, match="collect.voices"):
            profile.parse(f"[collect]\n{bad}\n")
    path = tmp_path / "c.toml"
    path.write_text(CONFIG, encoding="utf-8")
    profile.set_voice("capitol-street-bets", True, path)
    assert profile.load(path).collect.voices == ("capitol-street-bets",)
    profile.set_voice("capitol-street-bets", False, path)
    assert profile.load(path).collect.voices == ()
    assert "AAA = { shares = 77" in path.read_text(encoding="utf-8")
    with pytest.raises(profile.ProfileError):
        profile.set_voice("cnbc", True, path)


def test_a_known_voice_is_refreshed_but_never_moves_to_another_day(desk):  # noqa: F811
    st, _ = desk
    assert st.save_voices([voice(id="1")]) == 1
    assert st.save_voices([voice(id="1", day="2026-01-01", lean="down", against="New.")]) == 0
    (row,) = st.voices()
    assert (row["day"], row["lean"], row["against"]) == ("2026-11-20", "up", "New.")
    assert st.voices("BBB") == []


def test_a_collection_asks_only_what_is_switched_on(desk):  # noqa: F811
    st, prof = desk
    assert not [t for t in collector.plan(prof, what=("voices",)) if t.kind == "voices"]
    prof = profile.parse(CONFIG + '[collect]\nvoices = ["capitol-street-bets"]\n')
    (t,) = collector.plan(prof, what=("voices",))
    assert (t.kind, t.source) == ("voices", "capitol-street-bets")


# ── the measure ───────────────────────────────────────────────────────────────────────────────


def test_a_call_starts_at_the_first_close_after_everyone_could_know(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([voice("2026-11-20")])  # a Friday
    (stock,) = voices.build(st, prof, NOW).stocks
    (call,) = stock.calls
    own, market = (st.bars_as_of("alphavantage", s)["close"] for s in ("AAA", "MKT"))
    days = own.index[own.index > pd.Timestamp("2026-11-21")]
    first, last = days[0], days[voices.HORIZON]
    want = own[last] / own[first] - market[last] / market[first]
    assert call.move == pytest.approx(want) and call.gone == voices.HORIZON
    assert call.right is bool(want > 0) and stock.held


def test_new_open_and_unmeasurable_calls_are_not_scored(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([voice("2026-12-21"), voice("2026-12-10", id="b"),
                    voice("2026-11-20", id="c", lean="none")])  # fmt: skip
    v = voices.build(st, prof, NOW)
    new, running, neutral = v.stocks[0].calls
    assert voices.since_words(new) == "too new to measure" and new.right is None
    assert 0 < running.gone < voices.HORIZON and running.right is None
    assert neutral.done and neutral.right is None
    (record,) = v.records
    assert (record.done, record.running) == (0, 2)
    assert "none is 20 trading days old yet" in voices.record_words(record)


def test_ten_trades_of_one_report_are_one_decision(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([
        voice(id=str(n), source="capitol-street-bets", lean="down", place="House, XX",
              weight=f"${n}K") for n in range(10)
    ])  # fmt: skip
    v = voices.build(st, prof, NOW)
    assert len(v.stocks[0].calls) == 1 and v.records[0].done == 1
    assert v.records[0].name == "Congress, sales"
    assert voices.stock_words(v.stocks[0]) == "1 sold"


def test_a_record_needs_enough_calls_and_must_beat_a_coin():
    words = voices.record_words
    assert "Too early" in words(voices.Record("a", 19, 19, 0))
    assert "no better than a coin" in words(voices.Record("a", 20, 12, 0))
    assert "more than a coin" in words(voices.Record("a", 20, 16, 0))
    assert "no better" in words(voices.Record("a", 20, 15, 0, tries=5))  # one of five shown
    assert "no better" in words(voices.Record("a", 20, 2, 0))


def test_names_need_two_people_and_yours_are_left_out(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([
        voice(id="1", symbol="ZZZ"), voice(id="2", symbol="ZZZ", who="Theo", lean="down"),
        voice(id="3", symbol="YYY"), voice(id="4", symbol="YYY"),
        voice(id="5", symbol="XXX", day="2026-01-05"),
        voice(id="6", symbol="XXX", day="2026-01-05", who="Theo"), voice(id="7"),
    ])  # fmt: skip
    (name,) = voices.build(st, prof, NOW).names
    assert name.symbol == "ZZZ" and voices.name_words(name) == (
        "1 bought or like it, 1 sold or doubt it"
    )


def test_a_symbol_without_prices_says_so(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([voice(symbol="ZZZ")])
    v = voices.build(st, prof, NOW, "zzz")
    assert voices.since_words(v.stocks[0].calls[0]) == "no prices stored to measure it"
    assert v.records == []


# ── in words ──────────────────────────────────────────────────────────────────────────────────


def test_the_text_names_the_next_step_when_there_is_nothing(desk):  # noqa: F811
    st, prof = desk
    assert "No source is switched on" in voices.text(voices.build(st, prof, NOW))
    on = profile.parse(CONFIG + '[collect]\nvoices = ["capitol-street-bets"]\n')
    assert "Nothing from Capitol Street Bets is stored yet" in voices.text(
        voices.build(st, on, NOW)
    )
    st.save_voices([voice(symbol="ZZZ")])
    assert "Nobody spoke about or traded your stocks" in voices.text(voices.build(st, on, NOW))
    assert "traded BBB" in voices.text(voices.build(st, on, NOW, "BBB"), "bbb")


def test_the_text_holds_the_quote_the_doubt_and_the_record(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([voice(text="It will grow.", against="Too dear.", weight="position")])
    out = voices.text(voices.build(st, prof, NOW))
    for part in ("AAA: 1 expects a rise", '"It will grow."', "Against it: Too dear.",
                 "Show: ", "Too early", "not advice"):  # fmt: skip
        assert part in out
    t = today.build(st, prof, NOW)
    assert "Others on your stocks" in today.text(t)
    assert "Others on your stocks" in page_body(t, lambda text, kind="": text, NOW)


def test_the_command_reads_the_store(desk, tmp_path, monkeypatch, capsys):  # noqa: F811
    st, _ = desk
    st.save_voices([voice()])
    config = tmp_path / "c.toml"
    config.write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("SOBERBULL_CONFIG", str(config))
    assert cli.main(["voices", "aaa", "--store", str(tmp_path / "s.sqlite")]) == 0
    assert "AAA: " in capsys.readouterr().out


# ── the pages ─────────────────────────────────────────────────────────────────────────────────


def test_the_page_offers_what_can_be_switched_on(web):  # noqa: F811
    html = web.get("/voices").text
    assert "Switch on a source" in html and 'value="capitol-street-bets"' in html


def test_switching_on_writes_the_profile_and_reads_once(web, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(collector, "collect_now", lambda prov, what: asked.append(what))
    r = post(web, "/voices/switch", source="capitol-street-bets", on="1")
    assert r.headers["location"] == "/voices?msg=voice-on"
    web.app.state.collect_thread.join(5)
    assert asked == [("voices",)]
    assert profile.load().collect.voices == ("capitol-street-bets",)
    r = post(web, "/voices/switch", source="capitol-street-bets", on="")
    assert r.headers["location"] == "/voices?msg=voice-off" and len(asked) == 1
    assert profile.load().collect.voices == ()


def test_a_running_collection_is_not_doubled_and_nonsense_is_refused(web, monkeypatch):  # noqa: F811
    monkeypatch.setattr(collector, "is_running", lambda *a, **k: True)
    r = post(web, "/voices/switch", source="capitol-street-bets", on="1")
    assert r.headers["location"] == "/voices?msg=voice-later"
    assert post(web, "/voices/switch", source="cnbc", on="1").status_code == 400


def test_foreign_text_is_escaped_everywhere(desk):  # noqa: F811
    st, prof = desk
    st.save_voices([voice(place="<img src=x>", text="<script>quote</script>", title="<i>one</i>")])
    st.save_voices(conn.parse_league({"sample": False, "filings": [FILING]}))
    v = voices.build(st, prof, NOW)
    html = view.stock_html(v.stocks[0]) + view.records_html(v.records) + view.today_html(v)
    assert not any(tag in html for tag in ("<script", "<img", "<i>one", "<b>Placeholder"))
    assert "&lt;script&gt;quote" in html


def test_the_demo_shows_voices_and_switches_nothing(client):  # noqa: F811
    html = client.get("/voices").text
    for part in (
        "Have they been right?",
        "Not on your lists",
        "Pat Placeholder",
        "Congress, sales",
    ):
        assert part in html
    assert "Voices, 90 days" in client.get("/s/ACMEX").text
    assert "Others on your stocks" in client.get("/today").text
    r = post(client, "/voices/switch", source="capitol-street-bets", on="")
    assert r.headers["location"] == "/voices?msg=demo-off"


def test_the_glossary_links_to_the_reading_list(client):  # noqa: F811
    assert "awesome-ai-trading#pitfalls-backtests-that-lie" in client.get("/glossary").text
