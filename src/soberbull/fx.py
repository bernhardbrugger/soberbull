"""Currencies: what a symbol is quoted in and how to turn its price into the currency your
portfolio is shown in.

The rates are the ECB's euro reference rates (one euro buys so many units of a currency, fixed
once a day, free). A rate between two other currencies goes through the euro, so any pair of the
ECB's currencies works. Nothing is guessed about the future: a price is converted at the rate of
the same day (the last known one on days the ECB does not publish).

A symbol's quote currency is read from the profile (`currency` on the position); without one it
is guessed from the symbol (a German listing `SAP.DEX` is euro, a London one `.LON` is pence, a
crypto pair `BTCEUR` is euro) and otherwise taken as US dollars, which is what the price sources
quote US stocks in. The guess is shown and can always be set by hand."""

from __future__ import annotations

import pandas as pd

from .profile import Profile
from .store import Store

PROVIDER = "ecb"
# the ECB's daily reference currencies besides the euro itself
ECB_CURRENCIES = (
    "AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "GBP", "HKD", "HUF", "IDR", "ILS", "INR",
    "ISK", "JPY", "KRW", "MXN", "MYR", "NOK", "NZD", "PHP", "PLN", "RON", "SEK", "SGD", "THB",
    "TRY", "USD", "ZAR",
)  # fmt: skip
UNITS = {"GBX": ("GBP", 0.01)}  # London quotes in pence: a hundredth of a pound
CHOICES = ("EUR", *ECB_CURRENCIES, "GBX")
SUFFIXES = {
    ".DEX": "EUR", ".DE": "EUR", ".FRK": "EUR", ".PAR": "EUR", ".AMS": "EUR", ".MIL": "EUR",
    ".BRU": "EUR", ".LIS": "EUR", ".MAD": "EUR", ".HEL": "EUR", ".VIE": "EUR",
    ".LON": "GBX", ".SWX": "CHF", ".ZRH": "CHF", ".TRT": "CAD", ".TRV": "CAD",
}  # fmt: skip


def guess(symbol: str) -> str:
    """The currency a symbol is most likely quoted in (shown, never hidden): by its exchange
    suffix, otherwise US dollars."""
    sym = symbol.upper()
    for suffix, cur in SUFFIXES.items():
        if sym.endswith(suffix):
            return cur
    return "USD"  # includes the USDT/USDC crypto pairs, which are dollar-priced


def quote_currency(profile: Profile, symbol: str) -> str:
    pos = profile.portfolio.positions.get(symbol.upper())
    return (pos.currency if pos and pos.currency else guess(symbol)).upper()


def unit(cur: str) -> tuple[str, float]:
    """The currency a quote is really in and how much of it one quoted unit is: pence are a
    hundredth of a pound (GBX -> GBP, 0.01)."""
    return UNITS.get(cur.upper(), (cur.upper(), 1.0))


def series_id(cur: str) -> str:
    """The ECB series of euro reference rates for a currency: units of `cur` per euro."""
    return f"EXR/D.{cur.upper()}.EUR.SP00.A"


def quotes_of(profile: Profile) -> dict[str, str]:
    """The quote currency of every held symbol."""
    return {sym: quote_currency(profile, sym) for sym in profile.portfolio.positions}


def needed(profile: Profile) -> list[str]:
    """The ECB currencies whose rates must be collected: only when something held is quoted in a
    currency other than the one the portfolio is shown in; the euro itself needs no series."""
    base = unit(profile.portfolio.currency)[0]
    quoted = {unit(c)[0] for c in quotes_of(profile).values()}
    if not quoted - {base}:
        return []
    return sorted(c for c in quoted | {base} if c != "EUR")


def _per_euro(store: Store, cur: str) -> pd.Series | None:
    if cur == "EUR":
        return None
    series = store.macro_series(PROVIDER, series_id(cur)).dropna()
    return series if len(series) else pd.Series(dtype=float)


def rate(store: Store, quote: str, base: str) -> pd.Series | None:
    """How much of `base` one unit of `quote` is worth, by day; None for the same currency (no
    conversion) and for a pair without stored ECB rates."""
    q_cur, q_mult = unit(quote)
    b_cur, _ = unit(base)
    if q_cur == b_cur:  # pence in pounds: a fixed factor; the same currency needs nothing
        return None if q_mult == 1.0 else pd.Series([q_mult], index=[pd.Timestamp("1970-01-01")])
    per_q, per_b = _per_euro(store, q_cur), _per_euro(store, b_cur)
    if (per_q is not None and per_q.empty) or (per_b is not None and per_b.empty):
        return None
    if per_q is None:  # quote is the euro: base units per euro
        out = per_b
    elif per_b is None:  # base is the euro: euros per quote unit
        out = 1 / per_q
    else:
        both = pd.concat([per_b, per_q], axis=1, keys=["b", "q"]).ffill().dropna()
        out = both["b"] / both["q"]
    return None if out is None or out.empty else out * q_mult


def rates_for(store: Store, profile: Profile) -> dict[str, pd.Series]:
    """For each held symbol quoted in another currency than the portfolio's: its rate series.
    A symbol without stored rates is simply absent (the portfolio names it as unconverted)."""
    base = profile.portfolio.currency
    out: dict[str, pd.Series] = {}
    for sym, quote in quotes_of(profile).items():
        series = rate(store, quote, base)
        if series is not None:
            out[sym] = series
    return out
