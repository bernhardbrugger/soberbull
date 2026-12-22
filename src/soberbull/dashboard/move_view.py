"""The move report as a page: bullets first, then three pictures (when, how much of it the market,
who else), then what is missing. Pictures are inline SVG or plain HTML bars, no script."""

from __future__ import annotations

import pandas as pd

from ..move_report import UNUSUAL_Z, Mover, Report
from ..readable import signed
from .widgets import esc

PEERS_NAME = "peers (median)"


def _chart(rep: Report, w: int, h: int, left: int, right: int, font: int, css: str) -> str:
    """Price against benchmark and peers, all rebased to 100 at the left edge, with the day
    marked, and the volume underneath. Text sizes are canvas units (a phone gets its own canvas)."""
    close = rep.close
    base = close / float(close.iloc[0]) * 100
    lines: list[tuple[str, pd.Series, str]] = [(rep.symbol, base, "")]
    if rep.bench is not None:
        lines.append((rep.bench_name, rep.bench, 'stroke-dasharray="5 3"'))
    if rep.peers is not None:
        lines.append((PEERS_NAME, rep.peers, 'stroke-dasharray="1.5 3.5"'))
    values = pd.concat([s for _, s, _ in lines])
    lo, hi = float(values.min()), float(values.max())
    pad = ((hi - lo) or 1.0) * 0.06
    lo, hi = lo - pad, hi + pad
    top, gap, axis = 12, 10, 22
    volume = rep.volume
    vol_h = 54 if volume is not None else 0
    price_bottom = h - axis - vol_h - (gap if vol_h else 0)
    n = len(close)
    step = (w - left - right) / max(n - 1, 1)

    def x(i: float) -> float:
        return left + step * i

    def y(v: float) -> float:
        return top + (price_bottom - top) * (1 - (v - lo) / (hi - lo))

    pos = int(close.index.searchsorted(rep.day))
    where = {d: i for i, d in enumerate(close.index)}
    out = [
        f'<rect x="{x(pos) - step / 2:.1f}" y="{top}" width="{max(step, 3):.1f}" '
        f'height="{h - axis - top}" style="fill:var(--accent)" fill-opacity=".13"/>'
    ]
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        out.append(
            f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
            'style="stroke:var(--line)"/>'
            f'<text x="{w - right + 6}" y="{y(v) + 4:.1f}" style="fill:var(--muted)" '
            f'font-size="{font}">{signed(v - 100, 0)}%</text>'
        )
    colours = {rep.symbol: "var(--text)", rep.bench_name: "var(--info)", PEERS_NAME: "var(--warn)"}
    for name, series, dash in reversed(lines):
        pts = " ".join(
            f"{x(where[d]):.1f},{y(float(v)):.1f}" for d, v in series.items() if d in close.index
        )
        width = 2.2 if name == rep.symbol else 1.5
        out.append(
            f'<polyline points="{pts}" fill="none" style="stroke:{colours[name]}" '
            f'stroke-width="{width}" stroke-linejoin="round" {dash}/>'
        )
    if volume is not None:
        vmax = float(volume.max()) or 1.0
        vtop = h - axis - vol_h
        for i, v in enumerate(volume.fillna(0)):
            bar = (vol_h) * float(v) / vmax
            fill = "var(--accent)" if i == pos else "var(--muted)"
            out.append(
                f'<rect x="{x(i) - step * 0.35:.1f}" y="{vtop + vol_h - bar:.1f}" '
                f'width="{step * 0.7:.1f}" height="{bar:.1f}" style="fill:{fill}" '
                f'fill-opacity="{0.9 if i == pos else 0.35}"/>'
            )
        out.append(
            f'<text x="{left}" y="{vtop - 2}" style="fill:var(--muted)" '
            f'font-size="{font}">volume</text>'
        )
    first, last = close.index[0], close.index[-1]
    out.append(
        f'<text x="{left}" y="{h - 6}" style="fill:var(--muted)" font-size="{font}">'
        f"{first:%Y-%m-%d}</text>"
        f'<text x="{w - right}" y="{h - 6}" text-anchor="end" style="fill:var(--muted)" '
        f'font-size="{font}">{last:%Y-%m-%d}</text>'
    )
    label = (
        f"{rep.symbol} against {rep.bench_name or 'no benchmark'}, rebased to 100, "
        f"{first:%Y-%m-%d} to {last:%Y-%m-%d}; the day {rep.day:%Y-%m-%d} is shaded"
    )
    return f'<svg class="{css}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">{"".join(out)}</svg>'


def chart_html(rep: Report) -> str:
    if len(rep.close) < 5:
        return ""
    key = [f'<span><i style="background:var(--text)"></i>{esc(rep.symbol)}</span>']
    if rep.bench is not None:
        key.append(f'<span><i style="background:var(--info)"></i>{esc(rep.bench_name)}</span>')
    if rep.peers is not None:
        key.append(f'<span><i style="background:var(--warn)"></i>{PEERS_NAME}</span>')
    key.append('<span><i class="band"></i>the day</span>')
    return (
        "<h2>When it happened</h2>"
        '<p class="sub">Every line starts at 100 on the left, so you see who moved more, and '
        "when. The shaded day is the one asked about.</p>"
        f'<div class="chartbox mv-chart">{_chart(rep, 820, 340, 12, 52, 11, "chart")}'
        f"{_chart(rep, 400, 300, 8, 46, 11, 'chart sm')}</div>"
        f'<p class="mv-key">{"".join(key)}</p>'
    )


def split_html(rep: Report) -> str:
    """One bar: the part of the move the benchmark accounts for, and what is left over."""
    if rep.expected is None or not rep.bench_name or not rep.ret:
        return ""
    same_way = rep.expected * rep.ret > 0
    market = min(rep.expected, rep.ret, key=abs) if same_way else 0.0
    rest = rep.ret - market
    total = abs(market) + abs(rest)
    if not total:
        return ""
    parts = [
        (f"{rep.bench_name}-implied", market, "mv-mkt"),
        ("left over, specific to it", rest, "mv-own"),
    ]
    cells = "".join(
        f'<div class="{css}" style="width:{abs(v) / total * 100:.1f}%" '
        f'title="{esc(name)}: {signed(v * 100, 1)} points"></div>'
        for name, v, css in parts
        if abs(v) > 0
    )
    legend = "".join(
        f'<span><i class="{css}"></i>{esc(name)} <b>{signed(v * 100, 1)} pts</b></span>'
        for name, v, css in parts
    )
    return (
        "<h2>How much was the market?</h2>"
        f'<p class="sub">The move of {signed(rep.ret * 100, 1)}% split in two: what '
        f"{esc(rep.bench_name)}'s own move would explain for a stock with this beta, and the "
        "rest. A model of the past, not a cause.</p>"
        f'<div class="mv-split" role="img" aria-label="Split of the move">{cells}</div>'
        f'<p class="mv-key">{legend}</p>'
    )


def _row(m: Mover, scale: float) -> str:
    width = abs(m.ret) / scale * 50
    side = f"right:50%;width:{width:.1f}%" if m.ret < 0 else f"left:50%;width:{width:.1f}%"
    big = m.z is not None and abs(m.z) >= UNUSUAL_Z
    tone = "neg" if m.ret < 0 else "pos"
    z = f" <em>z {signed(m.z, 1)}</em>" if m.z is not None else ""
    name = f"<b>{esc(m.symbol)}</b>" if m.subject else esc(m.symbol)
    return (
        f'<li class="{"me" if m.subject else ""}"><span class="nm">{name}</span>'
        f'<span class="bar"><i class="{tone}{" big" if big else ""}" style="{side}"></i></span>'
        f'<span class="val">{signed(m.ret * 100, 1)}%{z}</span></li>'
    )


def movers_html(rep: Report) -> str:
    if len(rep.movers) < 4:
        return ""
    ordered = sorted(rep.movers, key=lambda m: m.ret)
    scale = max(abs(m.ret) for m in ordered) or 1.0
    return (
        "<h2>Who else moved that day</h2>"
        '<p class="sub">Everything you follow with prices for that day. Strong bars: unusual for '
        "that name (beyond 2 typical daily moves). If most bars point the same way, the move was "
        "broad; if only this one does, it was specific.</p>"
        f'<ul class="mv-movers">{"".join(_row(m, scale) for m in ordered)}</ul>'
    )


def short_html(rep: Report) -> str:
    items = "".join(f"<li>{esc(b)}</li>" for b in rep.bullets)
    return f'<div class="lead-card"><h2>In short</h2><ul class="mv-short">{items}</ul></div>'


def gaps_html(rep: Report) -> str:
    if not rep.gaps:
        return ""
    items = "".join(f"<li>{esc(g)}</li>" for g in rep.gaps)
    return f'<div class="note"><b>What is missing</b><ul class="mv-gaps">{items}</ul></div>'


def report_html(rep: Report) -> str:
    return f"{short_html(rep)}{chart_html(rep)}{split_html(rep)}{movers_html(rep)}{gaps_html(rep)}"
