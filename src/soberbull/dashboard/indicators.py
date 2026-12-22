"""Lines for the price chart that you switch on yourself: two moving averages, Bollinger's band
and an RSI strip. They describe the past; the toggles are plain checkboxes and the style sheet
shows or hides the drawings (no script)."""

from __future__ import annotations

import pandas as pd

from ..analytics import technicals as tech
from .widgets import esc

DAYS = 250  # the bars the price chart draws unless told otherwise
WIDE, NARROW = (820, 12, 62), (400, 8, 62)  # canvas width, left and right margin as in the chart

# key, label, colour, what the line is
TOGGLES = (
    ("sma50", "50-day average", "var(--warn)", "the average of the last 50 closes"),
    ("sma200", "200-day average", "var(--accent)", "the average of the last 200 closes"),
    ("band", "Bollinger band", "var(--muted)", "the 20-day average plus and minus two spreads"),
    ("rsi", "RSI", "var(--text)", "how one-sided the last 14 days were, in its own strip"),
)


def overlays(close: pd.Series, days: int = DAYS) -> tuple[dict, tuple, dict[str, bool]]:
    """(lines, band, available): what `price_chart` draws, computed on the whole history so the
    200-day average is complete from the first drawn day, and whether each one has data."""
    window = close.dropna().tail(days).index
    lines = {
        "sma50": (tech.average(close, 50), "var(--warn)"),
        "sma200": (tech.average(close, 200), "var(--accent)"),
    }
    band = tech.bands(close)
    available = {k: int(v[0].reindex(window).notna().sum()) >= 2 for k, v in lines.items()}
    available["band"] = int(band[0].reindex(window).notna().sum()) >= 2
    available["rsi"] = int(tech.rsi_series(close).reindex(window).notna().sum()) >= 2
    return lines, band, available


def _strip(close: pd.Series, canvas: tuple[int, int, int], h: int, css: str, days: int) -> str:
    w, left, right = canvas
    s = tech.rsi_series(close).reindex(close.dropna().tail(days).index)
    top, bottom, font = 8, 6, 11

    def x(i: int) -> float:
        return left + (w - left - right) * i / max(len(s) - 1, 1)

    def y(v: float) -> float:
        return top + (h - top - bottom) * (1 - v / 100)

    guides = "".join(
        f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
        'style="stroke:var(--muted)" stroke-width="1" stroke-dasharray="4 3" stroke-opacity=".6"/>'
        f'<text x="{w - right + 6}" y="{y(v) + 4:.1f}" style="fill:var(--muted)" '
        f'font-size="{font}">{v}</text>'
        for v in (30, 70)
    )
    pts = " ".join(f"{x(i):.1f},{y(float(v)):.1f}" for i, v in enumerate(s) if pd.notna(v))
    last = s.dropna()
    now = f"now {float(last.iloc[-1]):.0f}" if len(last) else ""  # not "RSI": the glossary would
    # wrap that word in markup, which an SVG text cannot hold
    return (
        f'<svg class="{css}" viewBox="0 0 {w} {h}" role="img" '
        f'aria-label="{esc(f"RSI of the last {len(s)} days, {now}")}">{guides}'
        f'<polyline points="{pts}" fill="none" style="stroke:var(--text)" stroke-width="1.6" '
        f'stroke-linejoin="round"/><text x="{left + 4}" y="{top + font}" '
        f'style="fill:var(--text)" font-size="{font}" font-weight="600">{esc(now)}</text></svg>'
    )


def rsi_strip(close: pd.Series, days: int = DAYS) -> str:
    """The RSI under the price chart: 0 to 100 with the 30 and 70 lines the zones are named by,
    on the same days as the price above it."""
    if int(tech.rsi_series(close).tail(days).notna().sum()) < 2:
        return ""
    return (
        '<div class="chartbox rsi-strip">'
        f"{_strip(close, WIDE, 110, 'chart', days)}{_strip(close, NARROW, 100, 'chart sm', days)}</div>"
    )


def toggles_html(available: dict[str, bool]) -> str:
    """One checkbox per line; one that has too little history is off and says so."""
    out = ""
    for key, label, colour, what in TOGGLES:
        ok = available.get(key, False)
        tip = what if ok else "Not enough stored days for this line yet."
        out += (
            f'<label class="indt{"" if ok else " off"}" title="{esc(tip)}">'
            f'<input type="checkbox" id="ind-{key}"{"" if ok else " disabled"}>'
            f'<span><i style="background:{colour}"></i>{esc(label)}</span></label>'
        )
    return (
        '<div class="indbar" role="group" aria-label="Lines on the price chart">'
        f'<b class="indlead">Add to the chart</b>{out}</div>'
    )


def wrap(chart: str, close: pd.Series, available: dict[str, bool], days: int = DAYS) -> str:
    """The chart with its toggles above and the RSI strip below, in one block the style sheet
    reads (`:has` on the checkboxes)."""
    note = (
        '<p class="meta indnote">Averages, the band and RSI describe the past. They are not '
        "signals; nothing here says what comes next.</p>"
    )
    strip = rsi_strip(close, days) if available.get("rsi") else ""
    return f'<div class="indwrap">{toggles_html(available)}{chart}{strip}{note}</div>'
