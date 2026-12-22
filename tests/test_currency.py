"""Currencies: what a symbol is quoted in, the ECB's rates between any two, a portfolio shown in
another currency than its prices, and the page where you choose it."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pandas as pd
import pytest
from starlette.testclient import TestClient

from soberbull import collector, fx
from soberbull import profile as profile_mod
from soberbull.analytics import portfolio as pf
from soberbull.dashboard import create_app
from soberbull.dashboard.pages import portfolio as portfolio_page
from soberbull.profile import ProfileError, parse
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401
from .test_morning import bars

DAYS = pd.bdate_range("2026-10-01", periods=40)


def series(values, index=DAYS) -> pd.Series:
    return pd.Series(values, index=index, dtype=float)


def macro(store: Store, cur: str, values: list[float]) -> None:
    frame = pd.DataFrame({"value": values}, index=DAYS[: len(values)])
    store.save_macro(fx.PROVIDER, fx.series_id(cur), frame)


# ── what a symbol is quoted in ───────────────────────────────────────────────────────────────


def test_a_symbols_currency_is_read_from_the_position_or_guessed_and_the_guess_is_plain():
    assert fx.guess("MU") == "USD" and fx.guess("btcusdt") == "USD"
    assert fx.guess("SAP.DEX") == "EUR" and fx.guess("ETHUSDC") == "USD"
    assert fx.guess("TSCO.LON") == "GBX" and fx.guess("NESN.SWX") == "CHF"
    prof = parse(
        "[portfolio]\ncurrency = 'EUR'\n[portfolio.positions]\n"
        "MU = { shares = 1 }\nSAP = { shares = 2, currency = 'eur' }\n"
        '"XYZ.DEX" = { shares = 3 }\n'
    )
    assert fx.quotes_of(prof) == {"MU": "USD", "SAP": "EUR", "XYZ.DEX": "EUR"}
    assert prof.portfolio.positions["SAP"].currency == "EUR"


def test_only_the_rates_that_are_needed_are_asked_for():
    def need(base, *lines):
        text = f"[portfolio]\ncurrency = '{base}'\n[portfolio.positions]\n" + "\n".join(lines)
        return fx.needed(parse(text))

    assert need("USD", "MU = { shares = 1 }") == []  # nothing to convert
    assert need("EUR", "MU = { shares = 1 }") == ["USD"]  # the euro itself needs no series
    assert need("USD", '"SAP.DEX" = { shares = 1 }') == ["USD"]
    assert need("GBP", "MU = { shares = 1 }", '"T.LON" = { shares = 1 }') == ["GBP", "USD"]
    assert need("GBP", '"T.LON" = { shares = 1 }') == []  # pence in pounds: a fixed factor
    assert fx.series_id("usd") == "EXR/D.USD.EUR.SP00.A"


def test_the_profile_refuses_a_currency_that_is_not_three_letters():
    bad = "[portfolio.positions]\nMU = { shares = 1, currency = 'dollars' }\n"
    with pytest.raises(ProfileError, match="currency: three letters"):
        parse(bad)
    with pytest.raises(ProfileError, match="portfolio.currency"):
        parse("[portfolio]\ncurrency = 'euro'\n")


# ── the ECB's rates ──────────────────────────────────────────────────────────────────────────


@pytest.fixture
def rates(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    macro(st, "USD", [1.10, 1.20, 1.25])  # USD per euro
    macro(st, "GBP", [0.80, 0.80, 0.84])  # GBP per euro
    yield st
    st.close()


def test_a_rate_between_any_two_currencies_goes_through_the_euro(rates):
    eur_usd = fx.rate(rates, "USD", "EUR")  # euros per dollar
    assert eur_usd is not None and list(eur_usd.round(6)) == [
        round(1 / 1.10, 6),
        round(1 / 1.20, 6),
        round(1 / 1.25, 6),
    ]
    usd_per_eur = fx.rate(rates, "EUR", "USD")
    assert usd_per_eur is not None and list(usd_per_eur) == [1.10, 1.20, 1.25]
    cross = fx.rate(rates, "USD", "GBP")  # pounds per dollar
    assert cross is not None and cross.iloc[-1] == pytest.approx(0.84 / 1.25)
    assert fx.rate(rates, "EUR", "EUR") is None and fx.rate(rates, "USD", "USD") is None


def test_pence_are_a_hundredth_of_a_pound_and_a_missing_rate_is_none_not_a_guess(rates):
    pence_in_pounds = fx.rate(rates, "GBX", "GBP")
    assert pence_in_pounds is not None and pence_in_pounds.iloc[0] == 0.01
    pence_in_euro = fx.rate(rates, "GBX", "EUR")
    assert pence_in_euro is not None and pence_in_euro.iloc[-1] == pytest.approx(0.01 / 0.84)
    assert fx.rate(rates, "JPY", "EUR") is None  # nothing stored for it
    assert fx.rate(rates, "XXX", "EUR") is None


def test_a_store_returns_a_series_in_date_order_as_last_revised(rates):
    got = rates.macro_series(fx.PROVIDER, fx.series_id("USD"))
    assert list(got) == [1.10, 1.20, 1.25] and got.index.is_monotonic_increasing
    rates.save_macro(
        fx.PROVIDER, fx.series_id("USD"), pd.DataFrame({"value": [1.11]}, index=DAYS[:1])
    )
    assert rates.macro_series(fx.PROVIDER, fx.series_id("USD")).iloc[0] == 1.11
    assert rates.macro_series("ecb", "nothing").empty


# ── the portfolio in another currency ────────────────────────────────────────────────────────


def test_each_day_is_converted_at_its_own_rate_and_gaps_use_the_last_known_rate():
    close = series([100.0, 100.0, 100.0, 100.0], DAYS[:4])
    rate = series([0.9, 1.0], DAYS[[0, 2]])  # no rate on days 2 and 4: the last one holds
    assert list(pf.convert(close, rate)) == [90.0, 90.0, 100.0, 100.0]
    late = series([2.0, 2.0], DAYS[2:4])
    assert list(pf.convert(late, series([0.5], DAYS[:1]))) == [1.0, 1.0]  # rate older than closes
    assert pf.convert(series([1.0, 1.0], DAYS[:2]), series([2.0], DAYS[5:6])).empty


def view_of(shares, cost, closes, rate_values, quote="USD", base="EUR"):
    positions = {"MU": profile_mod.Position(shares, cost, quote)}
    rate = series(rate_values, DAYS[: len(rate_values)]) if rate_values else None
    return pf.analyse(
        positions,
        {"MU": closes},
        100.0,
        base,
        {"MU": quote},
        {"MU": rate} if rate is not None else {},
    )


def test_value_gain_and_history_are_in_the_portfolios_currency_and_the_gain_is_the_stocks_own():
    closes = series([50.0] * 38 + [60.0, 66.0])
    view = view_of(10, 50.0, closes, [0.9] * 40)
    h = view.holdings[0]
    assert h.price == pytest.approx(59.4) and h.local_price == 66.0 and h.currency == "USD"
    assert h.value == pytest.approx(594.0) and view.invested == pytest.approx(594.0)
    assert view.total == pytest.approx(694.0)  # cash is in the portfolio's currency already
    assert h.pnl == pytest.approx(10 * (59.4 - 45.0))  # the cost converted at today's rate
    assert h.pnl_pct == pytest.approx(66.0 / 50.0 - 1)  # the stock's own gain, not the rate's
    assert view.pnl_pct == pytest.approx(0.32)
    assert view.conversions == [("USD", 0.9, f"{DAYS[39]:%Y-%m-%d}")]
    assert view.history is not None and view.history.iloc[-1] == pytest.approx(594.0)
    assert "converted into EUR" in "\n".join(pf.summary_lines(view, "EUR"))


def test_a_moving_rate_moves_the_value_in_the_portfolios_currency():
    closes = series([100.0] * 40)
    flat = view_of(1, None, closes, [1.0] * 40)
    falling = view_of(1, None, closes, [1.0] * 39 + [0.9])
    assert flat.day_ret == 0.0 and falling.day_ret == pytest.approx(-0.1)


def test_without_a_rate_a_foreign_holding_is_named_and_left_out_not_added_up_wrong():
    view = view_of(10, 50.0, series([50.0] * 40), None)
    assert view.unconverted == ["MU"] and view.holdings == [] and view.total == 100.0
    text = "\n".join(
        pf.summary_lines(
            pf.analyse(
                {
                    "MU": profile_mod.Position(1, None, "USD"),
                    "SAP": profile_mod.Position(1, None, "EUR"),
                },
                {"MU": series([50.0] * 40), "SAP": series([100.0] * 40)},
                0.0,
                "EUR",
                {"MU": "USD", "SAP": "EUR"},
                {},
            ),
            "EUR",
        )
    )
    assert "No exchange rate stored yet for MU" in text and "SAP" not in text.split("MU")[1][:5]


def test_a_holding_in_the_portfolios_own_currency_needs_no_rate_and_is_unchanged():
    closes = series([10.0, 11.0, 12.0], DAYS[:3])
    view = view_of(2, 5.0, closes, None, quote="EUR", base="EUR")
    h = view.holdings[0]
    assert h.currency == "" and h.local_price is None and h.value == 24.0
    assert h.pnl == pytest.approx(14.0) and view.conversions == [] and view.unconverted == []


# ── the profile file ─────────────────────────────────────────────────────────────────────────

FILE = (
    "# my desk\n[portfolio]\ncash = 100  # keep\n\n[portfolio.positions]\n"
    "MU = { shares = 10, cost = 50 }\n"
)


def test_positions_keep_and_drop_their_currency_without_touching_other_text(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(FILE, encoding="utf-8")
    profile_mod.update_position("MU", 10, 50, p, currency="usd")
    assert 'MU = { shares = 10, cost = 50, currency = "USD" }' in p.read_text(encoding="utf-8")
    assert parse(p.read_text(encoding="utf-8")).portfolio.positions["MU"].currency == "USD"
    profile_mod.update_position("MU", 10, 50, p)  # automatic again: the override is dropped
    assert "currency =" not in p.read_text(encoding="utf-8").split("[portfolio.positions]")[1]
    profile_mod.add_position("SAP.DEX", 3, None, p, currency="EUR")
    assert '"SAP.DEX" = { shares = 3, currency = "EUR" }' in p.read_text(encoding="utf-8")
    with pytest.raises(ProfileError, match="three letters"):
        profile_mod.add_position("X", 1, None, p, currency="euro")
    assert "# my desk" in p.read_text(encoding="utf-8") and "# keep" in p.read_text(
        encoding="utf-8"
    )


def test_the_base_currency_is_changed_in_place_added_or_refused(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(FILE, encoding="utf-8")
    profile_mod.set_base_currency("eur", p)  # no line yet: added under [portfolio]
    text = p.read_text(encoding="utf-8")
    assert 'currency = "EUR"' in text and "cash = 100  # keep" in text and "# my desk" in text
    profile_mod.set_base_currency("GBP", p)  # replaced, never duplicated
    text = p.read_text(encoding="utf-8")
    assert text.count("currency") == 1 and parse(text).portfolio.currency == "GBP"
    bare = tmp_path / "bare.toml"
    profile_mod.set_base_currency("CHF", bare)  # no file at all
    assert parse(bare.read_text(encoding="utf-8")).portfolio.currency == "CHF"
    before = p.read_text(encoding="utf-8")
    with pytest.raises(ProfileError, match="three letters"):
        profile_mod.set_base_currency("pounds", p)
    assert p.read_text(encoding="utf-8") == before


def test_a_collection_asks_for_the_rates_only_when_something_held_needs_them():
    mixed = parse("[portfolio]\ncurrency='EUR'\n[portfolio.positions]\nMU = { shares = 1 }\n")
    labels = [t.label for t in collector.plan(mixed)]
    assert "macro/ecb:EXR/D.USD.EUR.SP00.A" in labels
    same = parse("[portfolio.positions]\nMU = { shares = 1 }\n")
    assert not [t for t in collector.plan(same) if t.kind == "macro"]
    assert not [t for t in collector.plan(mixed, what=("prices",)) if t.kind == "macro"]


# ── the page ─────────────────────────────────────────────────────────────────────────────────

PROFILE = (
    "[defaults]\nprovider = 'alphavantage'\n[watchlists]\nw = ['MU']\n"
    "[portfolio]\ncash = 1000\ncurrency = 'EUR'\n[portfolio.positions]\n"
    'MU = { shares = 10, cost = 50 }\n"SAP.DEX" = { shares = 4 }\n'
)


@pytest.fixture
def desk(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    config = tmp_path / "c.toml"
    config.write_text(PROFILE, encoding="utf-8")
    monkeypatch.setenv("SOBERBULL_CONFIG", str(config))
    path = tmp_path / "desk.sqlite"
    monkeypatch.setenv("SOBERBULL_STORE", str(path))
    st = Store(path)
    yesterday = datetime(2026, 11, 2, tzinfo=UTC)
    st.save_bars("alphavantage", "MU", bars(yesterday, 0.01, n=150))
    st.save_bars("alphavantage", "SAP.DEX", bars(yesterday, 0.01, n=150, seed=2))
    run = st.start_run("prices", yesterday.isoformat(timespec="seconds"))
    st.finish_run(run)
    days = pd.date_range(end="2026-11-02", periods=150, freq="D")
    st.save_macro(fx.PROVIDER, fx.series_id("USD"), pd.DataFrame({"value": 1.25}, index=days))
    st.close()
    started: list[object] = []

    class NoThread:  # the page's own background fetch is recorded, never run
        def __init__(self, target=None, daemon=None):
            self.target = target

        def start(self):
            started.append(self.target)

    monkeypatch.setattr(portfolio_page, "threading", SimpleNamespace(Thread=NoThread))
    prov = OfflineProviders(tmp_path)
    prov.profile = lambda: profile_mod.load(config)  # type: ignore[method-assign]
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    c.config_, c.started_ = config, started
    return c


def test_the_page_converts_says_how_and_shows_the_quote_next_to_the_value(desk):
    page = desk.get("/portfolio").text
    assert "converted into EUR at the ECB" in page and "1 USD = 0.8000 EUR" in page
    assert '<td class="num-r">' in page and '<span class="muted">USD</span>' in page
    assert "Change currency" in page and 'id="currency"' in page
    assert 'action="/portfolio/currency"' in page
    assert "EUR</span>" in page or " EUR" in page
    assert "quoted in USD (guessed)" in page and "quoted in EUR (guessed)" in page
    assert "No exchange rate stored yet" not in page


def test_choosing_another_currency_rewrites_one_line_and_fetches_the_rates(desk):
    r = desk.post(
        "/portfolio/currency", data={"csrf": csrf_of(desk), "currency": "usd"}, headers=ORIGIN
    )
    assert r.status_code == 303 and r.headers["location"] == "/portfolio?msg=currency-set#currency"
    text = desk.config_.read_text(encoding="utf-8")
    assert 'currency = "USD"' in text and text.count("currency") == 1 and len(desk.started_) == 1
    assert "Currency changed." in desk.get("/portfolio?msg=currency-set").text


def test_a_currency_that_is_not_on_the_list_or_a_missing_token_is_refused(desk):
    bad = desk.post(
        "/portfolio/currency", data={"csrf": csrf_of(desk), "currency": "XXX"}, headers=ORIGIN
    )
    assert bad.status_code == 400 and "choose one from the list" in bad.text
    assert "currency = 'EUR'" in desk.config_.read_text(encoding="utf-8")
    assert (
        desk.post("/portfolio/currency", data={"currency": "USD"}, headers=ORIGIN).status_code
        == 403
    )
    # pence are a quote, not something to show a portfolio in
    gbx = desk.post(
        "/portfolio/currency", data={"csrf": csrf_of(desk), "currency": "GBX"}, headers=ORIGIN
    )
    assert gbx.status_code == 400


def test_a_position_can_be_told_its_currency_and_a_bad_one_is_refused(desk):
    token = csrf_of(desk)
    data = {"csrf": token, "symbol": "SAP.DEX", "shares": "4", "cost": "", "currency": "CHF"}
    assert desk.post("/portfolio/position", data=data, headers=ORIGIN).status_code == 303
    saved = desk.config_.read_text(encoding="utf-8")
    assert '"SAP.DEX" = { shares = 4, currency = "CHF" }' in saved
    assert "quoted in CHF (set)" in desk.get("/portfolio").text
    data["currency"] = "ZZZ"
    assert desk.post("/portfolio/position", data=data, headers=ORIGIN).status_code == 400


def test_adding_shares_with_a_currency_stores_it_and_a_ticker_alone_ignores_it(desk):
    token = csrf_of(desk)
    add = {"csrf": token, "symbol": "NVDA", "shares": "2", "cost": "", "currency": "EUR"}
    assert desk.post("/portfolio/add", data=add, headers=ORIGIN).status_code == 303
    text = desk.config_.read_text(encoding="utf-8")
    assert 'NVDA = { shares = 2, currency = "EUR" }' in text
    watch = {"csrf": token, "symbol": "AMD", "shares": "", "cost": "", "currency": "EUR"}
    assert desk.post("/portfolio/add", data=watch, headers=ORIGIN).status_code == 303
    assert "AMD =" not in desk.config_.read_text(encoding="utf-8").split("[portfolio.positions]")[1]
    weird = {**add, "symbol": "ORCL", "currency": "ZZZ"}
    assert desk.post("/portfolio/add", data=weird, headers=ORIGIN).status_code == 400


def test_a_missing_rate_is_said_in_words_on_the_page(desk):
    st = Store(__import__("os").environ["SOBERBULL_STORE"])
    st.db.execute("DELETE FROM macro_obs")
    st.db.commit()
    st.close()
    page = desk.get("/portfolio").text
    assert "No exchange rate stored yet for MU" in page
    assert "converted into" not in page and "Shown in EUR." in page
