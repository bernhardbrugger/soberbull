"""A few descriptive numbers about where a price stands: momentum, trend, and its year range.

Nothing here predicts. RSI says how one-sided the last two weeks were; the gap to a moving
average says how far the price is from its recent average; the range position says where it sits
between its year low and high. People call an RSI above 70 "overbought" and below 30 "oversold":
the words are only names for the zones, not a promise that the price turns.
"""

from __future__ import annotations

import pandas as pd

RSI_DAYS = 14
OVERBOUGHT, OVERSOLD = 70.0, 30.0


def rsi(close: pd.Series, days: int = RSI_DAYS) -> float | None:
    """Wilder's relative strength index, 0 to 100, of the last close; None without enough bars."""
    s = close.dropna().astype(float)
    if len(s) < days + 1:
        return None
    change = s.diff().dropna()
    gain = change.clip(lower=0.0)
    loss = -change.clip(upper=0.0)
    avg_gain = float(gain.iloc[:days].mean())
    avg_loss = float(loss.iloc[:days].mean())
    for up, down in zip(gain.iloc[days:], loss.iloc[days:], strict=True):
        avg_gain = (avg_gain * (days - 1) + float(up)) / days
        avg_loss = (avg_loss * (days - 1) + float(down)) / days
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def rsi_series(close: pd.Series, days: int = RSI_DAYS) -> pd.Series:
    """Wilder's RSI at every close that has `days` changes before it (the others are NaN). The
    last value is the one `rsi` gives."""
    s = close.dropna().astype(float)
    out = pd.Series(float("nan"), index=s.index)
    if len(s) < days + 1:
        return out
    change = s.diff().dropna()
    gain, loss = change.clip(lower=0.0), -change.clip(upper=0.0)
    avg_gain, avg_loss = float(gain.iloc[:days].mean()), float(loss.iloc[:days].mean())
    for i in range(days - 1, len(change)):
        if i >= days:
            avg_gain = (avg_gain * (days - 1) + float(gain.iloc[i])) / days
            avg_loss = (avg_loss * (days - 1) + float(loss.iloc[i])) / days
        if avg_loss == 0:
            out.iloc[i + 1] = 100.0 if avg_gain > 0 else 50.0
        else:
            out.iloc[i + 1] = 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return out


def average(close: pd.Series, days: int) -> pd.Series:
    """The simple moving average of `days` closes (NaN until there are that many)."""
    return close.dropna().astype(float).rolling(days).mean()


def bands(close: pd.Series, days: int = 20, width: float = 2.0) -> tuple[pd.Series, pd.Series]:
    """Bollinger's band: the `days` average plus and minus `width` standard deviations of the
    same closes. A description of how far the price has strayed from its average lately."""
    s = close.dropna().astype(float).rolling(days)
    mid, spread = s.mean(), s.std(ddof=0)
    return mid - width * spread, mid + width * spread


def rsi_words(value: float | None) -> str:
    """The zone of an RSI value, as a plain description."""
    if value is None:
        return "not enough history"
    if value >= OVERBOUGHT:
        return "in the zone people call overbought (a one-sided run up)"
    if value <= OVERSOLD:
        return "in the zone people call oversold (a one-sided run down)"
    return "in the middle zone, neither stretched up nor down"


def sma_gap(close: pd.Series, days: int) -> float | None:
    """The last close against its simple average of `days` closes (0.05 = 5% above it)."""
    s = close.dropna().astype(float)
    if len(s) < days:
        return None
    average = float(s.tail(days).mean())
    return float(s.iloc[-1]) / average - 1.0 if average else None


def range_position(close: pd.Series, days: int = 252) -> tuple[float, float, float] | None:
    """(low, high, position) over the last `days` closes; position is 0 at the low and 1 at the
    high. None with fewer than 20 closes or a flat range."""
    s = close.dropna().astype(float).tail(days)
    if len(s) < 20:
        return None
    low, high = float(s.min()), float(s.max())
    if high <= low:
        return None
    return low, high, (float(s.iloc[-1]) - low) / (high - low)


def change_over(close: pd.Series, days: int) -> float | None:
    """The move over the last `days` closes as a fraction, None without that much history."""
    s = close.dropna().astype(float)
    if len(s) <= days or float(s.iloc[-1 - days]) == 0:
        return None
    return float(s.iloc[-1]) / float(s.iloc[-1 - days]) - 1.0
