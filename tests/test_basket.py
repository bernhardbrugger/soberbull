"""The basket: everything about one stock over time, add-only, escaped, the same in every place."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from soberbull import basket, cli
from soberbull.connectors.base import InsiderTrade, NewsItem
from soberbull.explain_plain import Point, Story
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def trade(owner: str, code: str, date: str, accession: str) -> InsiderTrade:
    return InsiderTrade(
        accession, "MU", owner, "CFO", code, date, "2026-11-25", 100.0, 80.0, 8000.0,
        code == "P", code == "S", 1000.0, "",
    )  # fmt: skip


@pytest.fixture
def store(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    yield st
    st.close()


# ── what is kept ─────────────────────────────────────────────────────────────────────────────


def test_a_note_is_kept_with_its_date_and_the_same_note_twice_adds_nothing(store):
    assert basket.add_note(store, "mu", "  Watching the next earnings.  ", "2026-12-01T09:00:00")
    assert not basket.add_note(store, "MU", "Watching the next earnings.", "2026-12-02T09:00:00")
    assert basket.add_note(store, "MU", "Bought a bit more.", "2026-12-02T10:00:00")
    rows = store.basket_for("MU")
    assert [r["text"] for r in rows] == ["Bought a bit more.", "Watching the next earnings."]
    assert store.basket_for("NVDA") == []  # one basket per stock


def test_an_empty_or_odd_note_is_refused_with_the_reason(store):
    with pytest.raises(ValueError, match="note is empty"):
        basket.add_note(store, "MU", "   ")
    with pytest.raises(ValueError, match="control characters"):
        basket.add_note(store, "MU", "bad\x07text")
    with pytest.raises(ValueError, match="longer than"):
        basket.add_note(store, "MU", "x" * 5000)
    assert store.basket_for("MU") == []


def test_an_answer_to_why_did_it_move_is_kept_once_per_wording(store):
    story = Story(
        "MU fell 5.2% on 2026-12-01.", [Point("Was it the market?", "No, it fell alone.")]
    )
    assert basket.record_why(store, "MU", story, "2026-12-01T18:00:00")
    assert not basket.record_why(store, "MU", story, "2026-12-01T18:05:00")  # asked again
    row = store.basket_for("MU")[0]
    assert row["kind"] == "why" and row["title"] == "MU fell 5.2% on 2026-12-01."
    assert row["text"] == "Was it the market? No, it fell alone."
    bare = Story("MU on 2026-12-02.", [])  # nothing found: the headline is the answer
    assert basket.record_why(store, "MU", bare, "2026-12-02T18:00:00")
    assert store.basket_for("MU")[0]["text"] == "MU on 2026-12-02."


# ── the timeline ─────────────────────────────────────────────────────────────────────────────


def test_the_timeline_gathers_everything_newest_first(store):
    basket.add_note(store, "MU", "My note.", "2026-11-20T09:00:00")
    tid = store.add_thesis("MU", "Memory cycle turns.", 80.0, None, [], "2026-11-10T09:00:00")
    store.add_thesis_note(tid, "Still holding.", "2026-11-28T09:00:00")
    store.close_thesis(tid, 90.0, "worked", "2026-11-30T09:00:00")
    store.analysis_add("MU", "anthropic", "m1", "Long text.", {"short": "neutral",
                       "medium": "constructive", "confidence": "low"}, 85.0, "2026-11-27",
                       "", "D", "2026-11-27T10:00:00")  # fmt: skip
    store.save_insiders(
        [
            trade("Jane <b>Doe</b>", "P", "2026-11-23", "a1"),
            trade("Joe Roe", "S", "2026-11-12", "a2"),
            trade("Award Guy", "A", "2026-11-15", "a3"),  # an award is routine: left out
        ]
    )
    entries = basket.timeline(store, "mu", NOW)
    kinds = [e.kind for e in entries]
    assert kinds == [
        "thesis-closed", "thesis-note", "analysis", "insider-buy", "note", "insider-sell",
        "thesis",
    ]  # fmt: skip
    assert [e.at[:10] for e in entries] == sorted((e.at[:10] for e in entries), reverse=True)
    analysis = next(e for e in entries if e.kind == "analysis")
    assert "short term neutral, medium term constructive (confidence low)" in analysis.text
    assert "85.00 on 2026-11-27" in analysis.text and analysis.href == "/analyze/MU"
    buy = next(e for e in entries if e.kind == "insider-buy")
    assert "bought 100 shares at 80.00" in buy.text and buy.label == "Insider purchase"
    assert "under a 10b5-1 plan" in next(e for e in entries if e.kind == "insider-sell").text
    assert len(basket.timeline(store, "MU", NOW, limit=3)) == 3
    assert basket.timeline(store, "NVDA", NOW) == []


def test_the_text_says_what_is_there_and_what_to_do_when_nothing_is(store):
    assert "basket of MU is empty" in basket.basket_text(store, "MU", NOW)
    assert "--note TEXT" in basket.basket_text(store, "MU", NOW)
    story = Story("MU fell.", [Point("Q1?", "A1."), Point("Q2?", "A2.")])
    basket.record_why(store, "MU", story, "2026-12-01T18:00:00")
    out = basket.basket_text(store, "MU", NOW)
    assert "MU: 1 entries, newest first." in out
    assert "2026-12-01  Why did it move? (MU fell.): Q1? A1." in out
    assert "      Q2? A2." in out and "not a view or advice" in out


def test_the_command_line_adds_a_note_and_lists_the_basket(tmp_path, capsys):
    path = str(tmp_path / "s.sqlite")
    assert cli.main(["basket", "mu", "--store", path]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out  # reading never creates a store
    assert cli.main(["basket", "mu", "--note", "First look.", "--store", path]) == 0
    out = capsys.readouterr().out
    assert "Note added." in out and "Your note: First look." in out
    assert cli.main(["basket", "MU", "--note", "First look.", "--store", path]) == 0
    assert "already the latest" in capsys.readouterr().out
    assert cli.main(["basket", "MU", "--note", " ", "--store", path]) == 2
    assert "note is empty" in capsys.readouterr().out
    assert cli.main(["basket", "A;B", "--note", "x", "--store", path]) == 2
    assert "not a ticker symbol" in capsys.readouterr().err


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def test_the_page_shows_the_demo_history_of_a_stock_and_links_to_it(client):  # noqa: F811
    page = client.get("/s/ACMEX/basket").text
    assert '<h1 class="grow">ACMEX basket</h1>' in page and 'class="timeline"' in page
    assert "Insider purchase" in page and "Chief Financial Officer" in page
    assert 'action="/basket/note"' in page and 'name="symbol" value="ACMEX"' in page
    assert "You hold 40 shares, average price paid 82.5." in page
    assert "<script" not in page.lower()
    assert 'href="/s/ACMEX/basket"' in client.get("/s/ACMEX").text  # the button on the stock page
    assert 'href="/s/ACMEX/basket"' in client.get("/portfolio").text  # and on its position card
    assert "Not in your portfolio" in client.get("/s/PIEDP/basket").text


def test_a_note_written_on_the_page_lands_on_the_timeline(client):  # noqa: F811
    token = csrf_of(client)
    data = {"csrf": token, "symbol": "acmex", "text": "Considering to <b>add</b> on a dip."}
    r = client.post("/basket/note", data=data, headers=ORIGIN)
    assert (
        r.status_code == 303
        and r.headers["location"] == "/s/ACMEX/basket?msg=basket-noted#timeline"
    )
    page = client.get(r.headers["location"]).text
    assert "Note saved in the basket." in page
    assert "Considering to &lt;b&gt;add&lt;/b&gt; on a dip." in page and "<b>add</b>" not in page
    assert "Your note" in page


def test_a_bad_note_a_bad_symbol_and_a_missing_token_are_refused(client):  # noqa: F811
    token = csrf_of(client)
    bad = client.post("/basket/note", data={"csrf": token, "symbol": "ACMEX", "text": " "},
                      headers=ORIGIN)  # fmt: skip
    assert bad.status_code == 400 and "note is empty" in bad.text
    odd = client.post("/basket/note", data={"csrf": token, "symbol": "A;B", "text": "x"},
                      headers=ORIGIN)  # fmt: skip
    assert odd.status_code == 400
    assert client.get("/s/A;B/basket").status_code == 400
    no_token = client.post("/basket/note", data={"symbol": "ACMEX", "text": "x"}, headers=ORIGIN)
    assert no_token.status_code == 403


def test_the_answer_to_why_did_it_move_is_kept_in_the_basket(client):  # noqa: F811
    token = csrf_of(client)
    r = client.post("/explore/explain", data={"csrf": token, "symbol": "acmex"}, headers=ORIGIN)
    assert r.status_code == 200 and 'href="/s/ACMEX/basket"' in r.text and "Kept in" in r.text
    page = client.get("/s/ACMEX/basket").text
    assert "Why did it move?" in page and "ACMEX fell 5.2%" in page
    again = client.post("/explore/explain", data={"csrf": token, "symbol": "acmex"}, headers=ORIGIN)
    assert again.status_code == 200
    assert client.get("/s/ACMEX/basket").text.count("tl-why") == 1  # the same answer is kept once


# ── filings and the filter by kind ───────────────────────────────────────────────────────────


def filing(title: str, url: str, days_ago: int) -> NewsItem:
    return NewsItem(title, "sec.gov", url, NOW - timedelta(days=days_ago), "sec")


def test_filings_are_on_the_timeline_without_form_4_old_ones_or_odd_links(store):
    store.save_items(
        "filing",
        [
            filing("8-K current report: results of operations", "https://sec.example/8k", 3),
            filing("Form 4 (insider transaction report)", "https://sec.example/f4", 4),
            filing("10-K <b>annual</b> report", "javascript:alert(1)", 20),
            filing("10-Q periodic report", "https://sec.example/old", 400),  # over a year ago
        ],
        symbol="MU",
    )
    got = [e for e in basket.timeline(store, "MU", NOW) if e.kind == "filing"]
    assert [e.text for e in got] == [
        "8-K current report: results of operations",
        "10-K <b>annual</b> report",
    ]
    assert got[0].href == "https://sec.example/8k" and got[0].label == "Filing"
    assert got[1].href == ""  # only a web address is kept as a link
    assert basket.timeline(store, "NVDA", NOW) == []  # filed under MU only


def test_the_filter_groups_cover_every_kind_once_and_unknown_means_all(store):
    listed = [k for _, kinds in basket.GROUPS.values() for k in kinds]
    assert sorted(listed) == sorted(basket.KINDS) and len(listed) == len(set(listed))
    assert all(basket.group_of(k) in basket.GROUPS for k in basket.KINDS)
    basket.add_note(store, "MU", "My note.", "2026-11-20T09:00:00")
    store.save_items("filing", [filing("10-Q", "https://sec.example/q", 2)], symbol="MU")
    entries = basket.timeline(store, "MU", NOW)
    assert [e.kind for e in basket.only(entries, "filings")] == ["filing"]
    assert [e.kind for e in basket.only(entries, "mine")] == ["note"]
    assert basket.only(entries, "nonsense") == entries and basket.only(entries, "all") == entries


def test_the_basket_page_filters_by_kind_with_plain_links(client):  # noqa: F811
    page = client.get("/s/ACMEX/basket").text
    nav = page.split('aria-label="Kind of entry"')[1].split("</nav>")[0]
    assert 'href="/s/ACMEX/basket#timeline" aria-current=true class=on>All' in nav
    assert "?kind=filings#timeline" in nav and "?kind=insiders#timeline" in nav
    assert "tl-filing" in page and "tl-insider-buy" in page
    only_filings = client.get("/s/ACMEX/basket?kind=filings").text
    assert "tl-filing" in only_filings and "tl-insider" not in only_filings
    assert '?kind=filings#timeline" aria-current=true class=on>Filings' in only_filings
    assert "Form 4 (insider transaction report)" not in only_filings  # shown as insider trades
    assert client.get("/s/ACMEX/basket?kind=nonsense").text.count("tl-filing") == page.count(
        "tl-filing"
    )  # an unknown kind shows everything


def test_a_kind_with_nothing_says_so_and_a_single_kind_needs_no_filter(client):  # noqa: F811
    token = csrf_of(client)
    client.post("/basket/note", data={"csrf": token, "symbol": "ZZZZ", "text": "Just a note."},
                headers=ORIGIN)  # fmt: skip
    page = client.get("/s/ZZZZ/basket").text
    assert "Kind of entry" not in page and "Just a note." in page  # one kind: no filter
    empty = client.get("/s/ACMEX/basket?kind=analysis").text
    assert "Nothing under “AI analyses” in the basket of ACMEX" in empty
    assert 'href="/s/ACMEX/basket#timeline">Show everything' in empty


# ── the chart with the entries as marks ──────────────────────────────────────────────────────


def test_every_kind_of_entry_has_a_mark_the_chart_can_draw(store):
    from soberbull.dashboard.widgets import MARK_STYLE

    for kind in basket.KINDS:
        entry = basket.Entry("2026-12-01", kind, "", "t", outcome="hit" if kind == "guess" else "")
        assert entry.mark in MARK_STYLE, kind
    assert basket.Entry("2026-12-01", "guess", "", "t").mark == "guess-open"
    assert basket.Entry("2026-12-01", "guess", "", "t", outcome="miss").mark == "guess-miss"


def test_the_basket_page_draws_the_closes_with_a_mark_for_each_entry_and_a_key(client):  # noqa: F811
    page = client.get("/s/ACMEX/basket").text
    chart = page.split('<h2 id="timeline">')[1]
    assert "<svg" in chart and "closing prices" in chart
    assert "insider purchase: Jane Example" in chart  # the tooltip: day, kind, the words
    assert "filing: 8-K current report" in chart and "your thesis:" in chart
    assert "Marks on the days of the entries below:" in chart
    assert chart.index('class="ranges kinds"') < chart.index("<svg")  # the filter is above


def test_the_filter_changes_the_marks_with_the_list(client):  # noqa: F811
    only = client.get("/s/ACMEX/basket?kind=filings").text.split('<h2 id="timeline">')[1]
    assert "filing: 8-K" in only and "insider purchase" not in only.split("</svg>")[0]
    assert "your thesis" not in only.split("</svg>")[0]
    key = only.split("Marks on the days of the entries below:")[1].split("</p>")[0]
    assert "filing" in key and "insider" not in key


def test_without_stored_prices_the_page_says_why_there_is_no_chart(client):  # noqa: F811
    token = csrf_of(client)
    client.post("/basket/note", data={"csrf": token, "symbol": "ZZZZ", "text": "Just a note."},
                headers=ORIGIN)  # fmt: skip
    page = client.get("/s/ZZZZ/basket").text
    assert "No chart: there are no stored prices for ZZZZ yet." in page
    assert "<svg" not in page.split('<h2 id="timeline">')[1] and "Just a note." in page
    empty = client.get("/s/YYYY/basket").text  # nothing at all: the empty state, no chart line
    assert "No chart" not in empty and "Nothing in the basket of YYYY yet" in empty


def test_a_note_and_an_answer_are_marks_too_and_their_text_is_escaped_in_the_tooltip(client):  # noqa: F811
    token = csrf_of(client)
    client.post("/basket/note", data={"csrf": token, "symbol": "ACMEX",
                                      "text": "Watch <script>alert(1)</script> here"},
                headers=ORIGIN)  # fmt: skip
    page = client.get("/s/ACMEX/basket").text
    chart = page.split("<main")[1].split("<svg")[1].split("</svg>")[0]
    today = datetime.now(UTC).strftime("%Y-%m-%d")  # after the last stored close: dated in the text
    assert f"your note: {today}: Watch &lt;script&gt;alert(1)&lt;/script&gt; here" in chart
    assert "<script>" not in page


def test_the_chart_leaves_out_entries_older_than_the_prices_and_their_kind_in_the_key():
    import pandas as pd

    from soberbull.dashboard.basket_view import chart_html

    close = pd.Series(
        [10.0 + i for i in range(80)], index=pd.date_range("2026-09-01", periods=80, freq="D")
    )
    old = basket.Entry("2025-01-05", "insider-buy", "", "long ago")
    new = basket.Entry("2026-10-10", "note", "", "recent")
    html = chart_html("MU", close, [new, old])
    assert "your note: recent" in html and "long ago" not in html and "insider purchase" not in html
    assert chart_html("MU", close, [old]) == ""  # nothing it can show: no empty chart
    assert chart_html("MU", close, []) == ""
    assert "No chart" in chart_html("MU", None, [new])
