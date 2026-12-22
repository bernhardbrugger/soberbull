"""The ideas list: who gets on it, what each check says (yes, no, not known), how the record is
kept without looking ahead, what a collection fetches for it, and what the page shows."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from soberbull import cli, collector, ideas, profile, today
from soberbull.connectors import ConnectorError
from soberbull.connectors.attention import AttentionRow, Snapshot
from soberbull.connectors.base import InsiderTrade
from soberbull.connectors.scan import IndexEntry
from soberbull.dashboard.ideas_view import card_html, today_html, track_html
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
PROFILE = """
[watchlists]
w = ["MU"]
[defaults]
benchmark = "SPY"
[portfolio.positions]
MU = { shares = 10 }
[collect]
scan = true
"""
PROF = profile.parse(PROFILE)
CEO = "Chief Executive Officer"


@pytest.fixture
def store(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    yield st
    st.close()


def trade(store, sym="NEWCO", owner="A", role="Director", code="P", ago=5, shares=1000.0,
          price=100.0, planned=False, name="New Co"):  # fmt: skip
    filed = NOW.date() - timedelta(days=ago)
    n = store.db.execute("SELECT count(*) FROM scan_trades").fetchone()[0]
    store.scan_save_trades(name, [InsiderTrade(
        f"0001-26-{n:06d}", sym, owner, role, code, (filed - timedelta(days=1)).isoformat(),
        filed.isoformat(), shares, price, shares * price if price else None, code == "P", planned,
        None, "https://sec.test/x")])  # fmt: skip


def bars(store, sym, close, end="2026-12-21", volume=1e6):
    index = pd.bdate_range(end=end, periods=len(close))
    c = pd.Series(np.asarray(close, dtype=float), index=index)
    frame = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": volume})
    store.save_bars("alphavantage", sym, frame)
    return index


def walk(seed, n=120, last=100.0):
    close = np.cumprod(1 + np.random.default_rng(seed).normal(0, 0.01, n))
    return close * last / close[-1]


def only(store, prof=PROF) -> ideas.Idea:
    (found,) = ideas.build(store, prof, NOW).found
    return found


def answers(i: ideas.Idea) -> dict[str, bool | None]:
    return {c.id: c.ok for c in i.checks}


# ── who gets on the list ──────────────────────────────────────────────────────────────────────


def test_only_purchases_by_people_who_run_the_company_count(store):
    trade(store, "FUND", role="10% owner")  # a fund adding to its stake
    trade(store, "KIN", role="Other insider")
    trade(store, "PLAN", planned=True)  # decided long before
    trade(store, "TINY", shares=100)  # $10,000
    trade(store, "OLD", ago=31)
    trade(store, "SOLD", code="S")
    trade(store, "FREE", price=None)  # no price filed: nothing to add up
    trade(store, "MU")  # you follow it already
    assert ideas.build(store, PROF, NOW).found == []
    trade(store, "BOTH", role="Director, 10% owner")
    assert only(store).symbol == "BOTH"


def test_one_trade_reported_by_two_people_is_one_decision(store):
    trade(store, owner="Husband")
    trade(store, owner="Wife")
    i = only(store)
    assert i.people == 1 and i.total == 100_000 and answers(i)["several"] is False
    trade(store, owner="Someone else", shares=500.0, price=80.0)
    i = only(store)
    assert i.people == 2 and i.total == 140_000 and answers(i)["several"] is True
    assert i.paid == pytest.approx(140_000 / 1500)  # by shares, not the mean of the prices


def test_the_boss_and_a_sale_are_told_apart(store):
    trade(store, owner="Boss", role=CEO)
    assert answers(only(store)) | {"boss": True, "nosale": True} == answers(only(store))
    trade(store, owner="Fund", role="10% owner", code="S")  # not a person who runs it
    trade(store, owner="Plan", code="S", planned=True)
    assert answers(only(store))["nosale"] is True
    trade(store, owner="Other", code="S")
    assert answers(only(store))["nosale"] is False


# ── the checks that need more data ────────────────────────────────────────────────────────────


def test_without_prices_board_or_portfolio_nothing_is_claimed(store):
    trade(store)
    i = only(store)
    got = answers(i)
    assert [k for k, v in got.items() if v is None] == ["price", "liquid", "quiet", "different"]
    assert "4 not known" in ideas.score_words(i) and list(got) == [r[0] for r in ideas.RULES]


@pytest.mark.parametrize("last, ok", [(90.0, True), (105.0, True), (106.0, False)])
def test_the_price_is_compared_with_what_insiders_paid(store, last, ok):
    trade(store)
    bars(store, "NEWCO", walk(1, last=last))
    i = only(store)
    assert answers(i)["price"] is ok and i.gap == pytest.approx(last / 100 - 1)


def test_a_split_and_an_old_price_are_not_read_as_a_move(store):
    trade(store)
    bars(store, "NEWCO", walk(1, last=10.0))  # ten for one since the purchase
    i = only(store)
    assert answers(i)["price"] is None and i.gap is None and answers(i)["liquid"] is True
    trade(store, "STALE", owner="B")
    bars(store, "STALE", walk(1), end="2026-12-10")
    stale = next(x for x in ideas.build(store, PROF, NOW).found if x.symbol == "STALE")
    assert answers(stale)["price"] is None and stale.price is None
    assert "2026-12-10" in stale.checks[3].text


def test_todays_unfinished_bar_is_not_used(store):
    trade(store)
    bars(store, "NEWCO", [*walk(1), 500.0], end="2026-12-22")
    assert only(store).price == pytest.approx(100.0)


def test_thin_trading_and_missing_volume(store):
    trade(store)
    bars(store, "NEWCO", walk(1), volume=9_000)  # $900,000 a day
    assert answers(only(store))["liquid"] is False
    trade(store, "NOVOL")
    bars(store, "NOVOL", walk(2), volume=0)
    found = {x.symbol: x for x in ideas.build(store, PROF, NOW).found}
    assert answers(found["NOVOL"])["liquid"] is None


def test_the_crowd_check_needs_a_fresh_board(store):
    trade(store)
    row = AttentionRow("NEWCO", 3, 900, None, None)
    store.save_attention([Snapshot("apewisdom", "2026-12-15", [row], "")])
    assert answers(only(store))["quiet"] is None  # a week old
    store.save_attention([Snapshot("apewisdom", "2026-12-21", [row], "")])
    assert answers(only(store))["quiet"] is False
    low = AttentionRow("NEWCO", 16, 9, None, None)
    store.save_attention([Snapshot("apewisdom", "2026-12-22", [low], "")])
    assert answers(only(store))["quiet"] is True


def test_moving_with_your_portfolio_is_said(store):
    trade(store)
    mine = walk(7)
    bars(store, "MU", mine)
    bars(store, "NEWCO", mine * 1.02)  # the same moves
    assert answers(only(store))["different"] is False
    trade(store, "OTHER")
    bars(store, "OTHER", walk(8))
    trade(store, "SHORT")
    bars(store, "SHORT", walk(9, n=20))
    trade(store, "FLAT")
    bars(store, "FLAT", [100.0] * 120)
    found = {x.symbol: answers(x)["different"] for x in ideas.build(store, PROF, NOW).found}
    assert found == {"NEWCO": False, "OTHER": True, "SHORT": None, "FLAT": None}


def test_the_order_follows_the_checks_not_the_jump(store):
    trade(store, "JUMP", owner="A")
    trade(store, "CALM", owner="A", role=CEO)
    trade(store, "CALM", owner="B", shares=600.0)
    bars(store, "JUMP", [*([100.0] * 60), 160.0])
    bars(store, "CALM", walk(3))
    assert [i.symbol for i in ideas.build(store, PROF, NOW).found] == ["CALM", "JUMP"]


# ── the record ────────────────────────────────────────────────────────────────────────────────


def test_a_name_is_noted_once_and_only_with_a_price(store):
    trade(store)
    assert ideas.remember(store, PROF, NOW) == 0 and store.idea_log() == []
    bars(store, "NEWCO", walk(1))
    assert ideas.remember(store, PROF, NOW) == 1
    assert ideas.remember(store, PROF, NOW + timedelta(days=1)) == 0
    (row,) = store.idea_log()
    assert (row["symbol"], row["day"], row["bench"]) == ("NEWCO", "2026-12-22", "SPY")
    assert only(store).listed == "2026-12-22"


def test_the_result_starts_after_the_day_it_was_listed(store):
    index = bars(store, "NEWCO", [*([50.0] * 10), 100.0, *([100.0] * 19), 110.0])
    bars(store, "SPY", [*([200.0] * 30), 210.0])
    listed = index[9].date().isoformat()  # the jump to 100 comes a day later and is the entry
    store.idea_note("NEWCO", listed, "alphavantage", "SPY", 6, 0.2)
    (r,) = ideas.build(store, PROF, NOW).track.results
    assert r.excess == pytest.approx(0.10 - 0.05) and r.jumped
    later = index[10].date().isoformat()  # one day short of 20 trading days
    store.idea_note("NEWCO", later, "alphavantage", "SPY", 6, None)
    track = ideas.build(store, PROF, NOW).track
    assert len(track.results) == 1 and track.waiting == 1 and track.next_day


def test_names_without_prices_are_counted_as_lost_not_left_out(store):
    store.idea_note("GONE", "2026-10-01", "alphavantage", "SPY", 5, None)
    store.idea_note("FRESH", "2026-12-20", "alphavantage", "SPY", 5, None)
    track = ideas.build(store, PROF, NOW).track
    assert (track.lost, track.waiting, track.results) == (1, 1, [])
    words = ideas.track_words(track)
    assert "nobody knows whether this list helps" in words and "can hide bad ones" in words


def test_few_results_say_nothing_and_many_are_held_against_a_coin():
    few = ideas.Track([ideas.Result("A", "2026-01-01", 6, False, 0.1)] * 19)
    assert "say nothing yet" in ideas.track_words(few)
    rows = [ideas.Result("A", "2026-01-01", 6 - k % 3, k < 5, 0.01 * (k - 9)) for k in range(20)]
    many = ideas.Track(rows)
    assert ideas.track_words(many).startswith("10 of 20") and "coin" in ideas.track_words(many)
    names = [g[0] for g in ideas.groups(many)]
    assert names == ["All ideas", "5 or more checks passed", "Fewer than 5",
                     "Had already jumped 10% or more"]  # fmt: skip
    assert ideas.groups(many)[3][1:3] == (5, 0) and "width:50%" in track_html(many)
    assert ideas.groups(ideas.Track()) == [] and "<ul" not in track_html(ideas.Track())


# ── the collection ────────────────────────────────────────────────────────────────────────────


class Prov:
    def __init__(self, bad=()):
        self.asked, self.bad = [], bad

    def prices(self, source):
        return self

    def daily(self, sym):
        self.asked.append(sym)
        if sym in self.bad:
            raise ConnectorError("HTTP 404")
        c = pd.Series(walk(4), index=pd.bdate_range(end="2026-12-21", periods=120))
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6})


def test_a_collection_fetches_the_prices_last_and_notes_the_list(store):
    trade(store, "AAA")
    trade(store, "BBB")
    (t,) = collector.plan(PROF, what=("ideas",))
    assert collector.plan(PROF)[-1] == t  # after everything of yours
    assert not collector.plan(PROF, symbols=["MU"], what=("ideas",))
    assert not collector.plan(profile.parse(""), what=("ideas",))  # the scan is off
    prov = Prov(bad=("BBB",))
    rep = collector.run(prov, PROF, [t], store, NOW)
    assert prov.asked == ["SPY", "AAA", "BBB"] and rep.count("failed") == 1
    assert rep.outcomes[-1].target.key == "list" and rep.outcomes[-1].new_rows == 1
    assert [r["symbol"] for r in store.idea_log()] == ["AAA"]  # BBB has no price to judge by


def test_ideas_leave_half_of_a_daily_budget_to_your_stocks(store):
    for k in range(8):
        trade(store, f"N{k}X")
    prof = profile.parse(PROFILE + "[collect.budgets]\nalphavantage = 10\n")
    day = datetime.now(UTC).date().isoformat()
    store.count_request("alphavantage", 2, day)
    prov = Prov()
    collector.run(prov, prof, collector.plan(prof, what=("ideas",)), store, NOW)
    assert len(prov.asked) == 3  # 5 of 10, less the 2 already used


def test_a_noted_idea_is_followed_until_its_20_days_are_over(store):
    store.idea_note("KEEP", "2026-12-01", "alphavantage", "SPY", 5, None)
    store.idea_note("DONE", "2026-11-02", "alphavantage", "SPY", 5, None)
    store.idea_note("PAST", "2026-09-02", "alphavantage", "SPY", 5, None)
    bars(store, "DONE", walk(1))
    assert ideas.prices_wanted(store, PROF, NOW) == [
        ("alphavantage", "SPY"), ("alphavantage", "KEEP")]  # fmt: skip


def test_the_benchmark_falls_back_to_the_us_market():
    assert ideas.benchmark(PROF, "X") == "SPY"
    assert ideas.benchmark(profile.parse('[defaults]\nbenchmark = "VT"'), "X") == "VT"
    assert ideas.benchmark(profile.parse(""), "X") == "SPY"


def test_switching_the_scan_on_changes_one_line(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('# mine\n[collect]\nscan = false  # later\nmacro = ["nyfed:SOFR"]\n')
    profile.set_scan(True, p)
    assert p.read_text() == '# mine\n[collect]\nscan = true  # later\nmacro = ["nyfed:SOFR"]\n'
    fresh = tmp_path / "new.toml"
    profile.set_scan(True, fresh)
    assert profile.load(fresh).collect.scan


# ── words and pages ───────────────────────────────────────────────────────────────────────────


def test_empty_lists_say_why(store):
    d = ideas.build(store, PROF, NOW)
    assert "none has been read yet" in ideas.empty_words(d) and "scan sync" in ideas.text(d)
    assert 'href="/ideas"' in today_html(d, [])
    day = NOW.date().isoformat()
    store.scan_register_day(day, [IndexEntry("0001", day, "x", "")])
    d = ideas.build(store, PROF, NOW)
    assert "$50,000 or more" in ideas.empty_words(d) and "0 of 1" in ideas.coverage_words(d)


def test_company_names_are_escaped_and_nothing_is_promised(store):
    trade(store, name="<script>x</script>")
    bars(store, "NEWCO", walk(1))
    d = ideas.build(store, PROF, NOW)
    html = card_html(d.found[0], "") + today_html(d, [{"symbol": "<b>", "text": "<i>"}])
    assert "<script>" not in html and "<b><" not in html and "<i>" not in html
    out = ideas.text(d).lower()
    assert "not a probability" in out and "not advice" in out
    for word in ("buy now", "will rise", "signal", "target"):
        assert word not in out


def test_a_card_shows_first_what_speaks_against_it(store):
    trade(store)
    html = card_html(only(store), "")
    shown, folded = html.split("<details", 1)
    assert shown.index("Not passed, or not known") < shown.index("More than one insider bought")
    assert "1 passed" in folded and "No insider sold" in folded
    assert "idchart" not in html  # no price, no picture


def test_the_demo_page_and_the_command_show_the_same_list(client, folder, capsys):  # noqa: F811
    page = client.get("/ideas").text
    assert page.count('class="tdcell idea"') == 5 and "How past ideas did" in page
    assert page.index('id="idea-NAKAX"') < page.index('id="idea-UMBRX"')
    assert "<script" not in page.lower()
    args = ["--config", str(folder / "config.toml"), "ideas", "--store"]
    assert cli.main([*args, str(folder / "store.sqlite")]) == 0
    out = capsys.readouterr().out
    assert "NAKAX (Nakatomi Trading (demo)): 7 of 7 checks" in out and "beat their" in out
    r = client.post("/ideas/read", data={"csrf": csrf_of(client)}, headers=ORIGIN,
                    follow_redirects=False)  # fmt: skip
    assert r.headers["location"] == "/ideas?msg=demo-off"
    assert client.post("/ideas/read", data={}, headers=ORIGIN).status_code == 403


@pytest.fixture
def own(monkeypatch, tmp_path, client):  # noqa: F811
    """The same dashboard outside the demo, on an empty folder."""
    monkeypatch.delenv("SOBERBULL_DEMO", raising=False)
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "own.sqlite"))
    monkeypatch.setenv("SOBERBULL_CONFIG", str(tmp_path / "own.toml"))
    return client


def test_the_button_needs_a_contact_then_switches_the_scan_on(own, monkeypatch, tmp_path):
    page = own.get("/ideas").text
    assert "/setup#key-SOBERBULL_CONTACT" in page and "/ideas/read" not in page
    monkeypatch.setenv("SOBERBULL_CONTACT", "x@example.org")
    asked = []
    monkeypatch.setattr(collector, "collect_now", lambda prov, what: asked.append(what))
    page = own.get("/ideas").text
    assert "Read insider reports</button>" in page and "none has been read yet" in page
    r = own.post("/ideas/read", data={"csrf": csrf_of(own)}, headers=ORIGIN,
                 follow_redirects=False)  # fmt: skip
    assert r.headers["location"] == "/ideas?msg=ideas-reading"
    own.app.state.collect_thread.join(5)
    assert asked == [("scan", "ideas")]
    assert "scan = true" in (tmp_path / "own.toml").read_text(encoding="utf-8")


def test_a_broken_profile_is_named(own, tmp_path):
    (tmp_path / "own.toml").write_text("[collect]\nscan = 3\n", encoding="utf-8")
    r = own.get("/ideas")
    assert r.status_code == 400 and "collect.scan" in r.text


def test_today_shows_the_first_three_and_keeps_chatter_apart(store):
    for k, role in enumerate((CEO, CEO, "Director", "Director")):
        trade(store, f"N{k}X", role=role)
    rows = [AttentionRow(s, k + 1, 90, None, None) for k, s in enumerate(("MU", "TALK"))]
    store.save_attention([Snapshot("apewisdom", "2026-12-21", rows, "")])
    t = today.build(store, PROF, NOW)
    assert [c["symbol"] for c in t.chatter] == ["TALK"]  # MU is yours
    out = today.text(t)
    assert "N0X" in out and "N3X" not in out and "TALK (90 mentions). Chatter" in out
    assert date.fromisoformat(t.today) == NOW.date()
