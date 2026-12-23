"""Small pure pieces of HTML: escaping, chips, KPI cards, charts, tiles. No request, no state."""

from __future__ import annotations

import html
import math
import zlib
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pandas as pd

from .. import (
    morning,
    readable,
)


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def chip(text: str, kind: str = "") -> str:
    return f'<span class="chip {kind}">{esc(text)}</span>'


def treemap(items: list[tuple[str, float]], width: float = 160.0, height: float = 90.0) -> dict:
    """Squarified treemap: every item gets a rectangle (x, y, w, h) whose area is proportional to
    its weight, laid out inside width x height with tiles as close to square as possible."""
    weights = sorted(((k, max(float(v), 1e-9)) for k, v in items), key=lambda t: -t[1])
    if not weights:
        return {}
    scale = width * height / sum(v for _, v in weights)
    todo = [(k, v * scale) for k, v in weights]
    rects: dict = {}
    x, y, w, h = 0.0, 0.0, width, height

    def worst(row: list[tuple[str, float]], side: float) -> float:
        total = sum(a for _, a in row)
        return max(
            max(side * side * a / (total * total), total * total / (side * side * a))
            for _, a in row
        )

    while todo:
        side = min(w, h)
        row = [todo[0]]
        used = 1
        while used < len(todo) and worst([*row, todo[used]], side) <= worst(row, side):
            row.append(todo[used])
            used += 1
        total = sum(a for _, a in row)
        if w >= h:  # a column on the left
            col = total / h
            top = y
            for k, a in row:
                rects[k] = (x, top, col, a / col)
                top += a / col
            x, w = x + col, w - col
        else:  # a row on top
            band = total / w
            left = x
            for k, a in row:
                rects[k] = (left, y, a / band, band)
                left += a / band
            y, h = y + band, h - band
        todo = todo[used:]
    return rects


def heat_tiles(rows: list[dict]) -> str:
    """The watchlist as a heatmap. Size: traded value of the last complete day (square root, so
    one giant does not flatten the rest). Colour: the move against the symbol's own volatility."""
    if not rows:
        return ""
    values = [
        r["close"] * r["volume"] if r.get("volume") and r["volume"] > 0 else None for r in rows
    ]
    known = sorted(v for v in values if v)
    fallback = known[len(known) // 2] if known else 1.0
    sized = [(r["symbol"], math.sqrt(v or fallback)) for r, v in zip(rows, values, strict=True)]
    biggest = max(w for _, w in sized)
    rects = treemap([(k, max(w, biggest * 0.2)) for k, w in sized])
    out = []
    for i, r in enumerate(rows):
        x, y, w, h = rects[r["symbol"]]
        z = r["z"]
        strength = min(abs(z) / 3, 1) if z is not None else min(abs(r["ret1"]) / 0.05, 1)
        hue = "var(--ok)" if r["ret1"] > 0 else "var(--bad)" if r["ret1"] < 0 else "var(--muted)"
        fill = f"color-mix(in srgb,{hue} {10 + strength * 62:.0f}%,var(--panel))"
        arrow = "▲" if r["ret1"] >= 0 else "▼"
        zt = f"z {z:+.1f}" if z is not None else "z n/a"
        title = f"{r['symbol']} {r['close']:,.2f}, {zt}, last complete day {r['day']}"
        out.append(
            f'<a class="tile" href="/s/{esc(r["symbol"])}" title="{esc(title)}" '
            f'style="left:{x / 1.6:.3f}%;top:{y / 0.9:.3f}%;width:{w / 1.6:.3f}%;height:{h / 0.9:.3f}%;'
            f'background:{fill};animation-delay:{i * 70}ms">'
            f'<span class="sym">{esc(r["symbol"])}</span>'
            f'<span class="chg">{arrow} {abs(r["ret1"]) * 100:.1f}%</span>'
            f'<span class="meta">{r["close"]:,.2f} · {zt}</span>{spark(r["spark"])}</a>'
        )
    return f'<div class="heat">{"".join(out)}</div>'


def age_text(digest) -> str:
    if not (digest and digest.last_run):
        return "no data"
    hours = (datetime.now(UTC) - datetime.fromisoformat(digest.last_run)).total_seconds() / 3600
    return f"{hours * 60:.0f} min" if hours < 1 else f"{hours:.0f} h"


def open_link(url: str) -> str:
    """A link to a third-party page, only for http(s) addresses."""
    ok = urlsplit(url).scheme in ("http", "https")
    return f' <a href="{esc(url)}" rel="noopener noreferrer" target="_blank">open</a>' if ok else ""


MARK_STYLE = {
    "buy": ("var(--ok)", "insider purchase"),
    "sell": ("var(--bad)", "insider sale"),
    "filing": ("var(--info)", "filing"),
    "note": ("var(--text)", "your note"),
    "why": ("var(--muted)", "answer to why it moved"),
    "thesis": ("var(--warn)", "your thesis"),
    "analysis": ("var(--accent)", "AI analysis"),
    "guess-hit": ("var(--ok)", "your answer was right"),
    "guess-miss": ("var(--bad)", "your answer was wrong"),
    "guess-open": ("var(--muted)", "your answer, still waiting"),
}


CHART_KEY = (
    '<p class="meta ckey"><i class="ckhalo"></i>The shaded trail is the room of an ordinary day; '
    '<i class="ckhot"></i>the line lights up on days that left it.</p>'
)
ORDINARY = 2.0  # usual days: a move beyond this many left the ordinary
HOT_MIN = 0.015  # a smaller move is never lit, however calm the days before it were
LEVEL_ROOM = 0.25  # a level this share of the picture outside it is still brought in


def usual_day(close):
    """The spread of daily moves over the 60 days before each day (20 are enough to start)."""
    return close.pct_change().rolling(60, min_periods=20).std(ddof=1).shift(1)


def _linked(why: str, day, title: str, inner: str) -> str:
    """One chart mark with its hover text; a link to the report of `day` when `why` names a
    symbol (a link in an SVG needs its own label, so a keyboard and a reader can use it)."""
    tip = f"<title>{esc(title)}</title>"
    if not why:
        return f"<g>{tip}{inner}</g>"
    href = f"/explore?symbol={esc(why)}&amp;date={day:%Y-%m-%d}&amp;run=1#result"
    label = esc(f"{title}. Open why it moved")
    return f'<a class="mk" href="{href}" aria-label="{label}">{tip}{inner}</a>'


def price_chart(
    close,
    bench=None,
    bench_name: str = "",
    marks=(),
    days: int = 250,
    label: str = "closing prices",
    height: int = 280,
    moments=(),
    why: str = "",
    lines: dict | None = None,
    band: tuple | None = None,
    levels=(),
) -> str:
    """The closing prices of the last `days` bars as an inline SVG line chart (numbers only; no
    script). The benchmark is rebased to the first price, dashed. `marks` are (date, kind, text)
    events drawn as ticks on the time axis: insider purchases and sales, filings. `moments` are
    (date, change, z) days that moved unusually, drawn as dots on the line. With `why` (a symbol),
    every tick and dot links to the answer to "Why did it move?" for that day. `lines` maps a name
    to (series, colour) and `band` is (lower, upper): indicator drawings in groups `ind ind-<name>`,
    clipped to the plot and hidden until the page's style turns them on. The y range follows the
    price (and benchmark), never an indicator, so a toggle does not move the picture. The line is
    neutral: a trail shows the room of an ordinary day around the close before it, and only a move
    beyond it is lit, green or red. `levels` are (price, text) lines of your own, such as your cost."""
    series = close.dropna().tail(days)
    if len(series) < 2:
        return ""
    xs = list(series.index)
    at = {d: i for i, d in enumerate(xs)}
    lo, hi = float(series.min()), float(series.max())
    base = None
    if bench is not None and len(bench.dropna()):
        b = bench.reindex(series.index).ffill().dropna()
        if len(b) >= 2:
            base = b / float(b.iloc[0]) * float(series.iloc[0])
            lo, hi = min(lo, float(base.min())), max(hi, float(base.max()))
    span = (hi - lo) or 1.0
    room = span * LEVEL_ROOM
    levels = [(v, text) for v, text in levels if lo - room <= v <= hi + room]
    lo, hi = min([lo, *[v for v, _ in levels]]), max([hi, *[v for v, _ in levels]])
    span = (hi - lo) or 1.0
    lo, hi = lo - span * 0.04, hi + span * 0.04
    span = hi - lo
    whole = close.dropna()
    usual = usual_day(whole).reindex(series.index)
    before = whole.shift(1).reindex(series.index)
    halo = pd.DataFrame(
        {"low": before * (1 - ORDINARY * usual), "high": before * (1 + ORDINARY * usual)}
    ).dropna()
    moves = whole.pct_change().reindex(series.index)
    lit = (moves.abs() > ORDINARY * usual) & (moves.abs() >= HOT_MIN)
    hot = [(at[d], moves[d] > 0) for d in series.index[lit] if at[d] > 0]
    last = float(series.iloc[-1])
    description = f"{label}, last {len(series)} days"

    def draw(w: int, h: int, left: int, right: int, font: int, css: str) -> str:
        """The chart on a canvas of w x h. The text sizes are in canvas units, so a phone gets its
        own, smaller canvas (the same drawing would shrink its labels to a few pixels)."""
        top, bottom = 14, 26

        def x(i: int) -> float:
            return left + (w - left - right) * i / (len(xs) - 1)

        def y(v: float) -> float:
            return top + (h - top - bottom) * (1 - (v - lo) / span)

        pts = " ".join(f"{x(i):.1f},{y(float(v)):.1f}" for i, v in enumerate(series))
        grid = trail = lights = rules = ""
        clip = "pc-" + css.replace(" ", "-")
        if len(halo) >= 2:
            rim = [f"{x(at[d]):.1f},{y(float(v)):.1f}" for d, v in halo["high"].items()]
            rim += [f"{x(at[d]):.1f},{y(float(v)):.1f}" for d, v in halo["low"][::-1].items()]
            trail = f'<polygon class="halo" clip-path="url(#{clip})" points="{" ".join(rim)}"/>'
        for up in (True, False):
            steps = "".join(
                f"M{x(i - 1):.1f} {y(float(series.iloc[i - 1])):.1f}"
                f"L{x(i):.1f} {y(float(series.iloc[i])):.1f}"
                for i, rose in hot
                if rose == up
            )
            if steps:
                lights += f'<path class="lit {"up" if up else "down"}" d="{steps}"/>'
        for v, text in levels:
            rules += (
                f'<g class="level"><line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" '
                f'y2="{y(v):.1f}"/><text x="{left + 4}" y="{y(v) - 5:.1f}" '
                f'font-size="{font}">{esc(text)} {v:,.2f}</text></g>'
            )
        tag = (
            f'<g class="lasttag"><rect x="{w - right + 2}" y="{y(last) - 9:.1f}" '
            f'width="{right - 4}" height="18" rx="9"/><text x="{w - right / 2:.1f}" '
            f'y="{y(last) + 4:.1f}" text-anchor="middle" font-size="{font}">{last:,.2f}</text></g>'
        )
        for k in range(5):
            v = lo + span * k / 4
            grid += (
                f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
                'style="stroke:var(--line)" stroke-width="1"/>'
            )
            if abs(y(v) - y(last)) > 15:  # the last price has its own tag there
                grid += (
                    f'<text x="{w - right + 6}" y="{y(v) + 4:.1f}" style="fill:var(--muted)" '
                    f'font-size="{font}">{v:,.2f}</text>'
                )
        axis = (
            f'<text x="{left}" y="{h - 8}" style="fill:var(--muted)" font-size="{font}">'
            f"{xs[0]:%Y-%m-%d}</text>"
            f'<text x="{w - right}" y="{h - 8}" text-anchor="end" style="fill:var(--muted)" '
            f'font-size="{font}">{xs[-1]:%Y-%m-%d}</text>'
        )
        bench_line = ""
        if base is not None:
            bpts = " ".join(f"{x(at[d]):.1f},{y(float(v)):.1f}" for d, v in base.items() if d in at)
            bench_line = (
                f'<polyline points="{bpts}" fill="none" style="stroke:var(--muted)" '
                'stroke-width="1.4" stroke-dasharray="4 3"/>'
            )
        ticks = ""
        for when, mark_kind, text in marks:
            if mark_kind not in MARK_STYLE:
                continue
            day = when.normalize() if hasattr(when, "normalize") else when
            pos = series.index.searchsorted(day)
            if pos >= len(xs) or (day - xs[0]).days < 0:
                continue
            color, mark_label = MARK_STYLE[mark_kind]
            ticks += _linked(
                why,
                series.index[min(pos, len(xs) - 1)],
                f"{day:%Y-%m-%d} {mark_label}: {text}",
                f'<line class="stem" x1="{x(pos):.1f}" x2="{x(pos):.1f}" y1="{top}" '
                f'y2="{h - bottom}" style="stroke:{color}" stroke-width="1"/>'
                f'<polygon points="{x(pos) - 4:.1f},{h - bottom + 9} {x(pos) + 4:.1f},'
                f'{h - bottom + 9} {x(pos):.1f},{h - bottom + 1}" style="fill:{color}"/>'
                f'<rect x="{x(pos) - 7:.1f}" y="{h - bottom}" width="14" height="14" '
                'fill="transparent"/>',
            )
        named: list[tuple[float, float]] = []
        for when, change, _z in moments:
            if when not in at:
                continue
            i = at[when]
            dot_y = y(float(series.loc[when]))
            word_x = min(max(x(i), left + 22), w - right - 22)
            word_y = max(dot_y - 13, top + font) if change > 0 else min(dot_y + 22, h - bottom - 4)
            word = ""
            if all(abs(word_x - a) > 46 or abs(word_y - b) > font + 2 for a, b in named):
                named.append((word_x, word_y))
                word = (
                    f'<text class="mword" x="{word_x:.1f}" y="{word_y:.1f}" text-anchor="middle" '
                    f'font-size="{font + 1}">{readable.signed(change * 100, 1)}%</text>'
                )
            ticks += _linked(
                why,
                when,
                f"{when:%Y-%m-%d}, an unusually large move: {readable.signed(change * 100, 1)}%",
                f'<circle class="moment" cx="{x(i):.1f}" cy="{y(float(series.loc[when])):.1f}" '
                f'r="5.5" style="stroke:var(--text);fill:var(--panel)" stroke-width="2"/>'
                f'<circle cx="{x(i):.1f}" cy="{dot_y:.1f}" r="13" fill="transparent"/>{word}',
            )
        inds = ""
        if lines or band or trail:
            inds = (
                f'<clipPath id="{clip}"><rect x="{left}" y="{top}" width="{w - left - right}" '
                f'height="{h - top - bottom}"/></clipPath>'
            )

            def path(s, backwards: bool = False) -> str:
                s = s.reindex(series.index).dropna()
                pairs = [(x(at[d]), y(float(v))) for d, v in s.items()]
                return " ".join(
                    f"{a:.1f},{b:.1f}" for a, b in (pairs[::-1] if backwards else pairs)
                )

            if band is not None:
                low, up = band[0].reindex(series.index), band[1].reindex(series.index)
                ok = low.notna() & up.notna()
                if int(ok.sum()) >= 2:
                    edge, back = path(low[ok]), path(up[ok], True)
                    inds += (
                        f'<g class="ind ind-band" clip-path="url(#{clip})">'
                        f'<polygon points="{edge} {back}" style="fill:var(--muted)" '
                        'fill-opacity=".16"/>'
                        f'<polyline points="{edge}" fill="none" style="stroke:var(--muted)" '
                        'stroke-width="1" stroke-opacity=".7"/>'
                        f'<polyline points="{path(up[ok])}" fill="none" '
                        'style="stroke:var(--muted)" stroke-width="1" stroke-opacity=".7"/></g>'
                    )
            for name, (line, color) in (lines or {}).items():
                pts_i = path(line)
                if pts_i.count(",") >= 2:
                    inds += (
                        f'<g class="ind ind-{name}" clip-path="url(#{clip})"><polyline '
                        f'points="{pts_i}" fill="none" style="stroke:{color}" '
                        'stroke-width="1.6" stroke-linejoin="round"/></g>'
                    )
        return (
            f'<svg class="{css}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(description)}">'
            f'{grid}{axis}<polygon class="area" points="{left},{h - bottom} {pts} '
            f'{w - right},{h - bottom}" style="fill:var(--text)" fill-opacity=".04"/>'
            f"{trail}{bench_line}{rules}"
            f'<polyline class="draw" pathLength="1" points="{pts}" fill="none" '
            f'style="stroke:var(--text)" stroke-width="1.8" stroke-linejoin="round"/>'
            f"{lights}{inds}{ticks}{tag}</svg>"
        )

    # a wide canvas for a screen, a narrow one for a phone (the style sheet shows one of them)
    key = CHART_KEY if len(halo) >= 2 else ""
    return draw(820, height, 12, 62, 11, "chart") + draw(400, 250, 8, 62, 11, "chart sm") + key


def _both_canvases(draw) -> str:
    """The same drawing on a wide canvas for a screen and a narrow one for a phone."""
    wide, narrow = draw(820, 300, 12, 40, 11, "chart"), draw(400, 260, 8, 36, 11, "chart sm")
    return f'<div class="chartbox mv-chart">{wide}{narrow}</div>'


def sym_color(i: int) -> str:
    """A calm, distinct colour per holding (hue steps of the golden angle)."""
    return f"hsl({(i * 137 + 205) % 360} 52% 50%)"


def avatar(symbol: str) -> str:
    """A round monogram for a ticker: its first letters on a colour that depends only on the
    symbol. Nothing is fetched: a real logo would mean asking a third party's image host about
    what you hold."""
    hue = zlib.crc32(symbol.encode()) % 360
    return f'<span class="av" style="--h:{hue}" aria-hidden="true">{esc(symbol[:2].upper())}</span>'


def share_rows(rows: list[tuple[str, float, float | None]]) -> str:
    """One row per holding with its share of the value and, below it, its share of the risk
    ((name, value share, risk share or None)). Both bars use one scale (the largest share), so
    lengths compare across rows; the figures are written next to the bars. A risk bar that is
    clearly longer than its value bar is amber: the holding moves more than its size suggests."""
    top = max([w for _, w, _ in rows] + [r or 0.0 for _, _, r in rows] + [0.01])
    out = ""
    for i, (name, weight, risk) in enumerate(rows):
        line = (
            f'<div class="sr"><span class="sbar"><i style="width:{max(weight, 0) / top * 100:.1f}%">'
            f"</i></span><b>{weight * 100:.0f}%</b><small>of the value</small></div>"
        )
        if risk is not None:
            hot = weight > 0 and risk / weight >= 1.3
            line += (
                f'<div class="sr{" hot" if hot else ""}"><span class="sbar"><i '
                f'style="width:{max(risk, 0) / top * 100:.1f}%"></i></span>'
                f"<b>{risk * 100:.0f}%</b><small>of the risk</small></div>"
            )
        out += (
            f'<li><a class="sn" href="/s/{esc(name)}"><i style="background:{sym_color(i)}"></i>'
            f"{esc(name)}</a><div>{line}</div></li>"
        )
    return f'<ul class="shares">{out}</ul>'


def corr_grid(corr) -> str:
    """How the holdings moved together: a small grid, stronger colour for a closer link."""
    names = list(corr.columns)
    head = "".join(f"<th>{esc(n)}</th>" for n in names)
    rows = ""
    for a in names:
        cells = ""
        for b in names:
            if a == b:
                cells += '<td class="muted">-</td>'
                continue
            c = float(corr.loc[a, b])
            strength = min(abs(c), 1.0) * 62
            cells += (
                f'<td style="background:color-mix(in srgb,var(--accent) {strength:.0f}%,'
                f'transparent)" title="{esc(a)} and {esc(b)}">{c:.2f}</td>'
            )
        rows += f"<tr><th>{esc(a)}</th>{cells}</tr>"
    return f'<table class="corr"><tr><th></th>{head}</tr>{rows}</table>'


def kpi(label: str, num: str, unit: str, sub: str, kind: str = "") -> str:
    """One key figure tile; `kind` colours the stripe (warn, bad)."""
    return (
        f'<div class="kpi {kind}"><h3>{esc(label)}</h3><div class="num">{esc(num)}'
        f'<span class="unit">{esc(unit)}</span></div><p>{esc(sub)}</p></div>'
    )


def age_kpi(digest) -> str:
    """How old the data is, as a key figure; amber with failures, red when stale."""
    if not (digest and digest.last_run):
        return kpi("Data age", "-", "", "nothing collected yet", "warn")
    hours = (datetime.now(UTC) - datetime.fromisoformat(digest.last_run)).total_seconds() / 3600
    num, unit = (f"{hours * 60:.0f}", "min") if hours < 1 else (f"{hours:.0f}", "h")
    failed = any("failed" in w for w in digest.warnings)
    kind = "bad" if hours > morning.STALE_HOURS else "warn" if failed else ""
    sub = "since the last collection" + (", with failures" if failed else "")
    return kpi("Data age", num, unit, sub, kind)


def spark(values: list[float], label: str = "closing prices", neutral: bool = False) -> str:
    """A tiny price line as inline SVG (numbers only; no script, nothing from outside)."""
    if len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1.0
    step = 100 / (len(values) - 1)
    pts = " ".join(f"{i * step:.1f},{23 - (v - lo) / span * 21:.1f}" for i, v in enumerate(values))
    kind = "flat" if neutral else "up" if values[-1] >= values[0] else "down"
    return (
        f'<svg class="spark {kind}" viewBox="0 0 100 24" preserveAspectRatio="none" role="img" '
        f'aria-label="{esc(label)}, last {len(values)} days">'
        f'<polygon class="fill" points="0,24 {pts} 100,24"/><polyline points="{pts}"/></svg>'
    )


def source_options(
    specs, default: str = "", blank: str = "(use default)", names: bool = False
) -> str:
    """A choice of sources by what they are, not by their ids. With no `default` id the first
    entry is `blank` (an empty value the handler resolves)."""
    items = "" if default else f'<option value="">{esc(blank)}</option>'
    for sp in specs:
        text = readable.source_name(sp.id) if names else sp.title
        sel = " selected" if sp.id == default else ""
        items += f'<option value="{esc(sp.id)}"{sel}>{esc(text)}</option>'
    return items
