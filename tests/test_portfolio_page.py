from __future__ import annotations

import json
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from soberbull import cli, commands
from soberbull.dashboard import create_app
from soberbull.dashboard.widgets import share_rows
from soberbull.profile import parse, remove_position, update_position
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401
from .test_morning import NOW, bars

PROFILE = (
    '[defaults]\nprovider = "alphavantage"\n[watchlists]\nw = ["MU"]\n'
    "[portfolio]\ncash = 1000\n[portfolio.positions]\n"
    "MU = { shares = 10, cost = 500 }\nNVDA = { shares = 4 }\nAMD = { shares = 3, cost = 300 }\n"
)


def seeded_store(path):
    store = Store(path)
    yesterday = NOW - timedelta(days=1)
    store.save_bars("alphavantage", "MU", bars(yesterday, -0.10, n=150))
    store.save_bars("alphavantage", "NVDA", bars(yesterday, 0.02, n=150, seed=2))
    # AMD: no prices stored, so it must be named as missing
    run = store.start_run("prices", NOW.isoformat(timespec="seconds"))
    store.finish_run(run)
    return store


def make_desk(tmp_path, monkeypatch, profile_text):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_CONFIG", str(tmp_path / "c.toml"))
    (tmp_path / "c.toml").write_text(profile_text, encoding="utf-8")
    path = tmp_path / "desk.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    seeded_store(path).close()
    prov = OfflineProviders(tmp_path)
    prov.profile = lambda: parse(profile_text)  # type: ignore[method-assign]
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


@pytest.fixture
def desk(tmp_path, monkeypatch, vault):  # noqa: F811
    return make_desk(tmp_path, monkeypatch, PROFILE)


def test_the_portfolio_page_starts_with_where_you_stand_and_gets_finer_step_by_step(desk):
    page = desk.get("/portfolio").text
    assert ">Portfolio<" in page and "<title>Portfolio" in page
    order = [
        page.index(x)
        for x in (
            'data-level="1"',  # where you stand: the number, the line, today's figures
            'class="hero"',
            'class="chart"',
            "<h2>Positions</h2>",  # directly under the line
            'class="kpis"',
            'data-level="2"',  # what needs a look
            "What needs a look",
            'data-level="3"',  # the details: how the value and the risk are spread
            "<h2>Size and risk</h2>",
            'class="shares"',
            'data-level="4"',  # the evidence behind it
            "The portfolio in a few sentences",
            "How they move together",
            'class="src manage"',  # adding, editing and the currency: one block, shut
            "Add a position",
        )
    ]
    assert order == sorted(order)
    for n, words in enumerate(
        ("Where you stand", "What needs a look", "The details", "The evidence"), 1
    ):
        assert f'<div class="lvl" data-level="{n}"><b>{n}</b><span>{words}</span></div>' in page
    assert "<h3>Value</h3>" not in page  # the hero says it, once, large
    assert "<h3>Today</h3>" not in page  # so does today's move: no second card for it
    for label in ("5 days", "Against cost", "Volatility"):
        assert f"<h3>{label}</h3>" in page
    assert "invested + 1,000 cash" in page and "of the risk" in page and "of the value" in page
    assert page.count('<div class="sr') >= 4 and 'class="stack"' not in page  # value, risk per row
    assert 'href="/s/MU"' in page and "No prices stored yet for AMD" in page
    assert 'id="manage-positions"' in page
    assert 'action="/portfolio/position"' in page
    assert 'action="/portfolio/position/remove"' in page
    assert "is not advice and not a forecast" in page and "<script" not in page.lower()


def test_the_size_and_risk_rows_share_one_scale_and_mark_what_moves_more_than_its_size():
    html = share_rows([("AAA", 0.6, 0.4), ("BBB", 0.3, 0.5), ("<b>X", 0.1, None)])
    assert html.count("<li>") == 3 and html.count("of the risk") == 2  # none for the unknown
    assert "width:100.0%" in html  # the largest share (BBB's risk, 50%) fills its bar
    assert "width:120.0%" not in html and 'class="sr hot"' in html  # 0.5 / 0.3 >= 1.3
    assert html.count('class="sr hot"') == 1 and "&lt;b&gt;X" in html and "<b>X" not in html
    assert "<b>60%</b>" in html and "<b>50%</b>" in html and 'href="/s/AAA"' in html
    assert share_rows([("A", 0.0, 0.0)]).count("width:0.0%") == 2  # an empty holding, no crash


def test_one_holding_gets_no_size_and_risk_chart(tmp_path, monkeypatch, vault):  # noqa: F811
    one = "[portfolio.positions]\nMU = { shares = 10, cost = 500 }\n"
    page = make_desk(tmp_path, monkeypatch, one).get("/portfolio").text
    assert "<h2>Positions</h2>" in page and 'href="/s/MU"' in page
    assert "Size and risk" not in page and 'data-level="3"' not in page  # nothing to compare


def test_the_table_shows_value_moves_cost_and_flags_and_leaves_size_and_risk_to_their_rows(desk):
    page = desk.get("/portfolio").text
    for head in (
        "Shares",
        "Price",
        "Value",
        "Today",
        "Against cost",
        "Worth a look",
    ):
        assert f"{head}</th>" in page  # fmt: skip
    assert 'title="Price now against the average price you paid"' in page  # a tooltip per column
    assert "no cost" in page  # NVDA has no cost entered
    assert "large move" in page  # MU fell 10% in the fixture
    assert "Weight</th>" not in page and "Share of risk</th>" not in page  # said once, below
    assert 'class="mini' not in page and page.count('class="sr') >= 4


def test_adding_a_position_writes_the_profile_and_refuses_bad_input(desk, tmp_path):
    csrf = csrf_of(desk)
    post = lambda **d: desk.post("/portfolio/add", data={"csrf": csrf, **d}, headers=ORIGIN)  # noqa: E731
    r = post(symbol="msft", shares="2,5", cost="400.5")
    assert r.status_code == 303
    assert r.headers["location"] == "/portfolio?msg=held#new-tickers"
    assert "MSFT = { shares = 2.5, cost = 400.5 }" in (tmp_path / "c.toml").read_text("utf-8")
    assert "Position added" in desk.get("/portfolio?msg=held").text
    for bad in (
        {"symbol": "MU", "shares": "1"},  # already there
        {"symbol": "X", "shares": "abc"},
        {"symbol": "X", "shares": "-2"},
        {"symbol": "a b", "shares": "1"},
        {"symbol": "X", "shares": "1", "cost": "zero"},
        {"symbol": "X", "cost": "10"},
    ):
        assert post(**bad).status_code == 400
    assert desk.post("/portfolio/add", data={"symbol": "X", "shares": "1"}).status_code == 403
    assert "X = " not in (tmp_path / "c.toml").read_text("utf-8")


def test_positions_can_be_updated_and_removed_in_the_dashboard(desk, tmp_path):
    csrf = csrf_of(desk)
    changed = desk.post(
        "/portfolio/position",
        data={"csrf": csrf, "symbol": "MU", "shares": "12,5", "cost": "88"},
        headers=ORIGIN,
    )
    assert changed.status_code == 303
    assert changed.headers["location"] == "/portfolio?msg=position-updated#manage-positions"
    text = (tmp_path / "c.toml").read_text("utf-8")
    assert "MU = { shares = 12.5, cost = 88 }" in text

    refused = desk.post(
        "/portfolio/position/remove",
        data={"csrf": csrf, "symbol": "MU"},
        headers=ORIGIN,
    )
    assert refused.status_code == 400 and "not confirmed" in refused.text

    removed = desk.post(
        "/portfolio/position/remove",
        data={"csrf": csrf, "symbol": "MU", "confirm": "remove"},
        headers=ORIGIN,
    )
    assert removed.status_code == 303
    assert removed.headers["location"] == "/portfolio?msg=position-removed"
    text = (tmp_path / "c.toml").read_text("utf-8")
    assert "MU = {" not in text
    assert 'w = ["MU"]' in text  # removing a holding keeps it watched


def test_without_positions_the_page_explains_how_to_start(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    prov = OfflineProviders(tmp_path)
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    page = c.get("/portfolio").text
    assert "Add what you hold" in page and "config add-ticker" in page and 'name="shares"' in page


def test_the_text_and_the_cli_say_the_same_things(desk, tmp_path, capsys):
    store = Store(tmp_path / "desk.sqlite")
    text = commands.portfolio_text(store, parse(PROFILE), NOW)
    store.close()
    assert "Portfolio on 2026-11-02" in text and "effective positions" in text
    assert (
        "MU" in text
        and "NVDA" in text
        and "not a forecast" in text
        and "no currency conversion" in text
    )
    assert "No prices stored yet for AMD" in text
    cfg = tmp_path / "c.toml"
    assert (
        cli.main(["--config", str(cfg), "portfolio", "--store", str(tmp_path / "desk.sqlite")]) == 0
    )
    assert "Portfolio on" in capsys.readouterr().out
    assert cli.main(["portfolio", "--store", str(tmp_path / "none.sqlite")]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out
    empty = commands.portfolio_text(Store(tmp_path / "e.sqlite"), parse(""), NOW)
    assert "No positions in your profile" in empty and "add-position" in empty


def test_the_cli_adds_a_position(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    assert (
        cli.main(["--config", str(cfg), "config", "add-position", "mu", "10", "--cost", "85.5"])
        == 0
    )
    assert "MU = { shares = 10, cost = 85.5 }" in cfg.read_text("utf-8")
    assert "Added MU" in capsys.readouterr().out
    assert json.loads(json.dumps(parse(cfg.read_text("utf-8")).portfolio.cash)) == 0


def test_position_edits_preserve_the_rest_of_the_profile(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        '# keep me\n[watchlists]\nw = ["MU"]\n[portfolio.positions]\n'
        "MU = { shares = 10, cost = 85 }  # original note\n"
        "NVDA = { shares = 2 }\n",
        encoding="utf-8",
    )
    update_position("MU", 11.5, None, cfg)
    text = cfg.read_text("utf-8")
    assert "# keep me" in text and "# original note" in text
    assert "MU = { shares = 11.5 }" in text and "NVDA = { shares = 2 }" in text
    remove_position("MU", cfg)
    text = cfg.read_text("utf-8")
    assert "MU = {" not in text and 'w = ["MU"]' in text and "# keep me" in text


def test_the_overview_leads_with_the_portfolio_when_there_are_positions(desk):
    page = desk.get("/").text
    assert 'class="hero"' in page and 'href="/portfolio"' in page and "Portfolio value" in page
    assert page.index('class="hero"') < page.index("Data from the collection")  # first, large


def test_the_portfolio_says_what_needs_a_look_in_plain_words(desk):
    page = desk.get("/portfolio").text
    assert "<span>What needs a look</span>" in page and "MU fell 10" in page  # held and fell 10%
    assert "Needs your attention" in page and page.count("MU fell 10") == 1  # said once
    assert "behaves like" in page and "equal-sized holdings" in page  # not "effective positions"
    assert "how much it typically swings" in page
    assert "z = " in page  # the number stays, behind the wording of the alert


def test_the_flags_are_plain_words():
    from soberbull import commands

    assert set(commands.FLAG_WORDS.values()) == {
        "unusual swings", "moves unlike its benchmark", "average return shifted",
    }  # fmt: skip


# ── importing positions from a broker's file ───────────────────────────────────────────────

EXPORT = "Symbol;Anzahl;Einstandskurs\nMU;12,5;88,0\nKO;3;60,5\nCASH;100;\nTotal;;\n"


def import_post(desk, **data):
    return desk.post("/portfolio/import", data={"csrf": csrf_of(desk), **data}, headers=ORIGIN)


def test_the_portfolio_page_offers_the_import_for_every_state(desk):
    page = desk.get("/portfolio").text
    assert 'id="import"' in page and 'action="/portfolio/import"' in page
    assert 'enctype="multipart/form-data"' in page and 'type="file"' in page
    assert "You see what would be imported before anything is" in page


def test_a_pasted_export_is_checked_first_and_nothing_is_written_yet(desk, tmp_path):
    before = (tmp_path / "c.toml").read_text("utf-8")
    r = import_post(desk, text=EXPORT)
    page = r.text
    assert r.status_code == 200 and "<h1>Import positions</h1>" in page
    assert (
        "2 positions found" in page
        and "symbol: Symbol, shares: Anzahl, cost: Einstandskurs" in page
    )
    assert "<b>KO</b>" in page and "60.50" in page and ">new<" in page
    assert "you hold 10 already" in page  # MU is in the portfolio with 10
    assert "Left out (2)" in page and "a cash or total line, not a position" in page
    assert 'name="existing" value="update"' in page and "Import 2 positions" in page
    assert (tmp_path / "c.toml").read_text("utf-8") == before


def test_a_file_upload_is_read_even_in_the_windows_encoding(desk):
    raw = "Symbol,Quantity,Average Cost\nSAP,4,110.5\n".encode("cp1252") + "Nestlé,1,2\n".encode(
        "cp1252"
    )
    r = desk.post(
        "/portfolio/import",
        data={"csrf": csrf_of(desk), "text": "ignored when a file is given"},
        files={"file": ("positions.csv", raw, "text/csv")},
        headers=ORIGIN,
    )
    assert r.status_code == 200 and "<b>SAP</b>" in r.text and "1 position found" in r.text
    assert "Nestlé" not in r.text.split("Left out")[0]  # a name is not a position


def test_what_cannot_be_read_goes_back_with_the_reason(desk):
    for text, words in (
        ("", "Nothing to read"),
        ("some words\nand more", "No table found"),
        ("Symbol,Quantity\nCASH,5\n", "no row held a symbol"),
    ):
        r = import_post(desk, text=text)
        assert r.status_code == 400 and words in r.text and 'href="/portfolio#import"' in r.text
    big = desk.post(
        "/portfolio/import",
        data={"csrf": csrf_of(desk)},
        files={"file": ("big.csv", b"x" * 700_000, "text/csv")},
        headers=ORIGIN,
    )
    assert big.status_code == 400 and "too large" in big.text


def test_text_from_the_file_is_shown_escaped(desk):
    r = import_post(desk, text="Symbol,Quantity\n<script>alert(1)</script>,1\nMU,2\n")
    assert "<script>alert(1)</script>" not in r.text and "&lt;script&gt;alert(1)" in r.text


def test_the_import_keeps_what_you_hold_unless_the_file_should_replace_it(desk, tmp_path):
    rows = '[["MU", 12.5, 88], ["KO", 3, 60.5], ["BTCUSDT", 0.25, null]]'
    r = desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": rows, "existing": "keep"},
        headers=ORIGIN,
    )
    assert r.status_code == 303 and r.headers["location"] == "/portfolio?msg=imported#new-tickers"
    text = (tmp_path / "c.toml").read_text("utf-8")
    assert "KO = { shares = 3, cost = 60.5 }" in text and "BTCUSDT = { shares = 0.25 }" in text
    assert "MU = { shares = 10, cost = 500 }" in text  # kept as it was
    page = desk.get("/portfolio?msg=imported").text
    assert "Positions imported" in page and "already in your portfolio: kept as it is" in page
    assert '<a href="/s/KO">KO</a>' in page and "not fetched" in page
    desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": '[["MU", 12.5, 88]]', "existing": "update"},
        headers=ORIGIN,
    )
    assert "MU = { shares = 12.5, cost = 88 }" in (tmp_path / "c.toml").read_text("utf-8")


def test_a_bad_row_is_reported_on_its_card_and_the_others_still_go_in(desk, tmp_path):
    rows = '[["GOOD", 1, 2], ["bad symbol!", 1, 2], ["ALSO", 2, null]]'
    r = desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": rows},
        headers=ORIGIN,
    )
    assert r.headers["location"] == "/portfolio?msg=import-partly#new-tickers"
    text = (tmp_path / "c.toml").read_text("utf-8")
    assert "GOOD = " in text and "ALSO = " in text and "bad symbol" not in text
    assert "not imported" in desk.get("/portfolio?msg=import-partly").text


def test_the_apply_step_refuses_a_bad_token_and_a_garbled_list(desk, tmp_path):
    before = (tmp_path / "c.toml").read_text("utf-8")
    no_token = desk.post("/portfolio/import/apply", data={"rows": "[]"}, headers=ORIGIN)
    assert no_token.status_code == 403
    for rows in ("not json", '{"a": 1}', '[["X"]]', '[["X", "many", 1]]', "[[1]]" * 3):
        r = desk.post(
            "/portfolio/import/apply", data={"csrf": csrf_of(desk), "rows": rows}, headers=ORIGIN
        )
        assert r.status_code == 400 and "could not be read" in r.text, rows
    too_many = "[" + ",".join(f'["S{i}", 1, null]' for i in range(150)) + "]"
    r = desk.post(
        "/portfolio/import/apply", data={"csrf": csrf_of(desk), "rows": too_many}, headers=ORIGIN
    )
    assert r.status_code == 400
    assert (tmp_path / "c.toml").read_text("utf-8") == before


def test_positions_without_prices_get_a_button_to_fetch_them(tmp_path, monkeypatch, vault):  # noqa: F811
    from soberbull.dashboard.pages.portfolio_import import fetch_button

    html = fetch_button('<input type="hidden" name="csrf" value="t">')
    assert 'action="/runs/start"' in html and 'name="next" value="/portfolio"' in html
    assert "Fetch the prices now" in html


def test_new_positions_that_are_not_fetched_yet_come_with_the_button_to_fetch_them(desk):
    desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": '[["KO", 3, 60.5]]'},
        headers=ORIGIN,
    )
    page = desk.get("/portfolio?msg=imported").text
    jobs = page.split('id="new-tickers"')[1]
    assert "not fetched yet: use the button below" in jobs
    assert 'action="/runs/start"' in jobs and "Fetch the prices now" in jobs


GERMAN_EXPORT = (
    "ISIN;Bezeichnung;Stück;Einstandskurs;Währung\n"
    "DE0007164600;SAP SE;12,5;110,4;EUR\n"
    "US5951121038;Micron <b>Technology</b>;3;85;USD\n"
)


def test_a_file_with_only_isin_and_name_sends_each_row_to_the_search_with_its_numbers(
    desk, tmp_path
):
    before = (tmp_path / "c.toml").read_text("utf-8")
    r = import_post(desk, text=GERMAN_EXPORT)
    page = r.text
    assert r.status_code == 200 and "2 still need a ticker" in page
    assert "Still needs a ticker (2)" in page and "<b>SAP SE</b>" in page
    assert 'href="/search?q=SAP+SE&amp;shares=12.5&amp;cost=110.4&amp;currency=EUR"' in page
    assert "Micron &lt;b&gt;Technology&lt;/b&gt;" in page and "<b>Technology</b>" not in page
    assert 'aria-label="Find the ticker for SAP SE"' in page
    assert 'action="/portfolio/import/apply"' not in page  # nothing to import yet
    assert 'href="/portfolio#import"' in page
    assert (tmp_path / "c.toml").read_text("utf-8") == before


def test_a_mixed_file_imports_the_tickers_and_lists_the_rest_with_the_currency_shown(desk):
    text = (
        "Name,Symbol/ISIN,Quantity,Currency\n"
        "Apple,US0378331005,2,USD\nSAP,SAP,4,EUR\nMicron,MU,3,USD\n"
    )
    page = import_post(desk, text=text).text
    assert "2 positions found, 1 still needs a ticker" in page
    assert "<th>Quoted in</th>" in page and ">EUR<" in page
    assert 'USD <span class="meta">usual</span>' in page and "Import 2 positions" in page
    assert "[&quot;SAP&quot;, 4.0, null, &quot;EUR&quot;]" in page  # SAP alone would be guessed USD
    assert "Still needs a ticker (1)" in page and "q=Apple&amp;shares=2&amp;currency=USD" in page


def test_a_currency_that_differs_from_the_usual_is_written_with_the_position(desk, tmp_path):
    r = desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": '[["SAP", 4, 110, "EUR"], ["KO", 3, 60.5, null]]'},
        headers=ORIGIN,
    )
    assert r.status_code == 303
    text = (tmp_path / "c.toml").read_text("utf-8")
    assert 'SAP = { shares = 4, cost = 110, currency = "EUR" }' in text
    assert "KO = { shares = 3, cost = 60.5 }" in text


def test_replacing_a_position_keeps_its_currency_when_the_file_names_none(
    tmp_path,
    monkeypatch,
    vault,  # noqa: F811
):
    held = PROFILE.replace(
        "MU = { shares = 10, cost = 500 }", 'MU = { shares = 10, cost = 500, currency = "EUR" }'
    )
    assert held != PROFILE
    desk = make_desk(tmp_path, monkeypatch, held)
    desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": '[["MU", 14, 90, null]]', "existing": "update"},
        headers=ORIGIN,
    )
    assert 'MU = { shares = 14, cost = 90, currency = "EUR" }' in (tmp_path / "c.toml").read_text(
        "utf-8"
    )
    desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": '[["MU", 15, 91, "USD"]]', "existing": "update"},
        headers=ORIGIN,
    )
    assert 'MU = { shares = 15, cost = 91, currency = "USD" }' in (tmp_path / "c.toml").read_text(
        "utf-8"
    )


def test_an_unknown_currency_in_the_checked_list_is_refused_and_nothing_is_written(desk, tmp_path):
    before = (tmp_path / "c.toml").read_text("utf-8")
    r = desk.post(
        "/portfolio/import/apply",
        data={"csrf": csrf_of(desk), "rows": '[["SAP", 4, 110, "XXX"]]'},
        headers=ORIGIN,
    )
    assert r.status_code == 400 and "could not be read" in r.text
    assert (tmp_path / "c.toml").read_text("utf-8") == before


def test_adding_a_looked_up_ticker_with_the_numbers_of_an_import_row_keeps_the_currency(
    desk, tmp_path
):
    r = desk.post(
        "/portfolio/add",
        data={
            "csrf": csrf_of(desk), "symbol": "SAP.DEX", "watchlist": "portfolio",
            "shares": "12.5", "cost": "110.4", "currency": "EUR",
        },
        headers=ORIGIN,
    )  # fmt: skip
    assert r.status_code == 303
    assert '"SAP.DEX" = { shares = 12.5, cost = 110.4, currency = "EUR" }' in (
        tmp_path / "c.toml"
    ).read_text("utf-8")


def test_the_tools_stay_shut_until_you_act_and_then_open_by_themselves(desk):
    shut = desk.get("/portfolio").text
    assert '<details class="src manage" id="manage">' in shut  # not open: the page is for reading
    assert 'id="manage-positions"' in shut and 'id="currency"' in shut  # but they are all there
    for url in ("/portfolio?open=manage", "/portfolio?msg=position-updated"):
        assert '<details class="src manage" id="manage" open>' in desk.get(url).text, url
    csrf = csrf_of(desk)
    bad = desk.post(
        "/portfolio/add", data={"csrf": csrf, "symbol": "X", "shares": "n"}, headers=ORIGIN
    )
    assert bad.status_code == 400 and 'id="manage" open>' in bad.text  # the refusal is in view


def test_change_currency_beside_the_value_opens_the_tools(desk):
    page = desk.get("/portfolio").text
    assert 'href="/portfolio?open=manage#currency">Change currency</a>' in page


class FakeDigest:
    def __init__(self, attention=(), info=(), routine=()):
        self.summary = "Quiet: nothing needs attention."
        self._tiers = {"attention": attention, "info": info, "routine": routine}

    def tier(self, name):
        return [{"text": t} for t in self._tiers[name]]


def test_the_compact_list_shows_what_needs_attention_and_folds_the_rest_away():
    from soberbull.dashboard.parts import tiers_html

    html = tiers_html(
        FakeDigest(["A fell 9%"], ["B is chatter"], ["C filed a form"]), summary=False, compact=True
    )
    assert "Needs your attention" in html and "A fell 9%" in html
    assert "<summary>For information and routine (2)</summary>" in html
    assert html.index("A fell 9%") < html.index("<details") < html.index("B is chatter")
    assert "Quiet" not in html and "For information</h2>" not in html


def test_the_compact_list_says_it_is_quiet_when_nothing_needs_attention():
    from soberbull.dashboard.parts import tiers_html

    html = tiers_html(FakeDigest(), summary=False, compact=True)
    assert "Quiet: nothing needs attention." in html and "<details" not in html
    full = tiers_html(FakeDigest(["A fell 9%"], ["B"], []))
    assert "For information</h2>" in full and "Quiet" in full  # Brief and symbol page unchanged
