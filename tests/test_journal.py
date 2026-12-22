from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from soberbull import cli, commands, journal, morning
from soberbull.connectors.base import InsiderTrade
from soberbull.store import Store

from .test_event_study import INDEX, LATE, PROFILE, PROFILE_TEXT, SPACED, prices, seeded

THESIS_DAY = 300  # the thesis is written on this bar; what comes later is "since"


def at(i: int) -> datetime:
    return INDEX[i].to_pydatetime().replace(hour=12, tzinfo=UTC)


def sale(k: int, owner: str, filed: int, planned: bool = False) -> InsiderTrade:
    return InsiderTrade(
        f"0000000000-26-0009{k:02d}", "MU", owner, "CEO", "S",
        f"{INDEX[filed - 2]:%Y-%m-%d}", f"{INDEX[filed]:%Y-%m-%d}", 50, 80.0, 4000.0,
        False, planned, 900, "",
    )  # fmt: skip


@pytest.fixture
def desk(tmp_path):
    """A stock that beats its benchmark after the thesis day, with nothing else stored."""
    store = seeded(tmp_path, events_at=[320, 340, 360, 380], jump=0.03, filings=False)
    yield store
    store.close()


def last_close(store) -> float:
    close, _, _ = morning.symbol_closes(store, PROFILE, "MU", LATE)
    return float(close.iloc[-1])


def write(store, rules=(), text="Memory prices turn up", **kw) -> int:
    return journal.write_thesis(store, "mu", text, rules=list(rules), now=at(THESIS_DAY), **kw)


# ── rules ──────────────────────────────────────────────────────────────────────


def test_rules_are_parsed_into_plain_words():
    assert journal.parse_rule("below:80") == ("below", "80", "closes at or below 80")
    assert journal.parse_rule("ABOVE:120.5")[2] == "closes at or above 120.5"
    assert journal.parse_rule("loss:20", 100.0)[2].startswith("closes 20% or more under")
    assert journal.parse_rule("insider-sales:2")[1] == "2"
    assert journal.parse_rule("filing: 8-K")[1:] == ("8-K", "a filing with '8-K' in its title")


@pytest.mark.parametrize(
    "bad, why",
    [
        ("below", "KIND:VALUE"),
        ("below:abc", "not a number"),
        ("below:-5", "above zero"),
        ("below:nan", "above zero"),
        ("loss:20", "entry price"),
        ("insider-sales:0", "between 1 and 20"),
        ("insider-sales:two", "whole number"),
        ("filing:", "KIND:VALUE"),
        ("filing:" + "x" * 61, "60 characters"),
        ("momentum:3", "unknown kind"),
    ],
)
def test_bad_rules_say_what_to_write_instead(bad, why):
    with pytest.raises(ValueError, match=why):
        journal.parse_rule(bad)


def test_a_thesis_is_validated_before_it_is_stored(desk):
    for kwargs, why in [
        ({"text": "  "}, "empty"),
        ({"text": "x" * 2001}, "longer than"),
        ({"text": "bad\x1b[31m"}, "control characters"),
        ({"review_by": "next week"}, "2027-02-01"),
        ({"entry_price": -3.0}, "above zero"),
        ({"rules": ["below:1"] * 9}, "At most 8"),
        ({"rules": ["loss:10"]}, "entry price"),
    ]:
        with pytest.raises(ValueError, match=why):
            write(desk, **kwargs)
    assert desk.theses() == []  # nothing half-written
    with pytest.raises(ValueError):
        journal.write_thesis(desk, "not a symbol!", "why")


# ── tripwires, evidence since the thesis, no hindsight ─────────────────────────────


def test_price_tripwires_fire_on_the_last_close(desk):
    last = last_close(desk)
    tid = write(
        desk,
        [f"below:{last * 1.01:.2f}", f"below:{last * 0.5:.2f}", f"above:{last * 0.9:.2f}"],
        entry_price=last * 1.5,
    )
    (v,) = journal.views(desk, PROFILE, LATE)
    assert v.id == tid and [r.fired for r in v.rules] == [True, False, True]
    assert "last close" in v.rules[0].detail and v.symbol == "MU"
    loss = write(desk, ["loss:20"], entry_price=last * 1.5)  # the line is 1.2 x last: fired
    calm = write(desk, ["loss:20"], entry_price=last * 0.9)
    by_id = {x.id: x for x in journal.views(desk, PROFILE, LATE)}
    assert by_id[loss].rules[0].fired is True and by_id[calm].rules[0].fired is False
    assert "line at" in by_id[loss].rules[0].detail


def test_since_the_thesis_the_stock_is_measured_against_its_benchmark(tmp_path):
    import pandas as pd

    market = np.full(400, 0.0004)  # no randomness: the answer can be worked out by hand
    stock = market.copy()
    for i in (320, 340, 360, 380):
        stock[i - 1] += 0.03
    store = Store(tmp_path / "clean.sqlite")
    for sym, px in (("MU", prices(stock)), ("SMH", prices(market))):
        bars = pd.DataFrame(
            {"open": px, "high": px, "low": px, "close": px, "volume": 1000.0}, index=px.index
        )
        store.save_bars("alphavantage", sym, bars)
    write(store)
    (v,) = journal.views(store, PROFILE, LATE)
    assert v.bench_name == "SMH"
    assert v.change == pytest.approx(1.0004**96 * 1.0304**4 - 1, rel=1e-6)  # jumps add to drift
    assert v.bench_change == pytest.approx(1.0004**100 - 1, rel=1e-6)
    assert v.excess == pytest.approx(v.change - v.bench_change)
    text = journal.thesis_text(store, PROFILE, LATE, "1")
    assert f"beyond the benchmark {v.excess * 100:+.1f} points" in text and v.excess > 0.13
    assert "(your words)" in text
    assert "look again, not sell" in journal.theses_text(store, PROFILE, LATE)
    store.close()


def test_a_stale_store_never_pretends_to_know_what_happened_since(desk):
    """The data end on bar 400. A thesis written after that has no close to compare with, so it
    must not show a "since then" move or a benchmark gap (an entry price alone must not fake it)."""
    after = at(400) + timedelta(days=20)
    tid = journal.write_thesis(desk, "MU", "Written after the last bar", 72.0, now=after)
    (v,) = journal.views(desk, PROFILE, LATE)
    assert v.id == tid and not v.fresh and v.change is None and v.excess is None
    text = journal.thesis_text(desk, PROFILE, LATE, str(tid))
    assert "no close after the thesis was written yet" in text
    assert "since then" not in text and "beyond the benchmark" not in text
    desk.close_thesis(tid, 80.0, "same day", after.isoformat())  # your own fill still counts
    (c,) = journal.views(desk, PROFILE, LATE, "closed")
    assert c.change == pytest.approx(80.0 / 72.0 - 1) and c.excess is None


def test_insider_sales_count_only_what_was_filed_after_the_thesis(desk):
    write(desk, ["insider-sales:2", "insider-sales:3"])
    (v,) = journal.views(desk, PROFILE, LATE)
    assert [r.fired for r in v.rules] == [None, None]  # nothing collected: unknown, not quiet
    assert "no insider filings stored" in v.rules[0].detail
    desk.save_insiders(
        [
            sale(1, "Old Seller", 250),  # before the thesis: it was known then
            sale(2, "Ann Lee", 310),
            sale(3, "Ann Lee", 312),  # the same person twice is one decision
            sale(4, "Bo Chan", 330),
            sale(5, "Plan Pete", 335, planned=True),  # scheduled long ago: says little
        ]
    )
    (v,) = journal.views(desk, PROFILE, LATE)
    assert [r.fired for r in v.rules] == [True, False]
    assert "2 since" in v.rules[0].detail and "Ann Lee" in v.rules[0].detail
    assert "Old Seller" not in v.rules[0].detail and "Plan Pete" not in v.rules[0].detail


def test_a_filing_tripwire_ignores_filings_that_came_before(tmp_path):
    store = seeded(tmp_path, events_at=[200, 210, 320, 330], filings=True)
    write(store, ["filing:8-K", "filing:10-K"])
    (v,) = journal.views(store, PROFILE, LATE)
    assert v.rules[0].fired is True and "1 since" in v.rules[0].detail  # only the later 8-K
    assert v.rules[1].fired is False
    store.close()


def test_a_review_that_is_due_is_flagged(desk):
    write(desk, review_by="2026-01-01")
    write(desk, review_by="2099-01-01")
    flags = {v.id: v.overdue for v in journal.views(desk, PROFILE, LATE)}
    assert flags == {1: True, 2: False}
    assert any(
        "review of thesis #1 was due on 2026-01-01" in a
        for a in journal.thesis_alerts(desk, PROFILE, LATE)
    )


def test_tripwires_come_first_in_the_morning_picture(desk):
    last = last_close(desk)
    write(desk, [f"below:{last * 1.01:.2f}"])
    alerts = morning.build(desk, PROFILE, LATE).alerts
    assert alerts and alerts[0].startswith("MU: tripwire of your thesis #1 fired")
    assert morning.build(desk, PROFILE, LATE, symbols=["NVDA"]).alerts == []  # another symbol


def test_a_tripped_thesis_is_flagged_in_the_portfolio(tmp_path):
    from soberbull.profile import parse

    store = seeded(tmp_path, events_at=[320], jump=0.03, filings=False)
    prof = parse(PROFILE_TEXT + "[portfolio.positions]\nMU = { shares = 10, cost = 90 }\n")
    last = last_close(store)
    write(store, [f"below:{last * 1.01:.2f}"])
    _, flags = commands.portfolio_state(store, prof, LATE)
    assert "thesis tripwire" in flags["MU"]
    store.close()


# ── a thesis is never rewritten ────────────────────────────────────────────────────


def test_notes_and_closing_never_change_what_was_written(desk):
    tid = write(desk, text="Memory prices turn up")
    assert desk.add_thesis_note(tid, "HBM share gain confirmed", at(320).isoformat())
    assert not desk.add_thesis_note(99, "no such thesis")
    out = journal.close_thesis(desk, PROFILE, tid, None, "Beat the benchmark", LATE)
    assert "Thesis #1 closed." in out and "outcome" in out and "Fewer than 8" in out
    (row,) = desk.theses()
    assert row["text"] == "Memory prices turn up" and row["status"] == "closed"
    assert row["notes"][0]["text"] == "HBM share gain confirmed" and row["exit_price"]
    with pytest.raises(ValueError, match="already closed"):
        journal.close_thesis(desk, PROFILE, tid, None, "", LATE)
    with pytest.raises(ValueError, match="No thesis #7"):
        journal.close_thesis(desk, PROFILE, 7, None, "", LATE)
    with pytest.raises(ValueError, match="above zero"):
        journal.close_thesis(desk, PROFILE, write(desk), -1.0, "", LATE)
    assert "#1 MU" not in journal.theses_text(desk, PROFILE, LATE)  # no longer open
    assert "#1 MU" in journal.theses_text(desk, PROFILE, LATE, "closed")


def test_a_scorecard_with_few_trades_gives_no_verdict(desk):
    for _ in range(3):
        journal.close_thesis(desk, PROFILE, write(desk), 100.0, "", LATE)
    card = journal.scorecard(journal.views(desk, PROFILE, LATE, "closed"))
    assert "3 closed thesis(es)" in card[0] and "mostly luck" in card[1]
    assert journal.scorecard([]) == []


# ── the ledger of looks ─────────────────────────────────────────────────────────────


def test_benjamini_hochberg_adjustment():
    assert journal.bh_adjust([0.04]) == [0.04]
    q = journal.bh_adjust([0.01, 0.04, 0.03])
    assert q == pytest.approx([0.03, 0.04, 0.04])
    rng = np.random.default_rng(3)
    for m in (2, 9, 40):
        p = list(rng.uniform(0, 1, m))
        q = journal.bh_adjust(p)
        assert all(pi - 1e-12 <= qi <= 1 for pi, qi in zip(p, q, strict=True))
        order = np.argsort(p)  # the order of the p-values is kept
        assert all(q[order[i]] <= q[order[i + 1]] + 1e-12 for i in range(m - 1))


def test_every_study_shown_is_logged_once_per_question(tmp_path):
    store = seeded(tmp_path, SPACED, jump=0.03)
    out = commands.study_text(store, PROFILE, "MU", "filings", LATE)
    assert len(store.hypotheses_since("1970-01-01")) == 2  # one per horizon
    assert "Ledger: 2 looks in the last 30 days, so about 0.1 would pass by chance" in out
    assert "(survives)" in out
    commands.study_text(store, PROFILE, "MU", "filings", LATE)  # the same look again
    assert len(store.hypotheses_since("1970-01-01")) == 2
    commands.study_text(store, PROFILE, "MU", "filings", LATE, match="8-K")  # a new filter
    assert len(store.hypotheses_since("1970-01-01")) == 4
    text = journal.ledger_text(store, LATE)
    assert "4 looks taken" in text and "MU after filings, 5 days" in text
    assert "with '8-K' in the title" in text
    store.close()


def test_a_strong_effect_survives_and_a_pile_of_noise_does_not(tmp_path):
    store = seeded(tmp_path, SPACED, jump=0.03)
    commands.study_text(store, PROFILE, "MU", "filings", LATE)
    looks = journal.ledger(store, LATE)
    assert all(x.survives for x in looks) and "2 survive" in journal.ledger_text(store, LATE)
    noise = [  # forty questions, two of which pass on their own
        {"key": f"k{i}", "symbol": f"S{i}", "label": "x", "horizon": 1, "n": 20,
         "mean": 0.001, "p_value": 0.04 if i < 2 else 0.2 + i / 100, "data_through": "2026-07-01"}
        for i in range(40)
    ]  # fmt: skip
    fresh = Store(tmp_path / "noise.sqlite")
    fresh.log_hypotheses(noise, LATE.isoformat())
    text = journal.ledger_text(fresh, LATE)
    assert "40 looks taken" in text and "2 pass on their own" in text
    assert "chance alone gives about 2.0 of 40" in text and "0 survive" in text
    assert text.count("did not survive") == 2
    store.close()
    fresh.close()


def test_a_look_with_too_few_events_is_counted_but_never_passes(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    store.log_hypotheses(
        [{"key": "a", "symbol": "MU", "label": "x", "horizon": 1, "n": 5, "mean": 0.05,
          "p_value": 0.001, "data_through": "d"}],
        LATE.isoformat(),
    )  # fmt: skip
    (look,) = journal.ledger(store, LATE)
    assert not look.testable and not look.passes and not look.survives
    assert "1 looks taken" in journal.ledger_text(store, LATE)
    assert "too few events" in journal.ledger_text(store, LATE)
    store.close()


def test_old_looks_leave_the_window_and_new_data_makes_a_new_look(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    row = {"key": "a", "symbol": "MU", "label": "x", "horizon": 1, "n": 12, "mean": 0.01,
           "p_value": 0.2, "data_through": "d1"}  # fmt: skip
    store.log_hypotheses([row], (LATE - timedelta(days=60)).isoformat())
    assert journal.ledger(store, LATE) == []  # last looked at 60 days ago
    assert len(journal.ledger(store, LATE, days=90)) == 1
    assert store.log_hypotheses([row], LATE.isoformat()) == 0  # same data: refreshed, not new
    assert len(journal.ledger(store, LATE)) == 1
    assert store.log_hypotheses([{**row, "data_through": "d2", "p_value": 0.3}]) == 1
    assert "empty" in journal.ledger_text(Store(tmp_path / "e.sqlite"), LATE)
    store.close()


# ── the interfaces ──────────────────────────────────────────────────────────────────


def test_the_command_line_writes_lists_notes_and_closes(tmp_path, capsys):
    seeded(tmp_path, events_at=[320, 340], jump=0.03, filings=False).close()
    cfg = tmp_path / "cfg.toml"
    cfg.write_text(
        PROFILE_TEXT + "[portfolio.positions]\nMU = { shares = 10, cost = 90 }\n", encoding="utf-8"
    )
    db = str(tmp_path / "s.sqlite")

    def run(*argv):
        code = cli.main(["--config", str(cfg), *argv, "--store", db])
        return code, capsys.readouterr()

    code, out = run("thesis", "add", "MU", "Memory upcycle", "--rule", "loss:30",
                    "--rule", "insider-sales:2", "--review", "2099-01-01")  # fmt: skip
    assert code == 0 and "Thesis #1 written for MU" in out.out
    assert "closes 30% or more under your entry of 90" in out.out  # entry came from the position
    code, out = run("thesis", "add", "MU", "x", "--rule", "below:abc")
    assert code == 2 and "not a number" in out.err
    assert run("thesis", "note", "1", "Earnings beat")[1].out.startswith("Note added")
    code, out = run("thesis", "note", "9", "no such")
    assert code == 2 and "No thesis #9" in out.err
    assert "Earnings beat" in run("thesis", "show", "1")[1].out
    assert "Memory upcycle" in run("thesis", "list")[1].out
    assert "Thesis #1 closed." in run("thesis", "close", "1", "--exit", "120",
                                      "--outcome", "target reached")[1].out  # fmt: skip
    assert run("thesis", "list", "closed")[1].out.count("outcome") == 1
    code, out = run("thesis", "close", "1")
    assert code == 2 and "already closed" in out.err
    code, out = run("ledger")
    assert code == 0 and "Ledger of looks" in out.out
    assert cli.main(["ledger", "--store", str(tmp_path / "none.sqlite")]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out


def test_the_store_info_counts_the_journal(desk):
    write(desk)
    info = desk.info()
    assert info["theses"] == 1 and info["hypotheses_logged"] == 0
