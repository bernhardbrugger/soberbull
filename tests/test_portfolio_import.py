"""Reading the positions out of broker exports: the table is found, the columns are recognised
by their names in English and German, numbers are read with a decimal point or comma, and
everything not taken is listed with its reason. The samples are hand-made in the shape of common
exports; nothing here is a real account."""

from __future__ import annotations

import pytest

from soberbull.portfolio_import import MAX_CHARS, number, parse


def taken(text: str) -> dict[str, tuple[float, float | None]]:
    out = parse(text)
    assert not out.problem, out.problem
    return {p.symbol: (p.shares, p.cost) for p in out.positions}


@pytest.mark.parametrize(
    "text, value",
    [
        ("1,234.56", 1234.56), ("1.234,56", 1234.56), ("12,5", 12.5), ("12.5", 12.5),
        ("1,234", 1234.0), ("$ 1 234,5", 1234.5), ("€12,50", 12.5), ("(5)", -5.0),
        ("-3,25", -3.25), ("−2", -2.0), ("40", 40.0), ("1.234.567,8", 1234567.8),
    ],
)  # fmt: skip
def test_numbers_are_read_with_a_decimal_point_or_a_decimal_comma(text, value):
    assert number(text) == pytest.approx(value)


@pytest.mark.parametrize("text", ["", "n/a", "--", "abc", None, "  "])
def test_what_is_not_a_number_is_none(text):
    assert number(text) is None


def test_an_english_export_with_a_cost_per_share():
    text = (
        "Symbol,Description,Quantity,Average Cost,Market Price\n"
        'MU,"Micron Technology, Inc.",10,85.50,102.10\n'
        'NVDA,NVIDIA Corp,2.5,"1,200.00",1500\n'
    )
    assert taken(text) == {"MU": (10.0, 85.5), "NVDA": (2.5, 1200.0)}


def test_a_german_export_with_semicolons_and_decimal_commas():
    text = (
        "Bestand;Wertpapier;Kürzel;Einstandskurs;Kurs\n"
        "12,5;Siemens AG;SIE.DE;110,40;125,10\n"
        "100;Allianz SE;ALV.DE;230,05;250,00\n"
    )
    assert taken(text) == {"SIE.DE": (12.5, 110.4), "ALV.DE": (100.0, 230.05)}


def test_a_tab_separated_paste_from_a_spreadsheet_works():
    text = "Ticker\tShares\tAvg Price\nAMD\t5\t140,2\nMSFT\t1\t300\n"
    assert taken(text) == {"AMD": (5.0, 140.2), "MSFT": (1.0, 300.0)}


def test_lines_before_the_table_and_a_byte_order_mark_are_ignored():
    text = (
        "﻿Positions for account U123456\nGenerated 2026-11-30\n\n"
        "Symbol,Quantity,Cost Basis Price\nIBM,3,180.5\n"
    )
    assert taken(text) == {"IBM": (3.0, 180.5)}


def test_a_total_cost_column_gives_the_average_price():
    out = parse('Ticker,Shares,Cost Basis\nKO,10,"550,00"\n')
    (pos,) = out.positions
    assert pos.cost == pytest.approx(55.0) and "worked out from the total cost" in pos.notes[0]


def test_a_symbol_twice_is_one_position_with_the_shares_added_and_the_price_weighted():
    out = parse("Symbol,Quantity,Average Cost\nMU,10,80\nMU,30,100\nMU,5,\n")
    (pos,) = out.positions
    assert pos.shares == 45 and pos.cost == pytest.approx(95.0) and pos.lines == [2, 3, 4]
    assert "merged" in pos.notes[0]


def test_what_is_not_a_position_is_listed_with_its_reason():
    text = (
        "Symbol,Quantity,Average Cost\n"
        "MU,10,85\n"
        "CASH,1000,\n"
        "Total,,\n"
        "US5949181045,4,200\n"
        "TSLA,0,100\n"
        "XYZ,-5,10\n"
        "BAD SYM$,3,1\n"
        "NODATA,abc,1\n"
        "AMD\n"
    )
    out = parse(text)
    assert [p.symbol for p in out.positions] == ["MU"]
    reasons = {s.reason.split(":")[0] for s in out.skipped}
    assert "a cash or total line, not a position" in reasons
    assert "not a ticker symbol" in reasons
    assert [(q.isin, q.shares) for q in out.pending] == [("US5949181045", 4.0)]  # looked up by hand
    assert "zero or short" in " ".join(s.reason for s in out.skipped)
    assert "no number of shares" in reasons and "a short line (not part of the table)" in reasons
    assert all(s.line >= 3 for s in out.skipped) and len(out.skipped) == 7


def test_the_columns_found_are_reported_and_a_missing_cost_column_is_a_warning():
    out = parse("Ticker;Anzahl\nMU;3\n")
    assert out.columns == {"symbol": "Ticker", "shares": "Anzahl"}
    assert any("price you paid" in w for w in out.warnings)
    assert out.positions[0].cost is None


def test_coins_get_a_hint_about_binance_pairs():
    out = parse("Symbol,Quantity\nBTC,0.5\nMU,1\n")
    assert any("BTC look like coins" in w and "BTCUSDT" in w for w in out.warnings)


def test_a_text_that_cannot_be_read_says_why_and_never_raises():
    assert "Nothing to read" in parse("").problem and "Nothing to read" in parse(None).problem  # type: ignore[arg-type]
    assert "No table found" in parse("just some words\nand more words\n").problem
    assert "No table found" in parse("Name,Value\na,1\n").problem
    assert "no row held a symbol" in parse("Symbol,Quantity\nCASH,5\n").problem
    assert "too much text" in parse("Symbol,Quantity\n" + "MU,1\n" * (MAX_CHARS // 4)).problem


def test_a_hundred_positions_are_the_most_that_is_taken():
    rows = "".join(f"S{i},{i + 1}\n" for i in range(130))
    out = parse("Symbol,Quantity\n" + rows)
    assert len(out.positions) == 100 and any("first 100" in w for w in out.warnings)


def test_text_with_markup_is_kept_as_text_not_interpreted():
    out = parse("Symbol,Quantity\n<script>,1\nMU,2\n")
    assert [p.symbol for p in out.positions] == ["MU"]
    assert "<script>" in out.skipped[0].text  # escaped later, where it is shown


# ── currency, ISIN and name columns (hand-made samples in the shape of common exports) ───────

GERMAN_BROKER = (
    "Depotauszug vom 02.12.2026;;;;;\n"
    "ISIN;WKN;Bezeichnung;Stück;Einstandskurs;Währung\n"
    "DE0007164600;716460;SAP SE;12,5;110,40;EUR\n"
    "US5951121038;869020;Micron Technology;3;85,5;USD\n"
    "Summe;;;;;\n"
)


def test_a_german_broker_file_with_isin_and_name_but_no_ticker_is_kept_to_look_up():
    out = parse(GERMAN_BROKER)
    assert not out.problem and out.positions == []
    assert out.columns == {
        "isin": "ISIN", "name": "Bezeichnung", "shares": "Stück", "cost": "Einstandskurs",
        "currency": "Währung",
    }  # fmt: skip
    first, second = out.pending
    assert (first.name, first.isin, first.shares, first.cost, first.currency) == (
        "SAP SE", "DE0007164600", 12.5, 110.4, "EUR",
    )  # fmt: skip
    assert first.query == "SAP SE" and second.currency == "USD" and second.line == 4
    assert out.skipped == []  # the "Summe" line has neither an ISIN nor a name: nothing to say


def test_a_name_only_export_is_read_and_an_isin_stands_in_when_there_is_no_name():
    out = parse("Name,Quantity\nApple Inc,2\n")
    assert [(q.name, q.shares) for q in out.pending] == [("Apple Inc", 2.0)]
    only_isin = parse("ISIN,Anzahl\nUS0378331005,2\n")
    assert only_isin.pending[0].query == "US0378331005" and only_isin.pending[0].name == ""


def test_the_symbol_isin_column_of_some_brokers_holds_tickers_and_isins_side_by_side():
    out = parse("Product,Symbol/ISIN,Quantity\nApple,US0378331005,2\nMicron,MU,3\n")
    assert [p.symbol for p in out.positions] == ["MU"]
    assert [(q.name, q.isin) for q in out.pending] == [("Apple", "US0378331005")]


def test_a_currency_column_is_kept_only_where_it_differs_from_the_symbols_usual_currency():
    out = parse(
        "Symbol,Currency,Quantity,CostBasisPrice\nSAP,EUR,4,110\nMU,USD,2,80\nBP.LON,GBp,5,\n"
    )
    by = {p.symbol: p for p in out.positions}
    assert by["SAP"].currency == "EUR"  # a bare SAP would be guessed as US dollars
    assert by["MU"].currency is None  # the same as the guess: nothing to write
    assert by["BP.LON"].currency is None  # pence, which is what a .LON symbol is guessed as


def test_the_same_symbol_in_two_currencies_is_not_merged_and_an_unknown_currency_is_said():
    out = parse("Symbol,Currency,Quantity\nSAP,EUR,4\nSAP,USD,2\nXYZ,ARS,1\n")
    by = {p.symbol: p for p in out.positions}
    assert by["SAP"].shares == 4 and "not merged" in out.skipped[0].reason
    assert by["XYZ"].currency is None and any("ARS" in w for w in out.warnings)


def test_a_file_with_only_cash_and_no_other_row_still_says_why_nothing_was_read():
    out = parse("ISIN,Name,Quantity\n,Cash,100\n")
    assert "no row held a symbol" in out.problem and out.pending == []
