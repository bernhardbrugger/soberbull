"""The overview's top: a verdict per symbol, what is coming up, a reading per context line."""

from __future__ import annotations

from datetime import date

from soberbull import glance, morning
from soberbull.dashboard.glance_view import SHOW_MAX, coming_up_html, context_cards, glance_html


def digest() -> morning.Digest:
    d = morning.Digest(generated="2026-11-19T08:00:00+00:00")
    d.rows = [
        {"symbol": "AAA", "close": 10.0, "ret1": 0.01, "ret5": 0.02},
        {"symbol": "BBB", "close": 71.4, "ret1": -0.052, "ret5": -0.011},
        {"symbol": "CCC", "close": 5.0, "ret1": 0.0, "ret5": 0.0},
    ]
    d.add("attention", "BBB: tripwire of your thesis fired", "BBB", "BBB: tripwire fired")
    d.add("attention", "BBB: tripwire two", "BBB", "BBB: tripwire fired")
    d.add("attention", "BBB fell 5.2%", "BBB", "BBB fell 5.2%", why=True)
    d.add("info", "CCC filed an 8-K", "CCC", "CCC: filed an 8-K")
    d.add("routine", "AAA: 13F", "AAA", "AAA: 13F")
    return d


def test_each_symbol_gets_one_verdict_and_the_ones_to_look_at_come_first():
    g = glance.glances(digest())
    assert [(x.symbol, x.status) for x in g] == [("BBB", "look"), ("CCC", "check"), ("AAA", "fine")]
    assert g[0].reasons == ["Tripwire fired (2×)", "Fell 5.2%"] and g[0].why
    assert g[1].reasons == ["Filed an 8-K"] and not g[2].reasons
    assert (
        glance.sentence(g) == "1 of 3 needs a look: BBB. Worth a glance: CCC. AAA looks ordinary."
    )
    assert glance.sentence([]) == ""
    quiet = [glance.Glance("X", "fine"), glance.Glance("Y", "fine")]
    assert glance.sentence(quiet) == "Everything looks ordinary."


def test_the_cards_say_the_verdict_in_words_and_offer_the_why_question():
    html = glance_html(glance.glances(digest()))
    assert "Your stocks" in html and 'class="gpill look">Look<' in html
    assert 'class="gpill check">Glance<' in html and 'class="gpill fine">Fine<' in html
    assert (
        "/explore?symbol=BBB&amp;run=1#result" in html
        and "/explore?symbol=AAA&amp;run=1#result" not in html
    )
    assert "Nothing unusual today." in html and "5 days −1.1%" in html


def test_many_quiet_symbols_are_folded_into_one_line():
    items = [glance.Glance(f"S{i}", "fine") for i in range(12)]
    html = glance_html(items)
    assert html.count('class="gcard') == SHOW_MAX
    assert "4 more look ordinary: S8, S9, S10, S11." in html


def test_next_results_are_estimated_from_a_companys_own_reports_and_say_so():
    d = date
    # reports about a quarter apart: the next one is the latest plus the usual gap
    assert glance.expected_results(
        [d(2026, 2, 1), d(2026, 5, 3), d(2026, 8, 2)], d(2026, 11, 1)
    ) == d(2026, 11, 1)
    assert glance.expected_results([d(2026, 8, 2)], d(2026, 9, 1)) == d(2026, 11, 1)  # 91 days
    assert glance.expected_results([], d(2026, 9, 1)) is None
    assert glance.expected_results([d(2024, 1, 1)], d(2026, 9, 1)) is None  # long out of date
    # irregular gaps (not a reporting cycle) fall back to a quarter
    assert glance.expected_results([d(2026, 6, 1), d(2026, 6, 20)], d(2026, 7, 1)) == d(2026, 9, 19)


def test_coming_up_lists_dates_soonest_first_and_marks_estimates():
    items = [
        glance.Ahead(date(2026, 12, 20), "Review your MU thesis", "review", False, "/journal"),
        glance.Ahead(
            date(2026, 11, 30), "HOOLI: next quarterly results", "earnings", True, "/s/HOOLI"
        ),
    ]
    html = coming_up_html(sorted(items, key=lambda a: a.when), date(2026, 11, 19))
    assert html.index("in 11 days") < html.index("in 31 days")
    assert html.count(">estimate</span>") == 1 and "it is not an announced date" in html
    assert "Nothing dated" in coming_up_html([], date(2026, 11, 19))
    assert glance.when_words(date(2026, 11, 19), date(2026, 11, 19)) == "today"
    assert glance.when_words(date(2026, 11, 20), date(2026, 11, 19)) == "tomorrow"


def test_a_context_line_gets_a_short_reading_only_where_the_data_carry_one():
    v = glance.verdict
    assert v({"series": "treasury:10Y-2Y", "value": -0.3}) == ("inverted", "bad")
    assert v({"series": "treasury:10Y-2Y", "value": 0.3}) == ("normal shape", "ok")
    assert v({"series": "polymarket:x", "unit": "% chance of Yes", "value": 80}) == ("likely", "")
    assert v({"series": "fng:crypto", "value": 11.0}) is None  # the value names its band already
    rate = {"series": "nyfed:SOFR", "unit": "%", "group": "Interest rates", "value": 3.9}
    assert v({**rate, "change_text": "+0.03 points vs 2026-11-18"}) == ("higher than before", "")
    assert v({**rate, "change_text": "+0.00 points vs 2026-11-18"}) == ("unchanged", "")
    assert v({**rate, "change_text": "-0.02 points vs 2026-11-18"}) == ("lower than before", "")
    assert v({"series": "wikipedia:Bitcoin", "unit": "views a day", "value": 5.0}) is None


def test_the_context_cards_keep_the_meaning_as_a_tooltip_and_show_the_direction():
    macro = [
        {
            "label": "Yield curve", "group": "Interest rates", "display": "0.3 points",
            "meaning": "Below zero the curve is inverted.", "change_short": "+0.01 points",
            "change_text": "+0.01 points vs d", "series": "treasury:10Y-2Y", "value": 0.3,
        }
    ]  # fmt: skip
    html = context_cards(macro)
    assert '<p class="grp">Interest rates</p>' in html and 'class="ctxcard"' in html
    assert 'data-tip="Below zero the curve is inverted."' in html and "▲ +0.01 points" in html
    assert ">normal shape<" in html and "Change is against the previous reading." in html


def test_the_closest_tripwires_say_how_far_the_price_is_from_each_line():
    from soberbull import journal

    def view(symbol: str, rules: list) -> journal.ThesisView:
        return journal.ThesisView(
            id=1, symbol=symbol, created="2026-10-01T00:00:00", text="t", status="open", rules=rules
        )

    near = journal.RuleState("loss", "20% under entry", False, "", 66.0, 71.4)
    far = journal.RuleState("below", "below 30", False, "", 30.0, 71.4)
    above = journal.RuleState("above", "above 75", False, "", 75.0, 71.4)
    fired = journal.RuleState("below", "below 80", True, "", 80.0, 71.4)
    unknown = journal.RuleState("below", "below 50", None, "", None, None)
    found = glance.watch([view("MU", [near, far, above, fired, unknown])])
    assert [round(w.gap * 100, 1) for w in found] == [5.0, 7.6]  # 'far' is beyond 30%, fired is out
    assert "MU: a rise of 5.0% would trip your tripwire at 75.00" in found[0].text
    assert "a further fall of 7.6%" in found[1].text
    closed = journal.ThesisView(
        id=2, symbol="X", created="2026-10-01T00:00:00", text="t", status="closed", rules=[near]
    )
    assert glance.watch([closed]) == []
    html = coming_up_html([], date(2026, 11, 19), found)
    assert "Closest to a tripwire" in html and "Not a forecast that it gets there" in html
