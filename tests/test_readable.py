from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from starlette.testclient import TestClient

from soberbull import morning, readable
from soberbull.connectors import series as cs
from soberbull.connectors.base import InsiderTrade, NewsItem
from soberbull.dashboard import create_app
from soberbull.profile import parse
from soberbull.store import Store

from .test_dashboard import BASE, TOKEN, OfflineProviders, vault  # noqa: F401
from .test_morning import NOW, bars

# ── names, units and meaning for every series ───────────────────────────────────────────────

ALL_SERIES = (
    [f"nyfed:{k}" for k in cs.NYFED_SERIES]
    + [f"treasury:{t}" for t in cs.TENOR_COLUMNS]
    + ["treasury:10Y-2Y", "treasury:30Y-3M"]
    + [f"eurostat:{k}" for k in cs.EUROSTAT_SERIES]
    + [f"cftc:{m}" for m in cs.COT_MARKETS]
    + [f"cftc:GOLD.{m}" for m in cs.COT_MEASURES]
    + [f"fred:{k}" for k in readable.FRED]
    + ["fng:crypto", "wikipedia:Micron_Technology", "EXR/D.USD.EUR.SP00.A"]
    + ["polymarket:another-fed-rate-hike-in-2026", "kalshi:KXFED-26DEC-T4.00"]
)


@pytest.mark.parametrize("sid", ALL_SERIES)
def test_every_known_series_has_a_plain_label_a_group_and_a_unit(sid):
    info = readable.series_info(sid)
    assert info.label and info.group in readable.GROUP_ORDER and info.group != "Other", sid
    assert sid not in info.label and "_" not in info.label.replace("Prediction market", "")
    assert info.unit or info.group == "Currencies", sid  # a number without a unit says little
    assert info.meaning or info.group == "Currencies" or sid.startswith("fred:"), sid


def test_the_series_of_the_overview_are_readable():
    shown = {
        "EXR/D.USD.EUR.SP00.A": ("USD per euro (ECB reference rate)", 1.0989, "1.0989"),
        "nyfed:SOFR": ("SOFR, the overnight US borrowing rate", 3.93, "3.93%"),
        "nyfed:EFFR_TARGET_UPPER": ("Fed target range, upper bound", 4.0, "4%"),
        "treasury:10Y": ("US Treasury yield, 10 years", 5.1, "5.1%"),
        "treasury:10Y-2Y": ("Yield curve: 10 years minus 2 years", 0.3, "0.3 points"),
        "fng:crypto": ("Crypto fear and greed index", 11.0, "11 of 100 (extreme fear)"),
        "wikipedia:Micron_Technology": (
            "Wikipedia readers: Micron Technology", 1374.0, "1,374 views a day",
        ),
        "cftc:ES": (
            "S&P 500 futures: net position of large speculators", -138634.0,
            "−138,634 contracts",
        ),
    }  # fmt: skip
    for sid, (label, value, display) in shown.items():
        info = readable.series_info(sid)
        assert info.label == label, sid
        assert readable.format_value(info, value) == display, sid


def test_the_fear_and_greed_bands_and_an_unknown_series():
    info = readable.series_info("fng:crypto")
    words = {10: "extreme fear", 30: "fear", 50: "neutral", 60: "greed", 90: "extreme greed"}
    for value, word in words.items():
        assert readable.format_value(info, value).endswith(f"({word})")
    odd = readable.series_info("somesource:Some_Thing")
    assert odd.group == "Other" and odd.label == "somesource:Some Thing"[:60] or odd.label
    assert readable.format_change("+0.03 points vs 2026-11-14") == (
        "+0.03 points since the previous reading"
    )
    assert readable.format_change(None) == "" and readable.format_change("") == ""


# ── what a filing is ────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "title, tier, form, phrase",
    [
        ("8-K current report: results of operations (earnings); financial statements and "
         "exhibits", "attention", "8-K", "reported quarterly results (earnings)"),
        ("8-K current report: non-reliance on previously issued financials", "attention", "8-K",
         "no longer be relied on"),
        ("8-K current report: departure or appointment of directors or officers", "attention",
         "8-K", "director or officer joined or left"),
        ("8-K current report: entry into a material agreement", "info", "8-K",
         "major new agreement"),
        ("8-K current report: Regulation FD disclosure; financial statements and exhibits",
         "routine", "8-K", "routine disclosure"),
        ("8-K current report", "info", "8-K", "a current report"),
        ("8-K: Results", "info", "8-K", "a current report"),
        ("Form 4 (insider transaction report)", "routine", "Form 4", "insider report"),
        ("Form 144 (notice of proposed sale of restricted stock)", "info", "Form 144",
         "an insider may sell"),
        ("10-K periodic report", "info", "10-K", "annual report"),
        ("10-Q periodic report", "info", "10-Q", "quarterly report"),
        ("13F-HR", "routine", "13F", "not news about the company"),
        ("SC 13G (something)", "info", "13D/G", "check who filed it"),
        ("DEF 14A", "routine", "DEF", "routine filing"),
        ("S-8", "routine", "S-8", "routine filing"),
        ("S-3 (registration)", "info", "S-3", "offering shares"),
        ("Something unusual", "info", "", "Something unusual"),
    ],
)  # fmt: skip
def test_a_filing_is_read_in_plain_words(title, tier, form, phrase):
    note = readable.classify_filing(title)
    assert (note.tier, note.form) == (tier, form), title
    assert phrase in note.plain


def test_an_officer_is_named_by_title():
    assert readable.is_officer("Chief Executive Officer") and readable.is_officer("EVP, CFO")
    assert not readable.is_officer("Director") and not readable.is_officer("")


# ── the brief puts things in tiers ──────────────────────────────────────────────────────────

TEXT = (
    '[defaults]\nprovider = "alphavantage"\n[watchlists]\nsemis = ["MU", "NVDA"]\n'
    '[collect]\nmacro = ["nyfed:EFFR_TARGET_UPPER", "treasury:10Y-2Y", "fng:crypto"]\n'
)


def filing(title: str, n: int, hours: int = 5) -> NewsItem:
    return NewsItem(title, "sec.gov", f"https://sec.test/{n}", NOW - timedelta(hours=hours), "sec")


@pytest.fixture
def desk_store(tmp_path):
    s = Store(tmp_path / "t.sqlite")
    yesterday = NOW - timedelta(days=1)
    s.save_bars("alphavantage", "MU", bars(yesterday, -0.10))
    s.save_bars("alphavantage", "NVDA", bars(yesterday, 0.002, seed=2))
    run = s.start_run("prices", NOW.isoformat(timespec="seconds"))
    s.finish_run(run)
    yield s
    s.close()


def trade(code, owner, role, acc, day="2026-11-02"):
    return InsiderTrade(
        acc, "MU", owner, role, code, day, day, 100, 10.0, 1000.0, code in "PA", False, 500, ""
    )


def test_form_4_reports_become_one_line_that_says_what_is_in_them(desk_store):
    s = desk_store
    s.save_items("filing", [filing("Form 4 (insider transaction report)", i) for i in range(4)],
                 symbol="MU")  # fmt: skip
    d = morning.build(s, parse(TEXT), NOW)
    (line,) = [i for i in d.items if "insider report" in i["text"]]
    assert line["tier"] == "routine"
    assert "4 insider reports filed (details not collected)" in line["text"]
    assert not any("insider report" in a for a in d.alerts)  # set aside, not raised
    assert "Routine, set aside:" in d.render()
    s.save_insiders([trade("A", "Ann", "CFO", "a1"), trade("F", "Bo", "CEO", "a2")])
    d = morning.build(s, parse(TEXT), NOW)
    (line,) = [i for i in d.items if "insider report" in i["text"]]
    assert line["tier"] == "routine" and "all routine (awards, tax withholding" in line["text"]
    s.save_insiders([trade("P", "Cy", "Director", "a3"), trade("S", "Di", "Director", "a4")])
    d = morning.build(s, parse(TEXT), NOW)
    (mu,) = [i for i in d.items if "insider reports" in i["text"]]
    assert mu["tier"] == "info"
    assert "1 open-market purchase(s) and 1 open-market sale(s)" in mu["text"]


def test_earnings_need_attention_and_a_13f_is_not_news_about_the_company(desk_store):
    s = desk_store
    s.save_items("filing", [
        filing("8-K current report: results of operations (earnings); financial statements and "
               "exhibits", 1),
        filing("13F-HR", 2),
        filing("8-K current report: Regulation FD disclosure", 3),
        filing("10-Q periodic report", 4),
    ], symbol="NVDA")  # fmt: skip
    d = morning.build(s, parse(TEXT), NOW)
    tiers = {i["text"]: i["tier"] for i in d.items if i["symbol"] == "NVDA"}
    assert tiers[f"NVDA filed 8-K on {(NOW - timedelta(hours=5)):%Y-%m-%d}: "
                 "reported quarterly results (earnings)"] == "attention"  # fmt: skip
    assert sorted(tiers.values()) == ["attention", "info", "routine", "routine"]
    assert any("13F" in t and "not news about the company" in t for t in tiers)
    assert d.summary.startswith("1 thing needs your attention: NVDA: reported quarterly results")
    # information: the 10-Q and MU's 10% fall (a watched, not held, symbol)
    assert "2 routine item(s) set aside" in d.summary and "2 more for information" in d.summary
    assert d.alerts == [
        i["text"] for i in d.items if i["tier"] != "routine"
    ]  # old list: no routine


def test_the_summary_when_there_is_nothing_to_look_at(tmp_path):
    s = Store(tmp_path / "q.sqlite")
    s.save_bars("alphavantage", "NVDA", bars(NOW - timedelta(days=1), 0.002, seed=2))
    d = morning.build(s, parse(TEXT.replace('"MU", ', "")), NOW)
    assert d.summary == "Nothing new needs your attention."
    assert (
        "Nothing new needs your attention." in d.render()
        and "Needs your attention" not in d.render()
    )
    s.close()


def test_a_move_on_something_you_hold_needs_attention_on_a_watched_one_it_is_information(
    desk_store,
):
    watched = morning.build(desk_store, parse(TEXT), NOW)
    (move,) = [i for i in watched.items if "fell" in i["text"]]
    assert move["tier"] == "info" and "a much bigger move than usual" in move["text"]
    held = parse(TEXT + "[portfolio.positions]\nMU = { shares = 3 }\n")
    (move,) = [i for i in morning.build(desk_store, held, NOW).items if "fell" in i["text"]]
    assert move["tier"] == "attention" and move["short"] == "MU fell 10%"


def test_an_officer_purchase_needs_attention_a_directors_is_for_information(desk_store):
    desk_store.save_insiders([trade("P", "Jane Doe", "CFO", "b1", "2026-11-01")])
    desk_store.save_insiders([trade("P", "Kim Lee", "Director", "b2", "2026-11-02")])
    d = morning.build(desk_store, parse(TEXT), NOW)
    tiers = {("CFO" in i["text"]): i["tier"] for i in d.items if "bought" in i["text"]}
    assert tiers == {True: "attention", False: "info"}


def test_a_failed_collection_says_which_target_and_why(tmp_path):
    s = Store(tmp_path / "f.sqlite")
    run = s.start_run("news", NOW.isoformat(timespec="seconds"))
    s.log_item(run, "news", "alphavantage", "MU", "failed", "HTTP 429")
    s.log_item(run, "prices", "alphavantage", "AMD", "failed", "no key")
    s.log_item(run, "prices", "alphavantage", "NVDA", "ok")
    s.finish_run(run)
    d = morning.build(s, parse(TEXT), NOW)
    text = next(w for w in d.warnings if "target(s) failed" in w)
    assert "2 target(s) failed in the last collection: news for MU from Alpha Vantage: " in text
    assert "asked too often" in text  # HTTP 429 in words
    assert "prices for AMD from Alpha Vantage: no key." in text
    assert "NVDA" not in text and "(see Runs)" in text
    s.close()


def test_the_context_lines_are_labelled_in_the_text_brief(desk_store):
    day = pd.to_datetime(["2026-11-02", "2026-11-03"])
    desk_store.save_macro(
        "nyfed", "EFFR_TARGET_UPPER", pd.DataFrame({"value": [4.0, 4.0]}, index=day)
    )
    desk_store.save_macro("treasury", "10Y-2Y", pd.DataFrame({"value": [0.29, 0.3]}, index=day))
    desk_store.save_macro("fng", "crypto", pd.DataFrame({"value": [12.0, 11.0]}, index=day))
    text = morning.build(desk_store, parse(TEXT), NOW).render()
    assert "Context\n  Interest rates" in text
    assert "Fed target range, upper bound: 4% (+0.00 points since the previous reading)" in text
    assert "Yield curve: 10 years minus 2 years: 0.3 points (+0.01 points since" in text
    assert "Crypto fear and greed index: 11 of 100 (extreme fear)" in text
    assert "EFFR_TARGET_UPPER" not in text and "nyfed:" not in text


# ── the Overview ────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def page(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    path = tmp_path / "ov.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    s = Store(path)
    real = datetime.now(UTC)
    s.save_bars("alphavantage", "MU", bars(real - timedelta(days=1), 0.002, n=100))
    s.save_items("filing", [
        NewsItem("8-K current report: results of operations (earnings)", "sec.gov", "https://s/1",
                 real - timedelta(hours=3), "sec"),
        NewsItem("13F-HR", "sec.gov", "https://s/2", real - timedelta(hours=3), "sec"),
        *[NewsItem("Form 4 (insider transaction report)", "sec.gov", f"https://s/f{i}",
                   real - timedelta(hours=3), "sec") for i in range(3)],
    ], symbol="MU")  # fmt: skip
    day = pd.to_datetime([(real - timedelta(days=2)).date(), (real - timedelta(days=1)).date()])
    s.save_macro("nyfed", "EFFR_TARGET_UPPER", pd.DataFrame({"value": [4.0, 4.0]}, index=day))
    s.save_macro("fng", "crypto", pd.DataFrame({"value": [12.0, 11.0]}, index=day))
    run = s.start_run("prices", real.isoformat(timespec="seconds"))
    s.finish_run(run)
    s.close()
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (
        'store = false\n[defaults]\nprovider = "alphavantage"\n[watchlists]\nsemis = ["MU"]\n'
        '[collect]\nmacro = ["nyfed:EFFR_TARGET_UPPER", "fng:crypto"]\n'
    )
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def test_the_overview_starts_with_a_sentence_and_sorts_what_changed(page):
    html = page.get("/").text
    marks = ("<h2>Your stocks</h2>", "1 of 1 needs a look: MU.", "<h2>What changed</h2>",
             "class=\"chg look\"", "Routine, set aside (")  # fmt: skip
    order = [html.index(x) for x in marks]
    assert order == sorted(order)
    plain_html = re.sub(r'<span class="term"[^>]*>(.*?)</span>', r"\1", html)  # tooltips off
    assert "Reported quarterly results (earnings)" in html and "8-K filed" in plain_html
    assert 'class="crow attention"' in html
    assert "MU: 3 insider reports filed (details not collected)" in html  # three lines, one
    assert html.count("insider reports filed") == 1 and "Form 4 (insider" not in html
    assert "not news about the company" in html  # the 13F is set aside, with the reason


def test_the_overview_context_has_labels_units_groups_and_meaning(page):
    html = page.get("/").text
    assert html.index("Fed target range") < html.index("Crypto fear and greed")  # rates first
    brief = page.get("/brief").text  # the brief has room for a heading per group
    assert '<p class="grp">Interest rates</p>' in brief and '<p class="grp">Mood and' in brief
    assert "Fed target range, upper bound" in html and ">4%<" in html
    assert "Crypto fear and greed index" in html and "11 of 100 (extreme fear)" in html
    assert "0 is extreme fear, 100 extreme greed" in html  # one line of meaning under the label
    assert "EFFR_TARGET_UPPER" not in html and "nyfed:" not in html and "fng:crypto" not in html


def test_the_overview_names_what_is_not_set_up_and_what_that_costs(page):
    html = page.get("/").text
    assert "<h2>Not set up yet</h2>" in html and "Alpha Vantage key" in html
    assert "without it, no prices (alphavantage)" in html
    assert "source(s) need setup" not in html
    brief = page.get("/brief").text
    assert "<h2>What changed</h2>" in brief and "Needs attention" in brief and "grp" in brief


def test_setup_is_collapsed_when_prices_exist_and_the_context_says_what_a_change_is_against(page):
    html = page.get("/").text
    assert '<details class="src"><summary>' in html  # prices exist: the missing keys stay folded
    assert "optional setting(s) missing: what each one unlocks" in html
    assert "Change is against the previous reading." in html
    assert "+0.00 points" in html and "points since the previous reading" not in html  # one caption


def test_setup_opens_by_itself_when_nothing_has_prices_yet():
    from soberbull.dashboard.parts import setup_html
    from soberbull.registry import specs

    assert '<details class="src" open>' in setup_html(specs(), essential=True)


def test_changes_are_short_in_tables_and_explicit_in_text():
    assert readable.change_short("+0.03 points vs 2026-11-14") == "+0.03 points"
    assert readable.change_short(None) == "" and readable.change_short("-0.2% vs x") == "-0.2%"


# ── a symbol's own page ─────────────────────────────────────────────────────────────────────


def test_a_days_move_is_put_into_words_with_the_number_in_the_tooltip():
    assert readable.move_words(0.4)[0] == "an ordinary day"
    assert readable.move_words(-1.7)[0] == "a little larger than usual"
    assert readable.move_words(-2.5)[0] == "a much larger move than usual"
    assert readable.move_words(3.2)[0] == "an extremely large move for this stock"
    words, tip = readable.move_words(-3.2)
    assert "z = -3.2" in tip and "typical daily moves" in tip
    assert readable.move_words(None)[0] == "no judgement yet"


def test_the_checks_are_read_as_sentences():
    from soberbull.analytics.checks import CheckResult

    cp = CheckResult("change_point", "Change in the average return", "t = -2.5", False)
    assert readable.check_plain(cp) == "No clear shift in the average daily return"
    assert "has shifted" in readable.check_plain(CheckResult("change_point", "x", "", True))
    cb = CheckResult(
        "correlation_break", "Co-movement", "z", False, data={"recent": 0.02, "base": -0.01}
    )
    assert readable.check_plain(cb, "SMH") == (
        "Still moves with SMH as before (correlation 0.02 over the last 20 days, -0.01 before)"
    )
    assert readable.check_plain(
        CheckResult("correlation_break", "x", "", True, data={"recent": 0.9, "base": 0.2}), "SMH"
    ).startswith("Moves differently from SMH than it used to")
    vol = CheckResult(
        "volatility_regime", "x", "", True, data={"annualised": 31.0, "percentile": 0.99}
    )
    assert readable.check_plain(vol) == (
        "Its swings are unusually large: 31% a year, more than 99% of its earlier 20-day periods"
    )
    calm = CheckResult(
        "volatility_regime", "x", "", False, data={"annualised": 18.0, "percentile": 0.5}
    )
    assert readable.check_plain(calm) == "Its swings are normal for this stock (18% a year)"
    assert readable.check_plain(CheckResult("range_profile", "x", "", False)).startswith(
        "Daily moves"
    )


def test_the_insiders_become_one_sentence():
    p = {"code": "P", "value": 82400.0, "planned": False}
    s1 = {"code": "S", "value": 475500.0, "planned": True}
    s2 = {"code": "S", "value": 285000.0, "planned": False}
    assert readable.insider_summary_sentence([]).startswith("No open-market purchases or sales")
    assert readable.insider_summary_sentence([p, s1, s1]) == (
        "In the last 90 days insiders made 1 purchase ($82,400) and 2 sales ($951,000, all "
        "pre-arranged)."
    )
    assert "1 of them pre-arranged" in readable.insider_summary_sentence([s1, s2])


def test_an_event_study_gets_a_plain_headline(tmp_path):
    from soberbull import commands

    from .test_event_study import LATE, PROFILE, SPACED, seeded

    store = seeded(tmp_path, SPACED, jump=0.03)
    head = commands.study_headline(store, PROFILE, "MU", "filings", LATE)
    assert head.startswith("After 12 past filings, MU did on average +")
    assert "more than chance usually produces" in head and "not a finding" in head
    assert store.hypotheses_since("1970-01-01") == []  # reading a headline is not a look
    few = commands.study_headline(
        seeded(tmp_path / "x", SPACED[:5], jump=0.03), PROFILE, "MU", "filings", LATE
    )
    assert few.startswith("Only 5 past filings could be measured: too few to say anything")
    quiet = seeded(tmp_path / "y", SPACED, jump=0.0)
    assert "Chance alone produces a result like this easily" in commands.study_headline(
        quiet, PROFILE, "MU", "filings", LATE
    )
    assert commands.study_headline(store, PROFILE, "MU", "insiders", LATE).startswith(
        "No open-market"
    )
    assert (
        commands.study_headline(store, PROFILE, "ZZZ", "filings", LATE)
        == "No price history stored."
    )
    store.close()


def test_the_symbol_page_speaks_plainly(tmp_path, monkeypatch, vault):  # noqa: F811
    from soberbull import journal

    from .test_layout import NOW as _NOW  # noqa: F401

    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    path = tmp_path / "sym.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    s = Store(path)
    real = datetime.now(UTC)
    s.save_bars("alphavantage", "MU", bars(real - timedelta(days=1), -0.10, n=250))
    s.save_items("filing", [
        NewsItem("8-K current report: results of operations (earnings)", "sec.gov", "https://s/1",
                 real - timedelta(hours=3), "sec"),
        NewsItem("13F-HR", "sec.gov", "https://s/2", real - timedelta(days=2), "sec"),
    ], symbol="MU")  # fmt: skip
    day = (real - timedelta(days=9)).strftime("%Y-%m-%d")
    s.save_insiders([
        InsiderTrade("0001-26-000001", "MU", "Jane <b>Doe</b>", "Chief Financial Officer", "P", day,
                     day, 1000, 82.4, 82400.0, True, False, 9000, ""),
        InsiderTrade("0001-26-000002", "MU", "Joe Roe", "CEO", "S", day, day, 500, 95.0, 47500.0,
                     False, True, 900, ""),
    ])  # fmt: skip
    journal.write_thesis(
        s, "MU", "Memory upcycle", 85.0, None, ["below:1000"], real - timedelta(days=30)
    )
    s.close()
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (
        'store = false\n[defaults]\nprovider = "alphavantage"\n[watchlists]\nw = ["MU"]\n'
    )
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    html = c.get("/s/MU").text
    marks = ('class="chartbox"', "<h2>What changed</h2>", "<h2>Is anything unusual?</h2>",
             "After past events")  # fmt: skip
    order = [html.index(x) for x in marks]
    assert order == sorted(order)  # where it stands (the chart), then what changed, then the rest
    plain = re.sub(r'<span class="term"[^>]*>(.*?)</span>', r"\1", html)  # tooltips off
    changed = plain.split("<h2>What changed</h2>")[1].split("</section>")[0]
    assert changed.count('class="crow attention"') == 4
    for title in ("Your tripwire fired", "Insider purchase", "Fell 10", "Reported quarterly"):
        assert f'<div class="ctitle">{title}' in changed, title
    assert "a much larger move than usual" in html or "an extremely large move" in html
    assert ">z -" not in html and 'title="z = -' in html  # the number survives, in the tooltip
    sentence = "In the last 90 days insiders made 1 purchase ($82,400) and 1 sale ($47,500, "
    assert sentence + "all pre-arranged)." in html
    assert "pre-arranged plan" in html and "Rule 10b5-1 plan: scheduled in advance" in html
    assert (
        "reported 0 day(s) later" in html and "10b5-1 plan]" not in html and "filed +" not in html
    )
    assert "Jane &lt;b&gt;Doe&lt;/b&gt;" in html and "<b>Doe</b>" not in html  # third-party text
    assert "Reported quarterly results (earnings)" in html
    assert "not news about the company" in html  # the 13F, in plain words
    assert "Is anything unusual?" in html and "swings" in html.lower()
    assert "After insider purchases:" in html and "After filings:" in html


def test_two_tripwires_of_one_thesis_read_as_one_phrase_with_a_count():
    from soberbull.morning import Digest, _summary

    d = Digest(generated="2026-11-19T00:00:00+00:00")
    for text in ("ACMEX: tripwire #1 fired: below 75", "ACMEX: tripwire #1 fired: filing 8-K"):
        d.add("attention", text, "ACMEX", "ACMEX: tripwire of your thesis fired")
    d.add("attention", "ACMEX fell 5.2%", "ACMEX", "ACMEX fell 5.2%")
    assert _summary(d) == (
        "3 things need your attention: ACMEX: tripwire of your thesis fired (2\u00d7); "
        "ACMEX fell 5.2%."
    )


def test_only_a_big_move_carries_the_why_flag(desk_store):
    d = morning.build(desk_store, parse(TEXT), NOW)
    flagged = [i["text"] for i in d.items if i["why"]]
    assert len(flagged) == 1 and flagged[0].startswith("MU fell")  # not the filings or tripwires
    assert all(i["why"] is False for i in d.items if "fell" not in i["text"])


def test_only_the_fear_and_greed_gauge_gets_band_words_not_every_value_out_of_100():
    """A screenshot showed 'Google searches: Acme Robotics: 61 of 100 (greed)': any series with
    the unit 'of 100' was read as the mood gauge."""
    fng = readable.format_value(readable.series_info("fng:crypto"), 61.0)
    searches = readable.format_value(readable.series_info("google-trends:Acme_Robotics"), 61.0)
    assert fng == "61 of 100 (greed)" and searches == "61 of 100"


def test_a_number_that_rounds_to_zero_has_no_direction():
    """A screenshot showed '5 days -0.0%'. A sign on zero says the price went somewhere."""
    assert readable.signed(-0.0004 * 100, 1) == "0.0" and readable.signed(0.04, 1) == "0.0"
    assert readable.signed(-0.0, 2) == "0.00" and readable.signed(0.0, 0) == "0"
    assert readable.signed(1.234, 1) == "+1.2" and readable.signed(-1.26, 1) == "-1.3"
    assert readable.signed(-0.05, 1) == "-0.1" and readable.signed(-0.049, 1) == "0.0"
