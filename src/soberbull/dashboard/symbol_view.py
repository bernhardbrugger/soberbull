"""Pieces of the symbol page: the price as one number and one sentence, the key figures, how the
last day compares with every day of the past year, your thesis and the company's own reports.

Each takes plain values and returns HTML; `desk/symbol.py` reads the store and places them."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import pandas as pd

from .. import journal, readable
from ..analytics.compare import rebase
from ..readable import signed
from .hero import tone
from .journal_view import since_sentence, thesis_body
from .parts import filing_items_html
from .widgets import esc, kpi

YEAR = 250  # trading days
FEW_DAYS = 60  # fewer returns than this make no picture worth looking at
STEPS = (0.0025, 0.005, 0.01, 0.02, 0.03, 0.05, 0.1)  # how wide one bar of the picture may be
MAX_SIDE = 12  # bars on each side of zero


def _kind(value: float) -> str:
    return {"ok": "pos", "bad": "neg"}.get(tone(value * 100), "")


def _day(text: str) -> str:
    return f"{date.fromisoformat(text):%a %d %b}"


def price_html(row: dict, bench_name: str, bench_day: float | None, currency: str) -> str:
    """The last close as one number, its move beside it and one sentence that weighs it."""
    kind = _kind(row["ret1"])
    arrow = {"pos": "▲", "neg": "▼"}.get(kind, "•")
    words, tip = readable.move_words(row["z"])
    size = {"pos": "rose", "neg": "fell"}.get(kind)
    move = f"{size} {abs(row['ret1']) * 100:.1f}%" if size else "hardly moved"
    line = (
        f'{esc(row["symbol"])} {move} on {_day(row["day"])}: <span title="{esc(tip)}">'
        f"{esc(words)}</span>."
    )
    if bench_day is not None:
        way = {"pos": "rose", "neg": "fell"}.get(_kind(bench_day))
        same = f"{way} {abs(bench_day) * 100:.1f}%" if way else "hardly moved"
        line += f" {esc(bench_name)} {same} the same day."
    return (
        f'<div class="symprice"><p class="tdnum">{row["close"]:,.2f} <small>{esc(currency)}</small>'
        f'</p><p class="delta {kind}"><i>{arrow}</i> {signed(row["ret1"] * 100, 1)}%</p></div>'
        f'<p class="tdline">{line}</p>'
    )


@dataclass(frozen=True)
class Held:
    """What you hold of the symbol, in the currency its price is quoted in."""

    shares: float
    cost: float | None
    currency: str


def _change(close: pd.Series, bars: int) -> float | None:
    s = close.dropna()
    return float(s.iloc[-1] / s.iloc[-1 - bars] - 1) if len(s) > bars else None


def bench_change(close: pd.Series, bench: pd.Series | None, bars: int) -> float | None:
    """The benchmark's move over the symbol's own last `bars` days; None when it has no close on
    the first or the last of them."""
    days = close.dropna().index
    if bench is None or len(days) <= bars:
        return None
    ends = bench.reindex([days[-1 - bars], days[-1]])
    return None if ends.isna().any() else float(ends.iloc[1] / ends.iloc[0] - 1)


def _against(name: str, value: float | None) -> str:
    return f"{name} {signed(value * 100, 1)}%" if value is not None else "no benchmark to compare"


def figures_html(
    close: pd.Series,
    bench: pd.Series | None,
    bench_name: str,
    swing: float | None,
    held: Held | None = None,
) -> str:
    """The key figures as tiles: five days and a year beside the benchmark, where the price is in
    its year's range, the usual swing (percent a year) and what you hold."""
    tiles = ""
    five = _change(close, 5)
    if five is not None:
        tiles += kpi(
            "5 days",
            signed(five * 100, 1),
            "%",
            _against(bench_name, bench_change(close, bench, 5)),
            tone(five * 100),
        )
    lines = {"own": close} | ({"bench": bench} if bench is not None else {})
    year = rebase("own", lines)
    if year is not None:
        change = year.change("own")
        full = (year.end - year.start).days >= 340
        tiles += kpi(
            "1 year" if full else f"Since {year.start:%d %b %Y}",
            signed(change * 100, 1),
            "%",
            _against(bench_name, year.change("bench") if "bench" in year.lines else None),
            tone(change * 100),
        )
    last = close.dropna().tail(YEAR)
    low, high = float(last.min()), float(last.max())
    if len(last) >= FEW_DAYS and high > low:
        place = (float(last.iloc[-1]) - low) / (high - low) * 100
        tiles += (
            '<div class="kpi"><h3>In its year\'s range</h3>'
            f'<div class="num">{place:.0f}<span class="unit">% of the way up</span></div>'
            f'<span class="yrange" aria-hidden="true"><i style="left:{place:.1f}%"></i></span>'
            f"<p>closes from {low:,.2f} to {high:,.2f}</p></div>"
        )
    if swing is not None:
        daily = swing / math.sqrt(252)
        tiles += kpi("Typical swing", f"{swing:.0f}", "% a year", f"about {daily:.1f}% a day")
    if held is not None:
        value = held.shares * float(last.iloc[-1])
        gain = float(last.iloc[-1]) / held.cost - 1 if held.cost else None
        shares = f"{held.shares:,.10g} share{'' if held.shares == 1 else 's'}"
        paid = f", {signed(gain * 100, 1)}% on what you paid" if gain is not None else ""
        tiles += kpi("You hold", f"{value:,.0f}", held.currency, shares + paid)
    return f'<div class="kpis">{tiles}</div>' if tiles else ""


def days_html(close: pd.Series) -> str:
    """Every day of the past year by the size of its move, with the last one marked: a picture of
    how ordinary it was. Zero is always in the middle, both sides have the same scale."""
    ret = close.dropna().pct_change().dropna().tail(YEAR)
    if len(ret) < FEW_DAYS:
        return ""
    top = float(ret.abs().max())
    if top <= 0:
        return ""
    step = next((s for s in STEPS if top / s <= MAX_SIDE), top / MAX_SIDE)
    side = max(1, math.ceil(round(top / step, 9)))
    # a move of exactly zero counts to the right of the middle; the largest one to the last bar
    place = [min(2 * side - 1, max(0, math.floor(r / step + 1e-9) + side)) for r in ret]
    counts = [place.count(k) for k in range(2 * side)]
    now, most = place[-1], max(counts)
    bars = ""
    for k, n in enumerate(counts):
        lo, hi = (k - side) * step * 100, (k - side + 1) * step * 100
        tip = f"{n} day{'' if n == 1 else 's'} between {signed(lo, 1)}% and {signed(hi, 1)}%"
        mark = ' class="now"' if k == now else ""
        bars += f'<i{mark} style="height:{n / most * 100:.1f}%" title="{tip}"></i>'
    last = float(ret.iloc[-1])
    as_large = int((ret.abs() >= abs(last) - 1e-12).sum())
    edge = side * step * 100
    share = "none of the others" if as_large == 1 else f"{as_large - 1} of the others"
    return (
        '<figure class="days">'
        f'<div class="dbars" role="img" aria-label="The last {len(ret)} daily moves by size, from '
        f'{signed(-edge, 1)}% to {signed(edge, 1)}%; the last one was {signed(last * 100, 1)}%">'
        f'{bars}</div><div class="daxis" aria-hidden="true"><span>{signed(-edge, 1)}%</span>'
        f"<span>0%</span><span>{signed(edge, 1)}%</span></div>"
        f"<figcaption>The last {len(ret)} trading days by the size of their move. The bar in "
        f"colour holds the last day ({signed(last * 100, 1)}%): {share} moved as much or more, "
        "up or down.</figcaption></figure>"
    )


def thesis_html(views: list[journal.ThesisView]) -> str:
    """Your open theses in full, the closed ones folded."""
    if not views:
        return ""
    open_v = [v for v in views if v.status == "open"]
    closed = [v for v in views if v.status != "open"]
    out = "".join(f'<div class="thesis">{thesis_body(v)}</div>' for v in open_v)
    if closed:
        rows = "".join(
            f'<li>{esc(v.text)}<div class="meta">{esc(since_sentence(v))}'
            + (f" You wrote: {esc(v.outcome)}" if v.outcome else "")
            + "</div></li>"
            for v in closed
        )
        out += (
            f'<details class="src"><summary>Closed ({len(closed)})</summary>'
            f'<ul class="list">{rows}</ul></details>'
        )
    return f'{out}<p class="meta"><a href="/journal">Open the journal</a></p>'


def filings_html(filings: list[dict], shown: int = 5) -> str:
    """The company's own reports first; insider reports (they have their own card) and older ones
    are folded, so four of them on one day do not push a quarterly report out of sight."""
    if not filings:
        return ""
    own = [f for f in filings if readable.classify_filing(f["title"]).form != "Form 4"]
    first = (own or filings)[:shown]
    rest = [f for f in filings if f not in first]
    out = f'<ul class="news">{filing_items_html(first)}</ul>'
    if rest:
        out += (
            f'<details class="src"><summary>Insider reports and earlier filings ({len(rest)})'
            f'</summary><ul class="news">{filing_items_html(rest, len(rest))}</ul></details>'
        )
    return out
