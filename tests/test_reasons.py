"""What fits a move: the split, the peers and what was published, with honest timing."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from soberbull import profile, reasons, today
from soberbull.connectors.base import InsiderTrade, NewsItem
from soberbull.dashboard.today_view import page_body
from soberbull.store import Store

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)  # a Tuesday; the last day with prices is Monday
DAY = "2026-12-14"
FULL = (
    '[symbols.ACME]\nbenchmark = "SPY"\npeers = ["PEER", "TWIN"]\nnews = "alphavantage"\n'
    'query = "Acme Robotics"\n[portfolio.positions]\nACME = { shares = 10, cost = 90 }\n'
)
ALONE = '[symbols.ACME]\nnews = "none"\n[portfolio.positions]\nACME = { shares = 10 }\n'


def bars(last: float, seed: int, base=None, volume: float = 1.0) -> pd.DataFrame:
    """300 business days up to Monday 14 December; the last day moves by exactly `last`."""
    days = pd.bdate_range(end=DAY, periods=300)
    steps = np.random.default_rng(seed).normal(0, 0.01, 300)
    if base is not None:
        steps = base + steps * 0.3  # follows the benchmark with beta 1 and a little of its own
    steps[-1] = last
    close = pd.Series(100 * np.cumprod(1 + steps), index=days)
    vol = pd.Series(1e6, index=days)
    vol.iloc[-1] = 1e6 * volume
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": vol})


def desk(tmp_path, acme=-0.05, spy=0.0, peer=0.0, text: str = FULL, volume: float = 1.0):
    store = Store(tmp_path / "s.sqlite")
    market = np.random.default_rng(1).normal(0, 0.01, 300)
    for sym, move, seed, base in (
        ("SPY", spy, 1, None),
        ("ACME", acme, 2, market),
        ("PEER", peer, 3, market),
        ("TWIN", peer, 4, market),
    ):
        store.save_bars("alphavantage", sym, bars(move, seed, base, volume))
    return store, profile.parse(text)


def news(title: str, when: datetime, n: int = 1, publisher: str = "Wire") -> NewsItem:
    return NewsItem(title, "x.test", f"https://x.test/{n}", when, "alphavantage",
                    publisher=publisher)  # fmt: skip


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=UTC)


def built(store, prof) -> reasons.Reason:
    r = reasons.build(store, prof, "ACME", DAY, NOW)
    assert r is not None
    return r


# ── market, group or the stock alone ──────────────────────────────────────────────────────────


def test_the_two_parts_add_up_to_the_move(tmp_path):
    r = built(*desk(tmp_path, acme=-0.05, spy=-0.01, volume=2.0))
    assert r.market is not None and r.own is not None
    assert r.market + r.own == pytest.approx(r.ret) and r.ret == pytest.approx(-0.05)
    assert r.beta == pytest.approx(1.0, abs=0.15) and r.volume == pytest.approx(2.0)
    assert r.z is not None and r.z < -2


@pytest.mark.parametrize(
    ("acme", "spy", "peer", "words"),
    [
        (-0.05, 0.004, 0.002, "Not the market, and its peers did not move along"),
        (-0.03, -0.03, -0.03, "Mostly the market: SPY accounts for"),
        (-0.05, 0.0, -0.04, "Not the market; its peers moved the same way"),
        (-0.05, -0.02, -0.04, "Partly the market"),
        (0.05, 0.0, 0.001, "Not the market, and its peers did not move along"),
    ],
)
def test_the_verdict_tells_market_group_and_stock_apart(tmp_path, acme, spy, peer, words):
    r = built(*desk(tmp_path, acme=acme, spy=spy, peer=peer))
    assert words in r.verdict and "because" not in r.verdict
    assert "An unusual day" in r.verdict


def test_an_ordinary_day_needs_no_reason(tmp_path):
    r = built(*desk(tmp_path, acme=-0.004))
    assert "An ordinary day" in r.verdict and "needs no special reason" in r.verdict


def test_without_benchmark_peers_and_news_it_says_what_is_missing(tmp_path):
    r = built(*desk(tmp_path, text=ALONE))
    assert r.market is None and not r.peers and not r.evidence
    gaps = " ".join(r.gaps)
    assert "no benchmark is set" in gaps and "No peers are set" in gaps
    assert "No news source is set" in gaps and "Not the market" not in r.verdict


def test_a_benchmark_or_peer_without_prices_is_a_gap_not_a_zero(tmp_path):
    store, _ = desk(tmp_path)
    prof = profile.parse('[symbols.ACME]\nbenchmark = "NOPE"\npeers = ["NADA"]\n')
    r = built(store, prof)
    assert r.market is None and r.peers == {}
    assert any("too few stored prices of NOPE" in g for g in r.gaps)
    assert any("No price of its peers" in g for g in r.gaps)


def test_a_day_without_a_price_has_no_answer(tmp_path):
    store, prof = desk(tmp_path)
    assert reasons.build(store, prof, "ACME", "2026-12-13", NOW) is None  # a Sunday
    assert reasons.build(store, prof, "UNKNOWN", DAY, NOW) is None


# ── what was published, and when ──────────────────────────────────────────────────────────────


def test_the_closing_bell_follows_summer_time():
    assert reasons.us_close(date(2026, 12, 14)).hour == 21
    assert reasons.us_close(date(2026, 7, 1)).hour == 20
    assert reasons.us_close(date(2026, 3, 6)).hour == 21  # clocks change on Sunday 8 March 2026
    assert reasons.us_close(date(2026, 3, 9)).hour == 20
    assert reasons.us_close(date(2026, 10, 30)).hour == 20  # and back on Sunday 1 November
    assert reasons.us_close(date(2026, 11, 2)).hour == 21


def test_news_is_sorted_into_before_and_after_the_close(tmp_path):
    store, prof = desk(tmp_path)
    store.save_items("news", [
        news("Acme Robotics loses a customer", at(14, 15), 1),
        news("Acme Robotics over the weekend", at(12, 10), 2),  # between Friday's and Monday's bell
        news("Acme Robotics falls 5%", at(14, 22), 3),  # reports the move
        news("Acme Robotics on Friday noon", at(11, 17), 4),  # already in Friday's price
        news("Robots in general", at(14, 14), 5),  # tagged, but does not name it
    ], symbol="ACME")  # fmt: skip
    r = built(store, prof)
    got = [(e.text, e.timing) for e in r.evidence]
    assert got == [
        ("Acme Robotics loses a customer", reasons.BEFORE),
        ("Acme Robotics over the weekend", reasons.BEFORE),
        ("Acme Robotics falls 5%", reasons.AFTER),
    ]
    assert "2 stored items about it were published before the close." in r.verdict
    assert r.evidence[0].when == "Mon 14 Dec, 15:00 UTC"


def test_later_headlines_do_not_crowd_out_the_one_that_was_in_time(tmp_path):
    store, prof = desk(tmp_path)
    late = [news(f"Acme Robotics recap {n}", at(14, 22, n), n) for n in range(10)]
    store.save_items("news", [*late, news("Acme Robotics recall", at(14, 13), 50)], symbol="ACME")
    r = built(store, prof)
    assert len(r.evidence) == reasons.HEADLINES and r.evidence[0].text == "Acme Robotics recall"


def test_filings_are_worded_and_insider_reports_are_summed_once(tmp_path):
    store, prof = desk(tmp_path)
    title = "8-K current report: results of operations (earnings)"
    store.save_items("filing", [
        NewsItem(title, "sec.gov", "https://x.test/8k", at(14, 12), "sec"),
        NewsItem("Form 4 (insider transaction report)", "sec.gov", "https://x.test/4", at(14, 12),
                 "sec"),
    ], symbol="ACME")  # fmt: skip
    store.save_insiders([
        InsiderTrade(f"0001-26-{n}", "ACME", who, "Director", "S", "2026-12-10", "2026-12-14",
                     100, 50.0, 5000.0, False, True, 900, "")
        for n, who in enumerate(("Ann", "Bo"))
    ])  # fmt: skip
    r = built(store, prof)
    assert [e.kind for e in r.evidence] == ["filing", "insider"]  # the Form 4 itself is not listed
    assert r.evidence[0].text == "8-K filing: reported quarterly results (earnings)"
    assert "2 insiders reported having sold $10,000" in r.evidence[1].text
    assert "trading plan" in r.evidence[1].text and r.evidence[1].timing == reasons.AROUND


def test_nothing_published_is_said_plainly(tmp_path):
    r = built(*desk(tmp_path))
    assert "Nothing stored about it was published before the close." in r.verdict


def test_an_exchange_outside_the_us_gets_no_closing_time(tmp_path):
    store, _ = desk(tmp_path)
    store.save_bars("alphavantage", "ACME.DEX", bars(-0.05, 7))
    prof = profile.parse('[symbols."ACME.DEX"]\nquery = "Acme Robotics"\n')
    store.save_items("news", [news("Acme Robotics late", at(14, 22), 1)], symbol="ACME.DEX")
    r = reasons.build(store, prof, "ACME.DEX", DAY, NOW)
    assert r is not None and [e.timing for e in r.evidence] == [reasons.AROUND]
    assert "around that day" in r.verdict and "close" not in r.verdict


def test_a_coin_trades_by_utc_day(tmp_path):
    store, _ = desk(tmp_path)
    store.save_bars("binance", "BTCUSDT", bars(-0.05, 7))
    prof = profile.parse('[symbols.BTCUSDT]\nprovider = "binance"\nquery = "Bitcoin"\n')
    store.save_items("news", [news("Bitcoin slides", at(14, 23), 1),
                              news("Bitcoin recap", at(15, 1), 2)], symbol="BTCUSDT")  # fmt: skip
    r = reasons.build(store, prof, "BTCUSDT", DAY, NOW)
    assert r is not None
    assert [e.timing for e in r.evidence] == [reasons.BEFORE, reasons.AFTER]


# ── on Today ──────────────────────────────────────────────────────────────────────────────────


def html(t) -> str:
    return page_body(t, lambda text, kind="": f"<p>{text}</p>", NOW)


def test_today_shows_the_large_move_and_links_to_it(tmp_path):
    store, prof = desk(tmp_path, spy=0.004, peer=0.002)
    t = today.build(store, prof, NOW)
    assert [r.symbol for r in t.reasons] == ["ACME"]
    page = html(t)
    assert "<h2>What fits the move</h2>" in page and 'id="why-ACME"' in page
    assert 'href="#why-ACME"' in page and 'class="rsplit"' in page
    assert "it does not prove the cause" in page
    out = today.text(t)
    assert "What fits the move" in out and "split: market" in out and "peers: PEER" in out


def test_a_quiet_day_explains_the_biggest_mover_and_a_flat_one_nothing(tmp_path):
    store, prof = desk(tmp_path, acme=0.004)
    t = today.build(store, prof, NOW)
    assert not t.drivers[0].why and "An ordinary day" in t.reasons[0].verdict
    flat = tmp_path / "flat"
    flat.mkdir()
    t = today.build(*desk(flat, acme=0.0), NOW)
    assert t.reasons == [] and "What fits the move" not in html(t) + today.text(t)


def test_outside_text_in_the_evidence_is_escaped(tmp_path):
    store, prof = desk(tmp_path)
    bad = news("Acme Robotics <script>alert(1)</script>", at(14, 15), 1, "<b>x</b>")
    store.save_items("news", [bad], symbol="ACME")
    t = today.build(store, prof, NOW)
    t.reasons[0].evidence[0].url = "javascript:alert(1)"
    page = html(t)
    assert "<script" not in page and "<b>x</b>" not in page and "javascript:" not in page


def test_the_evidence_never_reaches_past_two_days_after_the_close(tmp_path):
    store, prof = desk(tmp_path)
    store.save_items("news", [news("Acme Robotics later", at(18, 9), 1)], symbol="ACME")
    r = reasons.build(store, prof, "ACME", DAY, NOW + timedelta(days=10))
    assert r is not None and r.evidence == []
