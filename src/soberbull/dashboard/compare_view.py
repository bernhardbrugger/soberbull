"""Compare a symbol with up to four others: a form, every line starting at 100, and a list.

Everything is a plain link or a GET form (`/s/MU?compare=NVDA+AMD`), so there is no script and the
comparison can be shared as an address. Prices come from the local store; nothing is requested."""

from __future__ import annotations

import re

import pandas as pd

from ..analytics.compare import Compared, rebase
from ..checks import check_symbol
from ..readable import signed
from .widgets import _both_canvases, esc

MAX_OTHERS = 4


def parse(raw: str, own: str) -> tuple[list[str], list[str]]:
    """(symbols, notes) from text such as "nvda, amd": upper-cased, once each, not the symbol
    itself, at most four. A word that is not a ticker is named in the notes, not dropped silently."""
    names: list[str] = []
    notes: list[str] = []
    for word in re.split(r"[\s,;+]+", raw.strip()):
        if not word:
            continue
        try:
            sym = check_symbol(word)
        except ValueError:
            notes.append(f"{word[:20]!r} is not a ticker symbol.")
            continue
        if sym != own and sym not in names:
            names.append(sym)
    if len(names) > MAX_OTHERS:
        notes.append(
            f"At most {MAX_OTHERS} others at once; {', '.join(names[MAX_OTHERS:])} left out."
        )
    return names[:MAX_OTHERS], notes


def _href(own: str, names: list[str]) -> str:
    query = f"?compare={'+'.join(names)}" if names else ""
    return f"/s/{esc(own)}{query}#compare"


def side_by_side(c: Compared, bench_name: str) -> str:
    """Several symbols with none of them the main one: the lines, and beside them the names from
    the best to the worst, so the list reads like the ends of the lines."""
    names = [n for n in c.lines if n != bench_name]
    colour = {n: f"var(--s{i + 1})" for i, n in enumerate(names)}
    colour[bench_name] = "var(--muted)"
    items = "".join(
        f'<li><i style="background:{colour[n]}"></i><b><a href="/s/{esc(n)}">{esc(n)}</a></b>'
        f"<span>{signed(c.change(n) * 100, 1)}%</span>"
        f"{'<small>benchmark, dashed</small>' if n == bench_name else ''}</li>"
        for n in sorted(c.lines, key=c.change, reverse=True)
    )
    return f'<div class="sbs">{_chart(c, "", bench_name, colour)}<ul class="cmp-list">{items}</ul></div>'


def _chart(c: Compared, own: str, bench_name: str, colour: dict[str, str]) -> str:
    values = pd.concat(list(c.lines.values()))
    lo, hi = min(float(values.min()), 100.0), max(float(values.max()), 100.0)
    pad = ((hi - lo) or 1.0) * 0.06
    lo, hi = lo - pad, hi + pad
    span_days = max((c.end - c.start).days, 1)
    others = [n for n in c.lines if n not in (own, bench_name)]
    who = f"{own} and {len(c.lines) - 1} more" if own else ", ".join(c.lines)
    label = f"{who} rebased to 100 on {c.start:%Y-%m-%d}"

    def draw(w: int, h: int, left: int, right: int, font: int, css: str) -> str:
        top, bottom = 12, 26

        def x(d) -> float:
            return left + (w - left - right) * (d - c.start).days / span_days

        def y(v: float) -> float:
            return top + (h - top - bottom) * (1 - (v - lo) / (hi - lo))

        body = ""
        for k in range(5):
            v = lo + (hi - lo) * k / 4
            body += (
                f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" '
                'style="stroke:var(--line)"/>'
                f'<text x="{w - right + 6}" y="{y(v) + 4:.1f}" style="fill:var(--muted)" '
                f'font-size="{font}">{v:.0f}</text>'
            )
        body += (
            f'<line x1="{left}" x2="{w - right}" y1="{y(100):.1f}" y2="{y(100):.1f}" '
            'style="stroke:var(--muted)" stroke-dasharray="2 3"/>'
            f'<text x="{left}" y="{h - 8}" style="fill:var(--muted)" font-size="{font}">'
            f"{c.start:%Y-%m-%d}</text>"
            f'<text x="{w - right}" y="{h - 8}" text-anchor="end" style="fill:var(--muted)" '
            f'font-size="{font}">{c.end:%Y-%m-%d}</text>'
        )
        order = [n for n in c.lines if n not in (own, *others)] + others + [own] * bool(own)
        for name in order:
            pts = " ".join(f"{x(d):.1f},{y(float(v)):.1f}" for d, v in c.lines[name].items())
            if name == own:
                style, width, extra = "stroke:var(--text)", 2.6, ""
            elif name == bench_name:
                style, width, extra = "stroke:var(--muted)", 1.5, ' stroke-dasharray="4 3"'
            else:
                style, width, extra = f"stroke:{colour[name]}", 2.0, ""
            tip = f"{name} {signed(c.change(name) * 100, 1)}% since {c.start:%Y-%m-%d}"
            body += (
                f'<polyline points="{pts}" fill="none" style="{style}" stroke-width="{width}" '
                f'stroke-linejoin="round"{extra}><title>{esc(tip)}</title></polyline>'
            )
        return (
            f'<svg class="{css}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">'
            f"{body}</svg>"
        )

    return _both_canvases(draw)


def _list(c: Compared, own: str, bench_name: str, names: list[str], hues: dict[str, str]) -> str:
    items = ""
    for name in c.lines:
        if name == own:
            colour, tail = "var(--text)", " <small>this page</small>"
        elif name == bench_name:
            colour, tail = "var(--muted)", " <small>benchmark, dashed</small>"
        else:
            colour = hues[name]
            rest = [n for n in names if n != name]
            tail = (
                f'<a class="cmp-x" href="{_href(own, rest)}" '
                f'aria-label="Remove {esc(name)} from the comparison">remove</a>'
            )
        link = f'<a href="/s/{esc(name)}">{esc(name)}</a>' if name != own else esc(name)
        items += (
            f'<li><i style="background:{colour}"></i><b>{link}</b>'
            f"<span>{signed(c.change(name) * 100, 1)}%</span>{tail}</li>"
        )
    return f'<ul class="cmp-list">{items}</ul>'


def compare_html(
    own: str,
    names: list[str],
    closes: dict[str, pd.Series],
    bench: pd.Series | None,
    bench_name: str,
    followed: list[str],
    notes: list[str],
) -> str:
    """The section: the form and suggestions, then the chart and the list when there is something
    to compare, with what is missing and what to do about it."""
    gaps = list(notes)
    have = [n for n in names if n in closes]
    for n in names:
        if n not in closes:
            gaps.append(
                f'No stored prices for {n}. Add it on <a href="/portfolio">Portfolio</a> to '
                "collect them."
            )
    shown = ""
    if have:
        series = {own: closes[own], **{n: closes[n] for n in have}}
        if bench is not None and bench_name and bench_name not in series:
            series[bench_name] = bench
        c = rebase(own, series)
        auto = (
            bench_name if bench_name not in have else ""
        )  # one you asked for is not "the benchmark"
        if c is None:
            gaps.append("Too few shared days to compare these.")
        else:
            for name, why in c.left_out:
                gaps.append(f"{esc(name)} left out: {esc(why)}.")
            auto = auto if auto in c.lines else ""
            others = [n for n in c.lines if n not in (own, auto)]
            hues = {n: f"var(--s{i + 1})" for i, n in enumerate(others)}
            shown = (
                f'<div class="sbs">{_chart(c, own, auto, hues)}'
                f"{_list(c, own, auto, have, hues)}</div>"
                f'<p class="meta">Each line starts at 100 on {c.start:%Y-%m-%d}, the first day '
                "all of them have a stored price (within the last year). A different start day "
                "would tell a different story. This shows what happened, not why and not what "
                "comes next.</p>"
            )
    chips = "".join(
        f'<a class="chip" href="{_href(own, [*have, f])}">{esc(f)}</a>'
        for f in followed
        if f not in have and f != own
    )[: 6 * 120]
    chips_html = (
        f'<p class="cmp-add"><span>Add one you follow:</span> {chips}</p>'
        if chips and len(have) < MAX_OTHERS
        else ""
    )
    options = "".join(f'<option value="{esc(f)}">' for f in followed)
    form = (
        f'<form class="cmp-form" method="get" action="/s/{esc(own)}#compare">'
        '<label for="cmp-in">Compare with up to four other symbols</label><div class="cmp-row">'
        f'<input id="cmp-in" name="compare" value="{esc(" ".join(have))}" list="cmp-opts" '
        'placeholder="for example NVDA AMD" autocomplete="off" spellcheck="false">'
        f'<datalist id="cmp-opts">{options}</datalist>'
        '<button type="submit">Compare</button>'
        + (f'<a class="button ghost" href="{_href(own, [])}">Clear</a>' if have else "")
        + "</div></form>"
    )
    gap_html = (
        '<div class="note"><b>What is missing</b><ul class="mv-gaps">'
        + "".join(f"<li>{g if '<a ' in g else esc(g)}</li>" for g in gaps)
        + "</ul></div>"
        if gaps
        else ""
    )
    lead = (
        ""
        if shown
        else '<p class="sub">Put other symbols next to this one, each starting at 100 on the '
        "same day, to see how far each went from there.</p>"
    )
    return '<h2 id="compare">Compare</h2>' + lead + form + chips_html + gap_html + shown
