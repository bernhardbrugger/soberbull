from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from mcp import Client

from soberbull import cli, collector, scan
from soberbull.connectors import scan as cscan
from soberbull.connectors.base import ConnectorError, InsiderTrade
from soberbull.profile import parse
from soberbull.store import Store

from .test_mcp_server import OfflineProviders as McpProviders
from .test_mcp_server import text

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 7, 16, 12, tzinfo=UTC)  # a Thursday; the window of 14 days starts 07-02
PROFILE = parse('[watchlists]\nw = ["MU"]\n[portfolio.positions]\nINTC = { shares = 5 }\n')


def submission(fixture: str) -> str:
    """A complete submission text file around a real ownership document."""
    xml = (FIX / fixture).read_text(encoding="utf-8")
    return (
        "<SEC-DOCUMENT>0001111111-26-000101.txt : 20260715\n<SEC-HEADER>\nACCESSION NUMBER: "
        "0001111111-26-000101\nCONFORMED SUBMISSION TYPE: 4\n</SEC-HEADER>\n<DOCUMENT>\n"
        f"<TYPE>4\n<SEQUENCE>1\n<TEXT>\n<XML>\n{xml}\n</XML>\n</TEXT>\n</DOCUMENT>\n</SEC-DOCUMENT>"
    )


def trade(symbol, owner, role, filed, value, code="P", planned=False, acc="0001-26-000001"):
    price = 10.0
    return InsiderTrade(
        acc, symbol, owner, role, code, filed, filed, (value / price) if value else 100.0,
        price if value else None, value, code == "P", planned, 1000.0, "https://x.test/f",
    )  # fmt: skip


# ── the connector, from the documented formats ──────────────────────────────────────────


def test_the_daily_index_gives_one_entry_per_form_4_and_no_amendments():
    entries = cscan.parse_daily_index((FIX / "edgar_form_index_sample.idx").read_text())
    assert [e.accession for e in entries] == [
        "0001111111-26-000101",  # listed twice (company and person): once
        "0001111111-26-000102",
        "0001111111-26-000106",
    ]
    first = entries[0]
    assert first.filed == "2026-07-15" and first.company == "MICRON TECHNOLOGY INC"
    assert first.path == "edgar/data/723125/0001111111-26-000101.txt"
    assert entries[2].company == "3M CO"  # a name that ends in a digit does not swallow the CIK
    assert cscan.parse_daily_index("") == [] and cscan.parse_daily_index("garbage\n4 x") == []


def test_the_index_address_follows_the_quarter():
    assert cscan.index_url(date(2026, 7, 15)).endswith("/2026/QTR3/form.20260715.idx")
    assert "/2026/QTR1/form.20260102.idx" in cscan.index_url(date(2026, 1, 2))
    assert "/2026/QTR4/form.20261231.idx" in cscan.index_url(date(2026, 12, 31))


def test_the_issuer_and_the_ownership_document_come_out_of_a_submission():
    xml = cscan.extract_ownership(submission("sec_form4_open_market_buy_INTC.xml"))
    assert xml.startswith("<ownershipDocument>") and xml.endswith("</ownershipDocument>")
    assert cscan.parse_issuer(xml) == cscan.Issuer("INTC", "INTEL CORP", 50863)
    with pytest.raises(ConnectorError, match="no ownership document"):
        cscan.extract_ownership("<SEC-DOCUMENT>nothing here</SEC-DOCUMENT>")
    none = xml.replace("<issuerTradingSymbol>INTC<", "<issuerTradingSymbol>NONE<")
    assert cscan.parse_issuer(none) is None  # no ticker: not scanned
    assert cscan.parse_issuer(xml.replace(">INTC<", "><")) is None
    with pytest.raises(ConnectorError, match="entities"):
        cscan.parse_issuer('<!DOCTYPE x [<!ENTITY a "b">]>' + xml)
    with pytest.raises(ConnectorError, match="not valid XML"):
        cscan.parse_issuer("<ownershipDocument><issuer></ownershipDocument>")


def reader(monkeypatch, fixture):
    monkeypatch.setattr(cscan, "get_text", lambda *a, **k: submission(fixture))
    return cscan.SecMarketScan(contact="Test Person test@example.com")


ENTRY = cscan.IndexEntry("0001111111-26-000101", "2026-07-15", "edgar/data/50863/x.txt", "")


def test_a_filing_is_read_into_its_issuer_and_open_market_lines(monkeypatch):
    issuer, trades = reader(monkeypatch, "sec_form4_open_market_buy_INTC.xml").read(ENTRY)
    assert issuer.symbol == "INTC"
    (t,) = trades
    assert t.code == "P" and t.acquired and not t.planned and "CEO" in t.role
    assert t.filed == "2026-07-15" and t.url.endswith("edgar/data/50863/x.txt")
    issuer, trades = reader(monkeypatch, "sec_form4_sale_10b5-1_MU.xml").read(ENTRY)
    assert issuer.symbol == "MU" and trades and all(x.code == "S" and x.planned for x in trades)
    issuer, trades = reader(monkeypatch, "sec_form4_tax_withholding_NVDA.xml").read(ENTRY)
    assert issuer.symbol == "NVDA" and trades == []  # tax withholding is routine: not kept


def test_the_connector_needs_a_contact_like_the_other_sec_sources(monkeypatch):
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    with pytest.raises(ConnectorError, match="SOBERBULL_CONTACT"):
        cscan.SecMarketScan()


# ── step one: sync ──────────────────────────────────────────────────────────────────────


class FakeScan:
    """Stands in for the connector: a few days with filings, a holiday and an unpublished day."""

    def __init__(self, days, issuers=None, fail=()):
        self.days = days
        self.issuers = issuers or {}
        self.fail = set(fail)
        self.read_order: list[str] = []

    def filings_on(self, day):
        if day not in self.days:
            raise ConnectorError(f"https://www.sec.gov/x: HTTP 404 for {day}")
        return self.days[day]

    def read(self, entry):
        self.read_order.append(entry.accession)
        if entry.accession in self.fail:
            raise ConnectorError("sec: HTTP 503")
        return self.issuers.get(entry.accession, (None, []))


def entries(day, n, start=0):
    return [
        cscan.IndexEntry(f"0002-26-{start + i:06d}", day.isoformat(), f"edgar/data/1/{i}.txt", "")
        for i in range(n)
    ]


def test_sync_lists_the_days_reads_newest_first_and_respects_the_cap(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    d15, d14 = date(2026, 7, 15), date(2026, 7, 14)
    conn = FakeScan({d15: entries(d15, 3), d14: entries(d14, 3, start=10)})
    rep = scan.sync(conn, store, NOW, days=2, max_filings=4, pause=0)
    assert rep.days_listed == 2 and rep.filings_new == 6 and rep.skipped == 4  # no ticker
    assert conn.read_order[:3] == [  # the 15th first: newest filings are read first
        "0002-26-000000", "0002-26-000001", "0002-26-000002",
    ]  # fmt: skip
    assert rep.remaining == 2 and "2 still to read" in rep.text() and "Run it again" in rep.text()
    again = scan.sync(conn, store, NOW, days=2, max_filings=10, pause=0)
    assert again.days_listed == 0 and again.remaining == 0  # known days are not listed twice
    assert len(conn.read_order) == 6  # nothing was read twice
    cov = store.scan_coverage("2026-07-01")
    assert cov["listed"] == 6 and cov["read"] == 6
    store.close()


def test_a_failing_filing_is_retried_twice_and_then_left(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    day = date(2026, 7, 15)
    conn = FakeScan({day: entries(day, 2)}, fail={"0002-26-000001"})
    for _ in range(4):
        rep = scan.sync(conn, store, NOW, days=1, pause=0)
    assert conn.read_order.count("0002-26-000001") == 3  # tried three times, never a fourth
    assert rep.remaining == 0 and store.scan_coverage("2026-07-01")["read"] == 1
    store.close()


def test_holidays_are_remembered_but_a_day_not_yet_published_is_retried(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    rep = scan.sync(FakeScan({}), store, NOW, days=6, pause=0)
    # the 15th, 14th and 13th... the index does not exist for any day
    assert store.scan_day_known("2026-07-09") and not store.scan_day_known("2026-07-15")
    assert any("2026-07-15: the index is not published yet" in n for n in rep.notes)
    assert rep.days_listed == 0
    store.close()


def test_other_errors_while_listing_are_reported_not_hidden(tmp_path):
    class Down(FakeScan):
        def filings_on(self, day):
            raise ConnectorError("network error: timed out")

    store = Store(tmp_path / "s.sqlite")
    rep = scan.sync(Down({}), store, NOW, days=2, pause=0)
    assert len(rep.notes) == 2 and "timed out" in rep.notes[0]
    assert not store.scan_day_known("2026-07-15")
    store.close()


# ── step two: filters on what was read ──────────────────────────────────────────────────


@pytest.fixture
def market(tmp_path):
    """Open-market lines filed in the last two weeks, and a day of coverage that is partly read."""
    store = Store(tmp_path / "m.sqlite")

    def buy(sym, owner, role, filed, value, acc):
        return (sym, trade(sym, owner, role, filed, value, acc=acc))

    def sell(sym, owner, role, filed, value, acc, planned=False):
        return (sym, trade(sym, owner, role, filed, value, "S", planned, acc))

    rows = [
        buy("ACME", "Ann Lee", "Director", "2026-07-10", 60_000, "a1"),
        buy("ACME", "Bo Chan", "CEO", "2026-07-11", 50_000, "a2"),
        buy("ACME", "Cy Diaz", "CFO", "2026-07-13", 40_000, "a3"),
        buy("PAIR", "Di Egan", "Director", "2026-07-10", 300_000, "b1"),
        buy("PAIR", "Ed Fox", "Director", "2026-07-12", 50_000, "b2"),
        buy("BIGB", "Flo Gray", "Chairman", "2026-07-14", 800_000, "c1"),
        buy("OLDX", "Gus Hall", "CEO", "2026-06-01", 900_000, "d1"),
        sell("SELL", "Hal Ivy", "CEO", "2026-07-10", 700_000, "e1"),
        sell("SELL", "Ida Joy", "CFO", "2026-07-11", 600_000, "e2"),
        sell("SELL", "Jim Kay", "CTO", "2026-07-12", 500_000, "e3"),
        sell("PLAN", "Kit Lee", "CEO", "2026-07-10", 2_000_000, "f1", True),
        sell("PLAN", "Lou May", "CFO", "2026-07-11", 2_000_000, "f2", True),
        sell("PLAN", "Mia Ng", "CTO", "2026-07-12", 2_000_000, "f3", True),
    ]
    names = {"ACME": "Acme Corp", "PAIR": "Pair Inc", "BIGB": "Big Buy Ltd", "OLDX": "Old News Co",
             "SELL": "Seller Co", "PLAN": "Planned Co"}  # fmt: skip
    for sym, t in rows:
        store.scan_save_trades(names[sym], [t])
    store.scan_register_day(
        "2026-07-10", entries(date(2026, 7, 10), 10), "2026-07-11T00:00:00+00:00"
    )
    store.db.execute("UPDATE scan_filings SET status='ok' WHERE rowid<=6")  # 6 of 10 read
    store.db.commit()
    yield store
    store.close()


def match(store, preset, **kw):
    return scan.run_filter(store, scan.make_filter(preset, **kw), NOW, PROFILE)


def test_a_cluster_needs_three_people_and_enough_money(market):
    res = match(market, "cluster-buy")
    assert [c.symbol for c in res.candidates] == ["ACME"]  # PAIR has two people; BIGB one
    c = res.candidates[0]
    assert len(c.insiders) == 3 and c.total == 150_000 and c.first_filed == "2026-07-10"
    assert c.last_filed == "2026-07-13" and c.max_delay == 0 and c.issuer == "Acme Corp"


def test_the_counts_say_how_rare_a_match_is(market):
    res = match(market, "cluster-buy")
    assert (res.issuers_side, res.issuers_any) == (3, 5)
    text = scan.result_text(res)
    assert (
        "Of 5 issuers with any open-market trade in the window, 3 had purchases; 1 match." in text
    )


def test_an_officer_filter_reads_the_role_from_the_filing(market):
    res = match(market, "officer-buy")
    assert [(c.symbol, c.total) for c in res.candidates] == [
        ("ACME", 90_000.0)
    ] or not res.candidates
    # CEO 50k + CFO 40k = 90k, under the 100k bar of the preset
    assert res.candidates == []
    res = match(market, "officer-buy", min_total=80_000)
    assert [c.symbol for c in res.candidates] == ["ACME"]
    assert {p["role"] for p in res.candidates[0].insiders} == {"CEO", "CFO"}  # the director is out


def test_a_large_purchase_and_the_window(market):
    assert [c.symbol for c in match(market, "large-buy").candidates] == ["BIGB"]
    wide = match(market, "large-buy", window_days=60)
    assert {c.symbol for c in wide.candidates} == {"BIGB", "OLDX"}


def test_sales_under_a_plan_do_not_count_as_a_cluster_of_sellers(market):
    res = match(market, "cluster-sell")
    assert [c.symbol for c in res.candidates] == ["SELL"]  # PLAN is three planned sales: left out
    assert res.candidates[0].total == 1_800_000


def test_a_partly_read_period_is_marked_and_says_what_it_misses(market):
    res = match(market, "cluster-buy")
    assert (res.read, res.listed) == (6, 10) and not res.complete and res.coverage == 0.6
    out = scan.result_text(res)
    assert "6 of 10 Form 4 filings read (60%)" in out and "PARTIAL" in out
    assert "4 filings are still unread" in out and "lower bounds" in out
    assert "business day(s) were never listed" in out  # only the 10th was listed
    empty = scan.run_filter(Store(market.path.with_name("e.sqlite")), scan.PRESETS["cluster-buy"],
                            NOW)  # fmt: skip
    assert "nothing read yet" in scan.result_text(empty) and "scan sync" in scan.result_text(empty)


def test_a_preset_is_fixed_and_any_change_is_an_exploratory_variant(market):
    preset = match(market, "cluster-buy")
    assert not preset.filter.exploratory and "preset, definition fixed" in scan.result_text(preset)
    assert "Exploratory variants" not in scan.result_text(preset)  # presets are not variants
    same = scan.make_filter("cluster-buy", min_insiders=3, window_days=14)
    assert same is scan.PRESETS["cluster-buy"]  # naming the same numbers changes nothing
    loose = match(market, "cluster-buy", min_insiders=2, min_total=0)
    assert loose.filter.exploratory
    out = scan.result_text(loose)
    assert "EXPLORATORY variant of cluster-buy" in out
    assert "Exploratory variants of these filters run in the last 30 days: 1." in out
    assert {c.symbol for c in loose.candidates} == {"ACME", "PAIR"}
    match(market, "cluster-buy", min_insiders=2, min_total=0)  # the same variant again: one
    assert match(market, "cluster-buy").variants == 2


def test_bad_filter_numbers_are_refused():
    for kw, why in [
        ({"min_insiders": 0}, "min insiders"),
        ({"window_days": 400}, "window"),
        ({"min_total": -5.0}, "minimum value"),
    ]:
        with pytest.raises(ValueError, match=why):
            scan.make_filter("cluster-buy", **kw)
    with pytest.raises(ValueError, match="unknown filter"):
        scan.make_filter("moon-shot")


def test_matches_are_marked_when_you_hold_watch_or_wrote_about_them(market):
    market.scan_save_trades("Intel", [trade("INTC", "Q R", "CEO", "2026-07-12", 900_000, acc="g1")])
    market.scan_save_trades("Micron", [trade("MU", "S T", "CEO", "2026-07-12", 900_000, acc="g2")])
    market.add_thesis("MU", "memory", None, None, [], NOW.isoformat())
    res = match(market, "large-buy")
    flags = {c.symbol: c.flags for c in res.candidates}
    assert flags["INTC"] == ["you hold it"] and flags["MU"] == [
        "on your watchlist",
        "you wrote a thesis",
    ]
    assert flags["BIGB"] == []


def test_a_purchase_without_a_price_keeps_its_total_a_lower_bound(market):
    market.scan_save_trades(
        "Free Co",
        [
            trade(
                "FREE", f"P{i}", "Director", "2026-07-12", None if i == 0 else 60_000, acc=f"h{i}"
            )
            for i in range(3)
        ],
    )
    (c,) = [c for c in match(market, "cluster-buy").candidates if c.symbol == "FREE"]
    assert c.price_missing and c.total == 120_000  # one price is unknown: at least this much
    assert "$120,000+" in scan.result_text(match(market, "cluster-buy"))


def test_the_output_never_claims_more_than_it_knows(market):
    out = scan.result_text(match(market, "cluster-buy"))
    assert "not a finding" in out and "No outcomes are measured here" in out
    assert "soberbull study SYMBOL insiders" in out and "not a forecast and not a signal" in out
    assert "Several people deciding" in out  # the filter's own caveat is shown
    status = scan.status_text(market, NOW)
    assert "6 of 10 Form 4 filings read" in status and "2026-07-10" in status


# ── interfaces ──────────────────────────────────────────────────────────────────────────


def test_the_cli_runs_filters_on_the_clock_of_today(tmp_path, capsys):
    """The command line uses today's date, so this data is dated relative to it."""
    today = datetime.now(UTC).date()
    db = Store(tmp_path / "cli.sqlite")
    recent, old = (today - timedelta(days=3)).isoformat(), (today - timedelta(days=40)).isoformat()
    db.scan_save_trades("Big Buy Ltd", [trade("BIGB", "Flo Gray", "Chairman", recent, 800_000)])
    db.scan_save_trades("Old News Co", [trade("OLDX", "Gus Hall", "CEO", old, 900_000, acc="o")])
    db.scan_register_day(recent, entries(today - timedelta(days=3), 2))
    db.db.execute("UPDATE scan_filings SET status='ok'")
    db.db.commit()
    path = str(tmp_path / "cli.sqlite")
    db.close()
    cfg = tmp_path / "c.toml"
    cfg.write_text("", encoding="utf-8")
    assert cli.main(["--config", str(cfg), "scan", "status", "--store", path]) == 0
    assert "2 of 2 Form 4 filings read" in capsys.readouterr().out
    assert cli.main(["--config", str(cfg), "scan", "large-buy", "--store", path]) == 0
    out = capsys.readouterr().out
    assert "BIGB" in out and "OLDX" not in out and "preset, definition fixed" in out
    args = ["--config", str(cfg), "scan", "large-buy", "--window", "60", "--store", path]
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "EXPLORATORY" in out and "OLDX" in out
    assert cli.main(["scan", "--store", str(tmp_path / "none.sqlite")]) == 0
    assert "Nothing read yet" in capsys.readouterr().out


def test_the_cli_sync_needs_the_contact_and_otherwise_reads(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "s.sqlite")
    assert cli.main(["scan", "sync", "--store", db]) == 2  # no SOBERBULL_CONTACT in the tests
    assert "SOBERBULL_CONTACT" in capsys.readouterr().err
    day = date(2026, 7, 15)
    fake = FakeScan({day: entries(day, 2)})
    monkeypatch.setattr("soberbull.providers.Providers.scan", lambda self: fake)
    monkeypatch.setattr(scan.time, "sleep", lambda s: None)
    monkeypatch.setattr(scan, "business_days", lambda end, n: [day][:n])
    assert cli.main(["scan", "sync", "--days", "1", "--store", db]) == 0
    out = capsys.readouterr().out
    assert "1 new day(s) listed (2 Form 4 filings)" in out and "0 still to read" in out
    assert not (tmp_path / "collect.lock").exists()  # the lock is released


async def test_the_mcp_tool_reads_the_store_and_flags_variants(tmp_path):
    prov = McpProviders(tmp_path)
    store = Store(tmp_path / "mcp.sqlite")
    store.scan_save_trades("Acme Corp", [
        trade("ACME", f"P{i}", "Director", "2026-07-10", 60_000, acc=f"z{i}") for i in range(3)
    ])  # fmt: skip
    store.close()
    async with Client(__import__("soberbull.mcp_server", fromlist=["x"]).create_server(prov)) as c:
        out = text(await c.call_tool("get_insider_scan", {}))
        assert "cluster-buy" in out and "not a finding" in out
        loose = text(await c.call_tool("get_insider_scan", {"filter": "large-buy", "min_value": 1}))
        assert "EXPLORATORY variant of large-buy" in loose
        bad = await c.call_tool("get_insider_scan", {"filter": "moon-shot"})
        assert bad.is_error
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert tools["get_insider_scan"].annotations.read_only_hint
    assert "not a forecast and not a signal" in tools["get_insider_scan"].description


# ── the collector ───────────────────────────────────────────────────────────────────────


def test_the_collector_reads_the_scan_only_when_the_profile_asks_for_it(tmp_path):
    off = parse('[watchlists]\nw = ["MU"]\n')
    on = parse('[watchlists]\nw = ["MU"]\n[collect]\nscan = true\n')
    assert not any(t.kind == "scan" for t in collector.plan(off))
    (t,) = [t for t in collector.plan(on) if t.kind == "scan"]
    assert t.label == "scan/sec:market"
    assert collector.plan(on, what=("prices",)) == [
        x for x in collector.plan(on) if x.kind == "prices"
    ]
    with pytest.raises(ValueError, match="collect.scan"):
        parse('[collect]\nscan = "yes"\n')

    day = date(2026, 7, 15)
    fake = FakeScan({day: entries(day, 2)})

    class Prov:
        def profile(self):
            return on

        def scan(self):
            return fake

    store = Store(tmp_path / "c.sqlite")
    import soberbull.scan as scan_mod

    orig = scan_mod.time.sleep
    scan_mod.time.sleep = lambda s: None
    try:
        rep = collector.run(Prov(), on, [t], store, now=NOW)
    finally:
        scan_mod.time.sleep = orig
    (out,) = rep.outcomes
    assert out.status == "ok" and "filing(s) read" in out.detail
    store.close()


# ── the dashboard ───────────────────────────────────────────────────────────────────────


def test_the_scan_page_shows_coverage_and_escapes_what_filings_say(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from soberbull.dashboard import create_app

    from .test_dashboard import BASE, TOKEN, OfflineProviders

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "d.sqlite"))
    prov = OfflineProviders(tmp_path)
    client = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert client.get(f"/?token={TOKEN}").status_code == 303
    assert "Nothing read yet" in client.get("/scan").text
    store = Store(tmp_path / "d.sqlite")
    today = datetime.now(UTC).date().isoformat()
    store.scan_save_trades("<script>x</script> Corp", [
        trade("EVIL", f"P{i}", "Director", today, 90_000, acc=f"y{i}") for i in range(3)
    ])  # fmt: skip
    store.close()
    page = client.get("/scan").text
    assert '<a href="/scan"' in client.get("/more").text and "<title>Scan" in page
    assert "&lt;script&gt;x&lt;/script&gt; Corp" in page and "<script>x" not in page
    assert "Several insiders buying" in page and "partly read" in page


def test_the_ledger_also_counts_the_filter_variants_tried_on_the_scan(market):
    from soberbull import journal

    match(market, "cluster-buy")
    match(market, "cluster-buy", min_insiders=2)
    text = journal.ledger_text(market, NOW)
    assert "Exploratory variants of insider-scan filters run in this period: 1." in text


def test_the_scan_page_starts_with_the_answer_and_how_much_it_rests_on(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from soberbull import demo
    from soberbull.dashboard import create_app

    from .test_dashboard import BASE, TOKEN, OfflineProviders

    folder = tmp_path / "demo"
    demo.build(folder)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (folder / "config.toml").read_text()
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    page = c.get("/scan").text
    steps = [page.index(f'data-level="{n}"') for n in (1, 2, 3, 4)]
    assert steps == sorted(steps)
    first = page[steps[0] : steps[1]]
    assert "3 companies met at least one filter" in first and "read 67% of 160 reports" in first
    assert "Partly read: a company may be missing" in first  # the demo's scan is a partial read
    assert "Companies to look at" in page[steps[1] : steps[2]]
    assert page.index("The four filters") > steps[2] and page.index("How much was read") > steps[2]
    assert "What this scan is, and how to read it" in page[steps[3] :]
    assert "Form 4" in page  # the explanation is still there, folded at the end


def test_the_scan_answer_says_when_nothing_matches_and_when_nothing_was_read():
    from soberbull.dashboard.scan_view import answer_html

    none = answer_html([], 14, 100, 100, partly=False)
    assert "No company meets any of the four filters in the last 14 days." in none
    assert "read 100% of 100 reports" in none and "Partly read" not in none
    unread = answer_html([], 14, 0, 0, partly=True)
    assert "nothing read yet" in unread and "Partly read" not in unread
