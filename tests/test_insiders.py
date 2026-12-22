from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from soberbull import cli, collector, commands, morning, registry
from soberbull.connectors import ConnectorError
from soberbull.connectors import insiders as ins_mod
from soberbull.connectors import series as series_mod
from soberbull.connectors.base import InsiderTrade
from soberbull.connectors.insiders import SecInsiders, parse_form4
from soberbull.connectors.series import cot_market, parse_cot
from soberbull.profile import parse
from soberbull.store import Store

from .test_morning import bars

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 4, 12, 0, tzinfo=UTC)


def xml(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def sale():
    return parse_form4(
        xml("sec_form4_sale_10b5-1_MU.xml"), "mu", "0001568238-26-000003", "2026-10-20"
    )


def buy():
    return parse_form4(
        xml("sec_form4_open_market_buy_INTC.xml"), "INTC", "0000050863-26-000177", "2026-08-14"
    )


def test_a_sale_under_a_10b5_1_plan_is_grouped_and_dated():
    (t,) = sale()  # three sale lines of one day collapse into one
    assert t.symbol == "MU" and t.code == "S" and t.kind == "sell" and t.open_market
    assert t.owner == "Deboer Scott J" and t.role == "Pres. & Chief Tech & Prod Offr"
    assert t.planned is True and t.acquired is False and t.delay_days == 4
    assert t.shares == pytest.approx(28444 + 100 + 0.572)
    assert t.value == pytest.approx(28444 * 900 + 100 * 901 + 0.572 * 902.01)
    assert t.price == pytest.approx(t.value / t.shares) and t.shares_after == 147430.0


def test_a_purchase_reads_the_one_and_zero_flags_of_older_filings():
    (t,) = buy()
    assert t.code == "P" and t.kind == "buy" and t.acquired is True and t.planned is False
    assert t.role == "CEO, Director" and t.shares == 105263 and t.price == 95.0
    assert t.value == pytest.approx(9_999_985) and t.delay_days == 3


def test_routine_transactions_are_not_open_market():
    (t,) = parse_form4(
        xml("sec_form4_tax_withholding_NVDA.xml"), "NVDA", "0001243821-26-000007", "2026-09-18"
    )
    assert t.code == "F" and t.kind == "tax" and not t.open_market and t.delay_days == 2


def test_hostile_or_broken_documents_are_refused_not_parsed():
    bomb = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "xxxxxxxxxx">]><ownershipDocument/>'
    for bad, why in (
        (bomb, "entities"),
        ("<html><body>rate limited</body></html>", "ownership"),
        ("not xml at all", "valid XML"),
        ("<ownershipDocument>" + " " * 500_000 + "</ownershipDocument>", "too large"),
    ):
        with pytest.raises(ConnectorError, match=why):
            parse_form4(bad, "X", "a", "2026-01-01")
    empty = "<ownershipDocument><nonDerivativeTable/></ownershipDocument>"
    assert parse_form4(empty, "X", "a", "2026-01-01") == []


class FakeEdgar(SecInsiders):
    """The submissions index and the Form 4 files come from fixtures; nothing leaves the test."""

    def __init__(self):
        self.contact = "Test Person test@example.com"
        self.requested: list[str] = []


def submissions():
    rows = [
        (
            "4",
            "2026-10-20",
            "0001568238-26-000003",
            "xslF345X06/form4_a.xml",
            "sec_form4_sale_10b5-1_MU.xml",
        ),
        (
            "4",
            "2026-10-15",
            "0000000000-26-000010",
            "xslF345X06/form4_b.xml",
            "sec_form4_tax_withholding_NVDA.xml",
        ),
        ("8-K", "2026-10-14", "0000000000-26-000011", "x8k.htm", ""),
        (
            "4",
            "2026-02-01",
            "0000000000-26-000001",
            "xslF345X06/old.xml",
            "sec_form4_tax_withholding_NVDA.xml",
        ),
    ]
    rec = {
        "form": [r[0] for r in rows],
        "filingDate": [r[1] for r in rows],
        "accessionNumber": [r[2] for r in rows],
        "primaryDocument": [r[3] for r in rows],
    }
    return {"cik": "723125", "filings": {"recent": rec}}, {r[3].split("/")[-1]: r[4] for r in rows}


def test_only_new_form_4_filings_in_the_window_are_fetched_and_one_bad_file_is_skipped(monkeypatch):
    sub, files = submissions()
    asked: list[str] = []

    def fake_text(url, **kw):
        asked.append(url)
        name = files[url.rsplit("/", 1)[1]]
        if name.startswith("sec_form4_tax"):
            raise ConnectorError("HTTP 500")  # one filing fails, the other is still read
        return xml(name)

    monkeypatch.setattr(ins_mod, "get_json", lambda *a, **k: sub)
    monkeypatch.setattr(ins_mod, "get_text", fake_text)
    monkeypatch.setattr(ins_mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(FakeEdgar, "cik", lambda self, t: 723125)
    since = NOW - timedelta(days=120)
    got = FakeEdgar().trades("MU", since, NOW)
    assert [t.code for t in got] == ["S"] and len(
        asked
    ) == 2  # the 8-K and the old Form 4 were not asked
    assert all("/723125/" in u for u in asked) and asked[0].endswith("form4_a.xml")
    assert got[0].url.endswith("0001568238-26-000003-index.htm")
    asked.clear()
    FakeEdgar().trades("MU", since, NOW, known={"0001568238-26-000003"})
    assert len(asked) == 1  # a stored filing is never fetched again
    asked.clear()
    FakeEdgar().trades("MU", since, NOW, max_filings=1)
    assert len(asked) == 1


def test_the_store_keeps_each_trade_once_and_remembers_which_filings_it_has(tmp_path):
    s = Store(tmp_path / "i.sqlite")
    trades = [*sale(), *buy()]
    assert s.save_insiders(trades) == 2 and s.save_insiders(trades) == 0
    assert s.insider_accessions("mu") == {"0001568238-26-000003"}
    rows = s.insiders_for("MU", "2026-10-01")
    assert rows[0]["owner"] == "Deboer Scott J" and rows[0]["planned"] is True
    assert rows[0]["acquired"] is False and s.insiders_for("MU", "2026-11-01") == []
    assert s.info()["insider_trades"] == 2
    s.close()


@pytest.fixture
def stored(tmp_path, monkeypatch):
    path = tmp_path / "ins.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    s = Store(path)
    recent_buy = InsiderTrade(
        "0000000000-26-000099", "MU", "Jane Doe", "CFO", "P", "2026-11-01", "2026-11-03",
        1000, 800.0, 800000.0, True, False, 5000, "https://sec.test/x",
    )  # fmt: skip
    old_buy = InsiderTrade(
        "0000000000-26-000050", "MU", "John Roe", "Director", "P", "2026-08-20", "2026-08-21",
        500, 700.0, 350000.0, True, False, 900, "",
    )  # fmt: skip
    award = InsiderTrade(
        "0000000000-26-000060", "MU", "Jane Doe", "CFO", "A", "2026-10-01", "2026-10-02",
        2000, None, None, True, False, 4000, "",
    )  # fmt: skip
    s.save_insiders([*sale(), recent_buy, old_buy, award])
    s.save_bars("alphavantage", "MU", bars(NOW, 0.0))
    yield s
    s.close()


class Prov:
    def profile(self):
        return parse('[watchlists]\nw = ["MU"]\n[defaults]\nprovider = "alphavantage"\n')


def test_the_text_shows_open_market_trades_with_delay_and_plan_and_hides_routine_ones(stored):
    out = commands.insider_text(stored, "MU", NOW)
    assert "BUY " in out and "Jane Doe (CFO)" in out and "filed +2d" in out
    assert "SELL" in out and "[10b5-1 plan]" in out and "Deboer Scott J" in out
    assert "1 routine line(s)" in out and "A   " not in out and "not what it means" in out
    assert "A   " in commands.insider_text(stored, "MU", NOW, include_routine=True)
    assert "No insider filings for ZZZ" in commands.insider_text(stored, "ZZZ", NOW)
    only_old = commands.insider_text(stored, "MU", NOW, days=3)
    assert "BUY " in only_old and "SELL" not in only_old  # the sale was on 2026-10-16


def test_the_brief_counts_open_market_trades_and_flags_only_a_recent_purchase(stored):
    lines, alerts = morning.insider_summary(stored, "MU", NOW)
    assert any("2 insider(s) bought" in line and "$1,150,000" in line for line in lines)
    assert any(
        "sold on the open market" in line
        and "100% of it marked as Rule 10b5-1 plan trades in the filings" in line
        for line in lines
    )
    assert len(alerts) == 1 and "CFO (Jane Doe) bought 1,000 shares at $800.00" in alerts[0]
    assert "filed 2 day(s) later" in alerts[0]  # the old purchase and the sale raise no alert
    d = morning.build(stored, parse('[watchlists]\nw = ["MU"]\n'), NOW)
    assert "MU" in d.insiders and any("Jane Doe" in a for a in d.alerts)
    text = d.render()
    assert "awards, tax withholding and exercises are routine and left out" in text


def test_the_brief_page_shows_insiders_and_marks_them_as_open_market_only(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from soberbull.dashboard import create_app

    from .test_dashboard import BASE, TOKEN, OfflineProviders

    now = datetime.now(UTC)  # the page uses the real clock, so the trades are dated against it
    path = tmp_path / "page.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    s = Store(path)
    s.save_bars("alphavantage", "MU", bars(now - timedelta(days=1), 0.001))
    run = s.start_run("prices", now.isoformat(timespec="seconds"))
    s.finish_run(run)
    day = (now - timedelta(days=9)).strftime("%Y-%m-%d")
    s.save_insiders(
        [
            InsiderTrade(
                "0000000000-26-000070",
                "MU",
                "Jane Doe",
                "CFO",
                "S",
                day,
                day,
                100,
                800.0,
                80000.0,
                False,
                True,
                1000,
                "",
            )  # fmt: skip
        ]
    )
    s.close()
    prov = OfflineProviders(tmp_path)
    prov.profile_text = '[watchlists]\nw = ["MU"]\n'
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    c.get(f"/?token={TOKEN}")
    page = c.get("/brief").text
    assert "Insiders, 90 days" in page and "<b>MU</b>" in page
    assert "Awards, tax withholding and exercises are routine" in page
    assert "<script" not in page.lower()


def test_the_insiders_cli_reads_the_store(stored, capsys):
    assert "BUY " in commands.insider_text(stored, "MU", NOW)
    assert cli.main(["insiders", "MU", "--store", str(stored.path), "--days", "400"]) == 0
    assert "Deboer Scott J" in capsys.readouterr().out
    assert cli.main(["insiders", "MU", "--store", str(stored.path.with_name("none.sqlite"))]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out


def test_collection_plans_insiders_only_for_symbols_with_filings(monkeypatch):
    prof = parse('[watchlists]\nw = ["MU", "BTCUSDT"]\n[symbols.MU]\nfilings = true\n')
    labels = [t.label for t in collector.plan(prof, what=("insiders", "filings"))]
    assert labels == ["filings/sec:MU", "insiders/sec:MU"]


def test_the_insider_source_is_registered_with_the_same_needs_as_filings():
    spec = registry.get("insiders", "sec")
    assert spec.needs == ("SOBERBULL_CONTACT",) and "10b5-1" in spec.limits


# --- CFTC ------------------------------------------------------------------------------------


def cot_rows():
    return json.loads(xml("cftc_cot_legacy_gold_trimmed.json"))


def test_cot_measures_come_from_the_long_and_short_counts():
    rows = cot_rows()
    net = parse_cot(rows, "GOLD")
    assert net.index.is_monotonic_increasing and net["value"].iloc[-1] == 223724 - 37273
    comm = parse_cot(rows, "GOLD.net_comm")
    assert comm["value"].iloc[-1] == 64109 - 279733
    assert parse_cot(rows, "GOLD.open_interest")["value"].iloc[-1] == 396810
    pct = parse_cot(rows, "GOLD.net_noncomm_pct")["value"].iloc[-1]
    assert pct == pytest.approx((223724 - 37273) / 396810 * 100)
    assert net.index[-1] == pd.Timestamp("2026-10-27")


def test_cot_markets_resolve_by_alias_or_code_and_bad_ones_are_explained():
    assert cot_market("gold") == ("088691", "net_noncomm")
    assert cot_market("BTC.net_comm") == ("133741", "net_comm")
    assert cot_market("13874A")[0] == "13874A"
    for bad in ("", "NOPE", "GOLD.nope", "TOOLONGCODE", "a b"):
        with pytest.raises(ConnectorError, match="not a market"):
            cot_market(bad)
    with pytest.raises(ConnectorError):
        parse_cot([], "GOLD")
    with pytest.raises(ConnectorError, match="no readable"):
        parse_cot([{"x": 1}], "GOLD")


def test_cot_asks_for_one_market_newest_first_with_a_bounded_limit(monkeypatch):
    seen = {}

    def fake(url, params=None, **kw):
        seen.update(params)
        return cot_rows()

    monkeypatch.setattr(series_mod, "get_json", fake)
    df = registry.create("macro", "cftc").series("ES", days=99999)
    assert seen["cftc_contract_market_code"] == "13874A" and seen["$limit"] == 1000
    assert seen["$order"].endswith("DESC") and len(df) == 6
    spec = registry.get("macro", "cftc")
    assert "does not predict" in spec.limits and not spec.needs
    assert registry.series_id_problem("cftc:GOLD.net_comm") is None
