"""The time words of a question ("since Monday", "last 2 weeks", "this month") and the move of a
closing-price series over such a window. Pure functions: nothing here reads the store."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

MAX_DAYS = 365
DAYNAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
UNIT_DAYS = {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30}
LAST_UNIT = re.compile(r"\b(?:last|past|previous)\s+(\d{1,3})\s+(days?|weeks?|months?)\b")
SINCE_DAY = re.compile(r"\bsince\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
PLAIN_SPAN = (
    (re.compile(r"\b(?:this|last|past)\s+week\b"), 7),
    (re.compile(r"\b(?:this|last|past)\s+month\b"), 30),
)


@dataclass(frozen=True)
class Window:
    days: int
    label: str  # "the last 7 days"
    since: date


@dataclass(frozen=True)
class Move:
    base: float
    base_day: date
    last: float
    last_day: date

    @property
    def change(self) -> float:
        return self.last / self.base - 1


def _window(days: int, label: str, today: date, dated: bool = True) -> Window:
    if days > MAX_DAYS:  # say so instead of quietly answering a different question
        days, label, dated = MAX_DAYS, f"the last {MAX_DAYS} days (the most I look back)", False
    days = max(1, days)
    since = today - timedelta(days=days)
    return Window(days, f"{label} (since {since:%a %Y-%m-%d})" if dated else label, since)


def window_of(text: str, today: date) -> Window | None:
    """The time span a question asks about, or None. "Today" and "yesterday" are not a window:
    the stored data end with the last complete day. "This week" means the last seven days, not
    the calendar week, and "this month" the last 30: the answer says which dates it used."""
    low = text.lower()
    m = LAST_UNIT.search(low)
    if m:
        n = int(m.group(1)) * UNIT_DAYS[m.group(2)]
        return _window(n, f"the last {m.group(1)} {m.group(2)}", today)
    m = SINCE_DAY.search(low)
    if m:
        back = (today.weekday() - DAYNAMES.index(m.group(1))) % 7 or 7
        since = today - timedelta(days=back)
        return _window(back, f"since {m.group(1).capitalize()} {since:%Y-%m-%d}", today, False)
    for pattern, days in PLAIN_SPAN:
        if pattern.search(low):
            return _window(days, f"the last {days} days", today)
    return None


def move_over(close: pd.Series, since: date) -> Move | None:
    """From the last close on or before `since` to the last close; None when the stored history
    does not reach back that far (or has only one day)."""
    if len(close) < 2:
        return None
    days = pd.DatetimeIndex(close.index).date
    before = [i for i, d in enumerate(days) if d <= since]
    if not before:
        return None
    base = before[-1]
    if base >= len(close) - 1:
        return None
    return Move(float(close.iloc[base]), days[base], float(close.iloc[-1]), days[-1])
