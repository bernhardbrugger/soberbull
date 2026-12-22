"""Invented data for the demo's ideas list: insider purchases at made-up companies, their prices,
and a record of past ideas whose results come from a random generator without any edge, so the
demo's record looks like what chance alone gives."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .connectors.base import InsiderTrade
from .store import Store

PROVIDER, BENCH = "alphavantage", "DEMOX"
# symbol: (last close, noise, beta, shares a day); WAYNX and UMBRX are bought in `demo._scan`
PRICES = {
    "WAYNX": (22.60, 0.016, 0.3, 900_000), "UMBRX": (25.90, 0.022, 0.6, 700_000),
    "NAKAX": (54.10, 0.012, 0.2, 400_000), "TYRLX": (18.20, 0.018, 1.0, 1_200_000),
    "STARX": (3.10, 0.030, 0.4, 60_000),
}  # fmt: skip
CEO, CFO = "Chief Executive Officer", "Chief Financial Officer"
BUYS = (  # (symbol, company, owner, role, code, days ago, dollars, price)
    ("NAKAX", "Nakatomi Trading (demo)", "Hal Demo", CFO, "P", 12, 62_000, 53.0),
    ("NAKAX", "Nakatomi Trading (demo)", "Ivy Demo", "Director", "P", 10, 31_000, 53.6),
    ("TYRLX", "Tyrell Optics (demo)", "Jon Demo", "Director", "P", 8, 58_000, 16.1),
    ("TYRLX", "Tyrell Optics (demo)", "Kim Demo", "Director", "P", 6, 24_000, 16.4),
    ("TYRLX", "Tyrell Optics (demo)", "Lea Demo", "General Counsel", "S", 5, 90_000, 17.9),
    ("STARX", "Starkweather Mining (demo)", "Max Demo", CEO, "P", 3, 71_000, 3.0),
)  # fmt: skip
PAST = 24  # past ideas in the record
DAYS = 160


def _bars(close: np.ndarray, volume: float, index: pd.DatetimeIndex) -> pd.DataFrame:
    return pd.DataFrame(
        {"open": close, "high": close * 1.01, "low": close * 0.99, "close": close,
         "volume": float(volume)}, index=index,
    )  # fmt: skip


def fill(store: Store, now: datetime, stamp: str) -> None:
    for n, (sym, name, owner, role, code, ago, value, price) in enumerate(BUYS):
        filed = (now - timedelta(days=ago)).date()
        store.scan_save_trades(name, [InsiderTrade(
            f"0096-26-{n:06d}", sym, owner, role, code, (filed - timedelta(days=2)).isoformat(),
            filed.isoformat(), round(value / price), price, float(value), code == "P", False,
            9000.0, "https://demo.invalid/form4")])  # fmt: skip
    market = store.bars_as_of(PROVIDER, BENCH)["close"].pct_change().dropna().tail(DAYS)
    index = pd.DatetimeIndex(market.index)
    for k, (sym, (last, noise, beta, volume)) in enumerate(PRICES.items()):
        moves = beta * market.to_numpy() + np.random.default_rng(60 + k).normal(0, noise, DAYS)
        close = np.cumprod(1 + moves)
        store.save_bars(PROVIDER, sym, _bars(close * last / close[-1], volume, index), now=stamp)
    for sym in ("NAKAX", "TYRLX", "UMBRX"):  # noted a few days ago; the others are new
        noted = (now - timedelta(days=4)).date().isoformat()
        store.idea_note(sym, noted, PROVIDER, BENCH, 5, 0.02)
    rng = np.random.default_rng(5)
    for k in range(PAST):
        sym = f"PAST{k:02d}"
        close = 20 * np.cumprod(1 + market.to_numpy() + rng.normal(0, 0.017, DAYS))
        store.save_bars(PROVIDER, sym, _bars(close, 1e6, index), now=stamp)
        day = index[DAYS - 26 - 4 * k if k < PAST - 3 else -10]  # the last three are still open
        jump = 0.14 if k % 5 == 0 else 0.01
        store.idea_note(sym, day.date().isoformat(), PROVIDER, BENCH, 3 + k % 4, jump)
