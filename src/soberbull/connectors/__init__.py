from __future__ import annotations

from pathlib import Path

import pandas as pd

from .alphavantage import AlphaVantage, AlphaVantageNews
from .base import ConnectorError, NewsItem, NewsProvider, PriceProvider
from .binance import BinancePublic
from .gdelt import GdeltDoc
from .rss import NasdaqRss
from .sec import SecFilings


class CsvFolder:
    """Offline prices from <folder>/<SYMBOL>.csv with columns date,open,high,low,close,volume."""

    name = "csv"

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        path = self.folder / f"{symbol.upper()}.csv"
        if not path.exists():
            raise ConnectorError(f"csv: {path} not found")
        df = pd.read_csv(path, parse_dates=["date"], index_col="date").sort_index()
        return df[["open", "high", "low", "close", "volume"]].astype(float).tail(days)


def price_provider(name: str, csv_dir: str | None = None) -> PriceProvider:
    """A price source by id: the registered connectors, or a local folder of CSV files."""
    if name == "csv":
        if not csv_dir:
            raise ConnectorError("csv: pass --csv-dir")
        return CsvFolder(csv_dir)
    from .. import registry

    return registry.create("prices", name)


__all__ = [
    "AlphaVantage",
    "AlphaVantageNews",
    "BinancePublic",
    "ConnectorError",
    "CsvFolder",
    "GdeltDoc",
    "NasdaqRss",
    "NewsItem",
    "NewsProvider",
    "PriceProvider",
    "SecFilings",
    "price_provider",
]
