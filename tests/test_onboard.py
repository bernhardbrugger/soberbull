from __future__ import annotations

import re

import pytest
from starlette.testclient import TestClient

from soberbull import cli, onboard, profile
from soberbull.dashboard import create_app
from soberbull.providers import Providers
from soberbull.store import Store

from .conftest import FixtureNews, FixturePrices
from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401


class FixtureProviders(Providers):
    def __init__(self, config):
        super().__init__(config)
        self._prices = FixturePrices()

    def prices(self, name):
        return self._prices

    def news(self, name):
        return FixtureNews([])


def test_suggestions_fit_the_asset_class(tmp_path):
    empty = profile.parse("")
    equity = onboard.suggest("mu", empty)
    assert (equity.provider, equity.benchmark, equity.news, equity.filings) == (
        "alphavantage",
        "SPY",
        "alphavantage",
        True,
    )
    crypto = onboard.suggest("BTCUSDT", empty)
    assert (crypto.provider, crypto.benchmark, crypto.news, crypto.filings) == (
        "binance",
        "ETHUSDT",
        "none",
        False,
    )
    assert onboard.suggest("SPY", empty).benchmark is None  # not its own benchmark


def test_ensure_ticker_writes_settings_watchlist_and_position(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text("# my notes stay\n", encoding="utf-8")
    setup = onboard.ensure_ticker("mu", shares=10, cost=85.5, path=cfg)
    text = cfg.read_text("utf-8")
    assert "# my notes stay" in text
    prof = profile.parse(text)
    assert prof.symbols["MU"].benchmark == "SPY" and prof.symbols["MU"].filings is True
    assert prof.watchlists["portfolio"] == ("MU",)
    assert prof.portfolio.positions["MU"].shares == 10
    assert setup.created_block and setup.watchlist_added and setup.position_added
    # A second add changes nothing and never overwrites hand-tuned settings
    again = onboard.ensure_ticker("MU", path=cfg)
    assert not again.created_block and not again.watchlist_added
    assert cfg.read_text("utf-8").count("[symbols.MU]") == 1
    with pytest.raises(profile.ProfileError, match="already in"):
        onboard.ensure_ticker("MU", shares=1, path=cfg)


def test_add_to_watchlist_creates_extends_and_keeps_lists(tmp_path):
    cfg = tmp_path / "c.toml"
    profile.add_to_watchlist("mu", "portfolio", cfg)
    profile.add_to_watchlist("NVDA", "portfolio", cfg)
    profile.add_to_watchlist("BTCUSDT", "crypto", cfg)
    prof = profile.load(cfg)
    assert prof.watchlists == {"portfolio": ("MU", "NVDA"), "crypto": ("BTCUSDT",)}
    _, added = profile.add_to_watchlist("MU", "portfolio", cfg)
    assert added is False
    cfg.write_text('[watchlists]\nmain = [\n    "MU",\n]\n', encoding="utf-8")
    profile.add_to_watchlist("AMD", "main", cfg)
    assert profile.load(cfg).watchlists["main"] == ("MU", "AMD")
    with pytest.raises(profile.ProfileError):
        profile.add_to_watchlist("X", "bad name!", cfg)


def test_collect_ticker_fetches_a_crypto_pair_and_its_benchmark(tmp_path):
    cfg = tmp_path / "c.toml"
    onboard.ensure_ticker("BTCUSDT", path=cfg)
    store_path = tmp_path / "s.sqlite"
    report = onboard.collect_ticker(FixtureProviders(str(cfg)), "BTCUSDT", store_path)
    assert report.outcomes and all(o.status == "ok" for o in report.outcomes)
    labels = [o.label for o in report.outcomes]
    assert "prices/binance:BTCUSDT" in labels and "prices/binance:ETHUSDT" in labels
    store = Store(store_path)
    assert not store.bars_as_of("binance", "BTCUSDT").empty
    store.close()


def test_collect_ticker_names_the_missing_key_instead_of_failing(tmp_path, monkeypatch):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    cfg = tmp_path / "c.toml"
    onboard.ensure_ticker("MU", path=cfg)
    report = onboard.collect_ticker(FixtureProviders(str(cfg)), "MU", tmp_path / "s.sqlite")
    assert report.outcomes and all(o.status == "skipped" for o in report.outcomes)
    assert report.missing_settings == ["ALPHAVANTAGE_API_KEY", "SOBERBULL_CONTACT"]
    assert "needs ALPHAVANTAGE_API_KEY" in report.describe()


def test_split_symbols_and_the_cli(tmp_path, capsys):
    assert onboard.split_symbols(" mu,NVDA  btcusdt;MU ") == ["MU", "NVDA", "BTCUSDT"]
    with pytest.raises(profile.ProfileError):
        onboard.split_symbols("a b!c")
    cfg = tmp_path / "c.toml"
    assert cli.main(["--config", str(cfg), "config", "add-ticker", "BTCUSDT", "--no-fetch"]) == 0
    out = capsys.readouterr().out
    assert "BTCUSDT" in out and "watchlist portfolio" in out
    assert profile.load(cfg).watchlists["portfolio"] == ("BTCUSDT",)
    assert (
        cli.main(["--config", str(cfg), "config", "add-ticker", "MU", "NVDA", "--shares", "1"]) == 2
    )
    assert "MU" not in profile.load(cfg).symbols  # refused before anything was written


@pytest.fixture
def desk(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_CONFIG", str(tmp_path / "c.toml"))
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "desk.sqlite"))
    prov = OfflineProviders(tmp_path)
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c, tmp_path


def test_adding_tickers_in_the_dashboard_sets_up_and_fetches_them(desk):
    c, tmp_path = desk
    csrf = csrf_of(c)
    r = c.post(
        "/portfolio/add",
        data={"csrf": csrf, "symbol": "BTCUSDT, ETHUSDT", "watchlist": "crypto", "fetch": "1"},
        headers=ORIGIN,
    )
    assert r.status_code == 303
    assert r.headers["location"] == "/portfolio?msg=ticker#new-tickers"
    written = (tmp_path / "c.toml").read_text("utf-8")
    assert "[symbols.BTCUSDT]" in written and 'crypto = ["BTCUSDT", "ETHUSDT"]' in written
    c.app.state.ticker_thread.join(timeout=30)
    page = c.get("/portfolio").text
    assert "New tickers" in page and "BTCUSDT" in page and "fetched" in page
    assert "Watching, not held" in page and "crypto" in page
    store = Store(tmp_path / "desk.sqlite")
    assert not store.bars_as_of("binance", "BTCUSDT").empty
    store.close()


def test_adding_tickers_reports_missing_keys_with_a_setup_link(desk):
    c, tmp_path = desk
    csrf = csrf_of(c)
    r = c.post(
        "/portfolio/add",
        data={"csrf": csrf, "symbol": "MU", "fetch": "1"},
        headers=ORIGIN,
    )
    assert r.status_code == 303
    c.app.state.ticker_thread.join(timeout=30)
    page = c.get("/portfolio").text
    assert "ALPHAVANTAGE_API_KEY" in page and "/setup#key-ALPHAVANTAGE_API_KEY" in page
    assert profile.load(tmp_path / "c.toml").symbols["MU"].filings is True


def test_shares_for_several_tickers_at_once_is_refused_before_writing(desk):
    c, tmp_path = desk
    csrf = csrf_of(c)
    r = c.post(
        "/portfolio/add",
        data={"csrf": csrf, "symbol": "MU, NVDA", "shares": "3"},
        headers=ORIGIN,
    )
    assert r.status_code == 400 and "single ticker" in r.text
    assert not (tmp_path / "c.toml").exists()


def test_the_empty_portfolio_puts_the_form_before_the_explanation(desk):
    # On a phone the empty page once opened with eight lines of prose before the first field.
    c, _ = desk
    page = c.get("/portfolio").text
    head = page.index("<h1>Portfolio</h1>")
    field = page.index('<input name="symbol"', head)
    prose = " ".join(re.sub(r"<[^>]+>", " ", page[head:field]).split())
    assert len(prose) < 120, prose
    assert field < page.index("Several symbols at once", head)


def test_setup_key_flow_lands_on_the_card_and_names_the_next_step(desk):
    c, _ = desk
    csrf = csrf_of(c)
    r = c.post(
        "/setup/key",
        data={"name": "ALPHAVANTAGE_API_KEY", "value": "v", "csrf": csrf},
        headers=ORIGIN,
    )
    loc = "/setup?msg=stored&name=ALPHAVANTAGE_API_KEY#key-ALPHAVANTAGE_API_KEY"
    assert r.headers["location"] == loc
    page = c.get(loc).text
    assert "is saved" in page and "add a ticker" in page
    assert 'id="key-ALPHAVANTAGE_API_KEY"' in page
    assert "Replace value" in page
