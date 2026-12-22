"""Several price histories put side by side: every line starts at 100 on the same day.

The start is the first day all of them have a stored price, within the last `days` bars of the
first one. It decides the picture (a different start tells a different story), so the answer
carries the day, and a history too short to compare is left out and named, not guessed."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

DAYS = 250
MIN_DAYS = 20


@dataclass
class Compared:
    start: pd.Timestamp
    end: pd.Timestamp
    lines: dict[str, pd.Series] = field(default_factory=dict)  # name -> value, 100 at the start
    left_out: list[tuple[str, str]] = field(default_factory=list)  # (name, why)

    def change(self, name: str) -> float:
        """The move since the start as a fraction (0.12 = 12% up)."""
        return float(self.lines[name].iloc[-1]) / 100 - 1.0


def rebase(
    main: str, series: dict[str, pd.Series], days: int = DAYS, min_days: int = MIN_DAYS
) -> Compared | None:
    """`series[main]` and the others rebased to 100 on their common start; None when even the
    first one has fewer than `min_days` days after it. An other with too few days in the window
    is left out (the shortest first) and named in `left_out`."""
    clean = {k: v.dropna() for k, v in series.items() if len(v.dropna())}
    if main not in clean:
        return None
    first = clean[main].tail(days).index[0]
    window = {k: v[v.index >= first] for k, v in clean.items()}
    left_out: list[tuple[str, str]] = []
    while True:
        others = [k for k in window if k != main]
        short = [k for k in others if len(window[k]) < min_days]
        if not short:
            break
        worst = min(short, key=lambda k: len(window[k]))
        left_out.append((worst, f"only {len(window[worst])} stored days in this window"))
        del window[worst]
    start = max(v.index[0] for v in window.values())
    lines: dict[str, pd.Series] = {}
    for name, v in window.items():
        before = clean[name][clean[name].index <= start]
        base = float(before.iloc[-1]) if len(before) else float(v.iloc[0])
        part = v[v.index >= start]
        if base > 0 and len(part) >= 1:
            lines[name] = part / base * 100
    if main not in lines or len(lines[main]) < min_days:
        return None
    return Compared(start, max(v.index[-1] for v in lines.values()), lines, left_out)
