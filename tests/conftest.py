from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from soberbull.connectors.base import ConnectorError, NewsItem
from soberbull.connectors.binance import parse_klines

FIX = Path(__file__).parent / "fixtures"


def load_bars(symbol: str) -> pd.DataFrame:
    return parse_klines(json.loads((FIX / f"binance_{symbol}_1d.json").read_text()))


class FixturePrices:
    name = "fixture"

    def __init__(self):
        self.calls: list[str] = []

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        self.calls.append(symbol)
        try:
            return load_bars(symbol.upper())
        except FileNotFoundError as exc:
            raise ConnectorError(f"no fixture for {symbol}") from exc


class FixtureNews:
    name = "fixture-news"

    def __init__(self, items=None, error: str | None = None):
        self.items = items or []
        self.error = error

    def search(self, query, since, until, limit: int = 15) -> list[NewsItem]:
        if self.error:
            raise ConnectorError(self.error)
        return self.items


@pytest.fixture
def prices() -> FixturePrices:
    return FixturePrices()


@pytest.fixture(autouse=True)
def _no_waiting_for_the_disk(monkeypatch):
    """A test's database is thrown away, so nothing in it has to survive a power cut. Waiting for
    the disk after each of some 27,000 commits took more than half of the time on Windows. Locks,
    transactions and rollbacks work as before."""
    connect = sqlite3.connect

    def quick(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA journal_mode=MEMORY")
        return db

    monkeypatch.setattr(sqlite3, "connect", quick)


@pytest.fixture(autouse=True)
def _no_user_environment_fallback(monkeypatch):
    monkeypatch.setenv("SOBERBULL_NO_REGISTRY", "1")
    monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")


USER_SETTINGS = (
    "ALPHAVANTAGE_API_KEY",
    "TWELVEDATA_API_KEY",
    "SOBERBULL_CONTACT",
    "FRED_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)


@pytest.fixture(autouse=True)
def _a_clean_machine(monkeypatch):
    """Tests run as on a fresh machine and on CI: none of the owner's keys or contact settings is
    visible. A test that needs one sets it itself. (A test once passed here only because the
    owner's own SOBERBULL_CONTACT was set, and failed on every CI machine.)"""
    for name in USER_SETTINGS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _isolated_profile(monkeypatch, tmp_path_factory):
    folder = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("SOBERBULL_CONFIG", str(folder / "config.toml"))
    monkeypatch.setenv("SOBERBULL_STORE", str(folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_CACHE", str(folder / "cache"))
    # `demo.use` writes these into the process; set here, they are put back after every test (a
    # demo desk once stayed behind and decided what later tests saw)
    monkeypatch.setenv("SOBERBULL_DESK", str(folder / "desk.json"))
    monkeypatch.setenv("SOBERBULL_UI", str(folder / "ui.json"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
