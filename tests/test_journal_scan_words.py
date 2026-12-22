"""The Journal and Scan pages say what the stored data say, in plain words."""

from __future__ import annotations

from soberbull import journal
from soberbull import scan as scan_mod
from soberbull.dashboard import journal_view, scan_view


def view(**kw) -> journal.ThesisView:
    base = dict(
        id=1, symbol="ACME", created="2026-10-05T10:00:00", text="why", status="open",
        entry_price=82.5, age_days=45, last_day="2026-11-18", fresh=True, start_price=82.5,
        end_price=71.4, change=-0.135, bench_name="DEMO", bench_change=0.013,
    )  # fmt: skip
    base.update(kw)
    return journal.ThesisView(**base)


def test_a_thesis_says_how_it_went_against_its_benchmark():
    text = journal_view.since_sentence(view())
    assert "ACME is down 13.5% since you wrote this (82.50 → 71.40)" in text
    assert "14.8 points behind its benchmark" in text or "14.7 points behind" in text
    assert "No close after" in journal_view.since_sentence(view(change=None, fresh=False))
    assert "No prices are stored" in journal_view.since_sentence(
        view(change=None, last_day=None, fresh=False)
    )


def test_tripwires_read_as_states_and_say_look_again_not_sell():
    v = view(
        rules=[
            journal.RuleState("below", "closes at or below 75", True, "last close 71.40"),
            journal.RuleState("loss", "closes 20% under entry", False),
            journal.RuleState("filing", "a filing with 8-K", None),
        ]
    )
    html = journal_view.thesis_body(v)
    assert "1 of 3 tripwires tripped: that says look again, not sell." in html
    assert "tripped" in html and "quiet" in html and "cannot tell yet" in html
    assert "Written 2026-10-05 at 82.50" in html


def look(n: int, p: float, q: float) -> journal.Look:
    return journal.Look("ACME", "filings", 5, n, 0.01, p, q, "2026-11-01")


def test_the_ledger_is_a_sentence_and_names_what_does_not_count():
    looks = [look(10, 0.393, 1.0), look(1, 1.0, 1.0), look(12, 0.01, 0.01), look(12, 0.04, 0.2)]
    html = journal_view.ledger_html(looks, 30, variants=2)
    assert "you asked 4 questions of the data" in html and "about 0.2 of them" in html
    assert "2 did" in html and "1 still stand out" in html
    assert "too few events to say anything" in html
    assert "stands out even after correcting" in html
    assert "ordinary once you count your other looks" in html
    assert "2 exploratory variants" in html and "Why count the questions?" in html


def test_scan_coverage_says_what_a_partial_read_means():
    text = scan_view.coverage_sentence(160, 107, ["2026-11-12"], 4)
    assert "107 of 160 insider reports have been read (67%), over 4 filing days." in text
    assert "53 are still unread and 1 business day were never listed" in text
    assert "treat every count as “at least”" in text
    assert "Everything listed was read" in scan_view.coverage_sentence(10, 10, [], 1)
    assert "Nothing has been read yet" in scan_view.coverage_sentence(0, 0, [], 0)


def candidate(symbol: str, total: float, n: int) -> scan_mod.Candidate:
    people = [
        {"owner": f"P{i}", "role": "Chief Executive Officer", "value": total / n, "filed": "d"}
        for i in range(n)
    ]
    return scan_mod.Candidate(
        symbol, f"{symbol} Inc", people, total, "2026-11-10", "2026-11-12", 1, False
    )


def result(key: str, cands: list[scan_mod.Candidate]) -> scan_mod.ScanResult:
    return scan_mod.ScanResult(
        scan_mod.PRESETS[key], "2026-11-05", "2026-11-19", cands, 17, 11, 160, 107, [], 0, 0
    )


def test_companies_found_by_several_filters_are_listed_once_with_every_reason():
    a, b = candidate("WAYN", 195_000, 3), candidate("WAYN", 150_000, 2)
    found = scan_view.group_by_company(
        [result("cluster-buy", [a]), result("officer-buy", [b, candidate("UMBR", 820_000, 1)])]
    )
    assert [e["candidate"].symbol for e in found] == ["UMBR", "WAYN"]
    wayn = found[1]
    assert wayn["filters"] == ["Several insiders buying", "CEO or CFO buying"]
    assert len(wayn["candidate"].insiders) == 3
    html = scan_view.company_card(wayn)
    assert "3 insiders bought about $195,000" in html and "CEO or CFO buying" in html


def test_a_filter_is_described_in_a_sentence_and_the_exact_text_stays():
    html = scan_view.filter_html(result("cluster-buy", [candidate("WAYN", 195_000, 3)]))
    assert "3 or more insiders bought on the open market within 14 days" in html
    assert "1 company meets it: WAYN Inc." in html and "11 of them bought shares" in html
    assert "The exact result text" in html
    none = scan_view.filter_html(result("large-buy", []))
    assert "No company meets it in this window." in none
