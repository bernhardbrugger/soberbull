from __future__ import annotations

import pandas as pd

from .base import ConnectorError, get_json

BASE = "https://data-api.binance.vision/api/v3/klines"


def parse_klines(rows: list[list]) -> pd.DataFrame:
    """Binance kline rows -> daily bars indexed by UTC date."""
    if not rows:
        raise ConnectorError("binance: no bars returned")
    df = pd.DataFrame(
        {
            "open": [float(r[1]) for r in rows],
            "high": [float(r[2]) for r in rows],
            "low": [float(r[3]) for r in rows],
            "close": [float(r[4]) for r in rows],
            "volume": [float(r[5]) for r in rows],
        },
        index=pd.to_datetime([r[0] for r in rows], unit="ms", utc=True)
        .tz_localize(None)
        .normalize(),
    )
    df.index.name = "date"
    return df


class BinancePublic:
    """Keyless public market data (crypto, daily). Documented market-data host, read only."""

    name = "binance"

    def daily(self, symbol: str, days: int = 400) -> pd.DataFrame:
        rows = get_json(
            BASE, {"symbol": symbol.upper(), "interval": "1d", "limit": min(days, 1000)}
        )
        if isinstance(rows, dict):
            raise ConnectorError(f"binance: {rows.get('msg', rows)}")
        return parse_klines(rows)
