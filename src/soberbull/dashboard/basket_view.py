"""The basket page of one stock: a note form and the dated list of everything about it."""

from __future__ import annotations

import pandas as pd

from ..basket import GROUPS, Entry, group_of, only
from .widgets import MARK_STYLE, chip, esc, price_chart

TONES = {
    "insider-buy": "ok",
    "insider-sell": "exp",
    "analysis": "exp",
    "thesis-closed": "ok",
}


def entry_html(e: Entry) -> str:
    """One dated entry. Everything written by someone else (insider names, your own text) goes
    through `esc`; a line break in a stored answer stays a line break."""
    title = f' <span class="muted">{esc(e.title)}</span>' if e.title and e.kind != "note" else ""
    body = "<br>".join(esc(line) for line in e.text.splitlines())
    more = f' <a href="{esc(e.href)}">Open</a>' if e.href else ""
    return (
        f'<li class="tl-{esc(e.kind)}"><div class="tlhead"><time datetime="{esc(e.at)}">'
        f"{esc(e.day)}</time>{chip(e.label, TONES.get(e.kind, ''))}{title}</div>"
        f'<p class="tlbody">{body}{more}</p></li>'
    )


def chart_html(sym: str, close: pd.Series | None, entries: list[Entry]) -> str:
    """The closes of the stock with a mark on the day of every entry shown below it (the filter
    applies to both), and a key for the kinds of mark that are on the chart."""
    if not entries:
        return ""
    if close is None or len(close.dropna()) < 2:
        return (
            f'<p class="meta">No chart: there are no stored prices for {esc(sym)} yet. '
            'Collect them on <a href="/runs">Runs</a>.</p>'
        )
    series = close.dropna()
    first = min(pd.Timestamp(e.day) for e in entries)
    shown = int(series.index.searchsorted(first))  # reach back to the oldest entry, not beyond
    days = min(max(len(series) - shown + 10, 60), 500)
    start, last = series.tail(days).index[0], series.index[-1]
    marks = []
    for e in entries:
        day, words = pd.Timestamp(e.day), " ".join(e.text.split())[:90]
        if day < start:
            continue  # older than the chart reaches
        if day > last:  # written after the last stored close: at the end of the line, dated
            day, words = last, f"{e.day}: {words}"
        marks.append((day, e.mark, words))
    if not marks:
        return ""
    chart = price_chart(close, marks=marks, days=days, label=f"{sym} closing prices")
    if not chart:
        return ""
    kinds = []
    for _, kind, _ in marks:
        if kind not in kinds:
            kinds.append(kind)
    key = " · ".join(
        f'<span style="color:{MARK_STYLE[k][0]}">{esc(MARK_STYLE[k][1])}</span>' for k in kinds
    )
    return (
        f'<div class="chartbox">{chart}</div>'
        f'<p class="meta">Marks on the days of the entries below: {key}. Hover a mark for the '
        "day and the words.</p>"
    )


def filter_nav(entries: list[Entry], symbol: str, active: str) -> str:
    """Links, one per kind of entry that exists (with its count), plus "All". Plain links, no
    script: the page is rendered again with the choice."""
    counts: dict[str, int] = {}
    for e in entries:
        counts[group_of(e.kind)] = counts.get(group_of(e.kind), 0) + 1
    if len(counts) < 2:
        return ""  # one kind only: nothing to filter
    base = f"/s/{esc(symbol)}/basket"

    def link(key: str, label: str, n: int) -> str:
        href = base if key == "all" else f"{base}?kind={key}"
        on = " aria-current=true class=on" if key == active else ""
        return f'<a href="{href}#timeline"{on}>{esc(label)} <small>{n}</small></a>'

    links = link("all", "All", len(entries)) + "".join(
        link(key, GROUPS[key][0], counts[key]) for key in GROUPS if key in counts
    )
    return f'<nav class="ranges kinds" aria-label="Kind of entry">{links}</nav>'


def timeline_html(entries: list[Entry], symbol: str, group: str = "all") -> str:
    if entries and group in GROUPS and not only(entries, group):
        return (
            f'<div class="note">Nothing under “{esc(GROUPS[group][0])}” in the basket of '
            f'{esc(symbol)}. <a href="/s/{esc(symbol)}/basket#timeline">Show everything</a></div>'
        )
    entries = only(entries, group)
    if not entries:
        sym = esc(symbol)
        return (
            '<div class="note">Nothing in the basket of '
            f"{sym} yet. Write a note above, ask why it moved, or write a thesis; "
            "analyses and insider trades appear here as they are stored.</div>"
            '<p class="updaterow">'
            f'<a class="button" href="/explore?symbol={sym}&amp;run=1">Why did it move?</a>'
            '<a class="button ghost" href="/journal">Write a thesis</a></p>'
        )
    return '<ol class="timeline">' + "".join(entry_html(e) for e in entries) + "</ol>"


def note_form(csrf: str, symbol: str) -> str:
    sym = esc(symbol)
    return (
        f'<form method="post" action="/basket/note" class="formgrid" id="note">{csrf}'
        f'<input type="hidden" name="symbol" value="{sym}">'
        f'<label class="wide">Add a note<textarea name="text" required maxlength="2000" rows="3" '
        f'placeholder="What did you see, think or decide about {sym} today?"></textarea></label>'
        "<button>Save note</button></form>"
        '<p class="sub">Notes are dated and never edited, like the journal: later thoughts go in '
        "as new notes, so hindsight cannot rewrite what you thought at the time.</p>"
    )
