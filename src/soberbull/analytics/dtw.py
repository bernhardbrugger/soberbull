from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import numpy as np
import pandas as pd


def dtw_distance(a: np.ndarray, b: np.ndarray, window: int | None = None) -> float:
    """Dynamic time warping distance with an optional Sakoe-Chiba band."""
    n, m = len(a), len(b)
    w = max(window if window is not None else max(n, m), abs(n - m))
    d = np.full((n + 1, m + 1), np.inf)
    d[0, 0] = 0.0
    for i in range(1, n + 1):
        for j in range(max(1, i - w), min(m, i + w) + 1):
            cost = (a[i - 1] - b[j - 1]) ** 2
            d[i, j] = cost + min(d[i - 1, j], d[i, j - 1], d[i - 1, j - 1])
    return float(np.sqrt(d[n, m]))


def _znorm(x: np.ndarray) -> np.ndarray:
    sd = x.std()
    return (x - x.mean()) / sd if sd > 0 else x - x.mean()


@dataclass(frozen=True)
class Analog:
    end: pd.Timestamp
    distance: float
    forward_return: float


def find_analogs(
    close: pd.Series,
    day: pd.Timestamp,
    length: int = 20,
    k: int = 5,
    horizon: int = 5,
    band: int = 3,
) -> list[Analog]:
    """Past windows whose shape resembles the `length` days ending at `day`.

    Only windows whose forward `horizon` days were already known before `day` and that do not
    overlap the target are considered, so nothing from the future leaks in.
    """
    if day not in close.index:
        raise ValueError(f"no bar for {day.date()}")
    pos = int(cast(int, close.index.get_loc(day)))
    logp = np.log(close.to_numpy(dtype=float))
    if pos + 1 < length:
        raise ValueError("not enough history for the target window")
    target = _znorm(logp[pos - length + 1 : pos + 1])
    last_end = pos - max(length, horizon + 1)
    found: list[Analog] = []
    for e in range(length - 1, last_end + 1):
        cand = _znorm(logp[e - length + 1 : e + 1])
        found.append(
            Analog(
                end=close.index[e],
                distance=dtw_distance(target, cand, band),
                forward_return=float(close.iloc[e + horizon] / close.iloc[e] - 1.0),
            )
        )
    found.sort(key=lambda a: a.distance)
    picked: list[Analog] = []
    for a in found:
        if all(abs((a.end - p.end).days) >= max(3, length // 2) for p in picked):
            picked.append(a)
        if len(picked) == k:
            break
    return picked
