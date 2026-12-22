from __future__ import annotations

import re
from datetime import UTC, datetime

import pandas as pd

SYMBOL = re.compile(r"^[A-Za-z0-9.\-^=]{1,20}$")


def check_symbol(value: str) -> str:
    if not SYMBOL.match(value or ""):
        raise ValueError(f"not a ticker symbol: {value!r} (letters, digits, . - ^ =; max 20)")
    return value.upper()


def check_date(value: str | None) -> pd.Timestamp:
    if value is None:
        return pd.Timestamp(datetime.now(UTC).date())
    try:
        return pd.Timestamp(datetime.strptime(value, "%Y-%m-%d").date())
    except ValueError as exc:
        raise ValueError(f"date must look like 2026-10-30, got {value!r}") from exc
