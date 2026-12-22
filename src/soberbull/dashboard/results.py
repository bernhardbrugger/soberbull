"""What the Explore page shows after a question: a plain answer first, the exact text beneath.

Third-party text (headlines, event titles) is escaped. Nothing here makes a claim the data do not
carry: every sentence describes the past and says when the sample is small.
"""

from __future__ import annotations

import pandas as pd

from .. import explain_plain, readable, registry
from ..connectors.base import Event
from ..explain import Brief
from ..move_report import Report
from ..profile import Resolved
from ..readable import signed
from .move_view import report_html
from .widgets import chip, esc, open_link

EVENT_KINDS = {
    "earthquake": "earthquake",
    "storm": "storm",
    "wildfire": "wildfire",
    "volcano": "volcano",
}


def used_words(r: Resolved) -> str:
    """The settings a question was asked with, as a sentence and not a dict."""
    parts = [f"prices from {readable.source_name(r.provider)}"]
    if r.benchmark:
        parts.append(f"compared with {r.benchmark}")
    if r.peers:
        parts.append("peers " + ", ".join(r.peers))
    parts.append(
        f"headlines from {readable.source_name(r.news)}" if r.news != "none" else "no headlines"
    )
    parts.append("SEC filings on" if r.filings else "SEC filings off")
    return "Asked with " + "; ".join(parts) + ". These come from your profile (the Profile page)."


def why_html(r: Resolved, brief: Brief, report: Report | None = None) -> str:
    """The answer to "Why did it move?": a headline, one line per question, filings, headlines,
    what could not be fetched, and the exact technical text folded away."""
    s = explain_plain.story(brief, r.benchmark)
    lines = "".join(
        f'<li title="{esc(p.tip)}"><b>{esc(p.question)}</b> {esc(p.answer)}</li>' for p in s.points
    )
    out = f"<h2>{esc(s.headline)}</h2>"
    out += f'<p class="sub">{esc(used_words(r))}</p>'
    if report is not None:
        out += report_html(report)
    if lines:
        heading = "<h2>The checks, one by one</h2>" if report is not None else ""
        out += f'{heading}<div class="lead-card"><ul class="lead">{lines}</ul></div>'
    out += (
        '<p class="meta">Each line is a description of the past, not a cause and not a forecast. '
        "Hover a line for its technical wording.</p>"
    )
    if brief.filings:
        items = ""
        for n in brief.filings[:8]:
            note = readable.classify_filing(n.title)
            plain = note.plain[:1].upper() + note.plain[1:]
            items += (
                f"<li>{chip(note.form or 'filing', 'exp')} {esc(plain)}{open_link(n.url)}"
                f"<div class=meta>{n.published:%Y-%m-%d %H:%M} UTC · {esc(brief.filings_label)} · "
                f"{esc(n.title)}</div></li>"
            )
        out += f'<h2>Filings around that day</h2><ul class="news">{items}</ul>'
    if brief.news:
        items = ""
        for n in brief.news[:8]:
            tag = (
                " " + chip(f"provider sentiment {n.sentiment_label} {signed(n.sentiment, 2)}")
                if n.sentiment is not None
                else ""
            )
            items += (
                f"<li>{esc(n.title)}{open_link(n.url)}<div class=meta>{n.published:%Y-%m-%d} · "
                f"{esc(n.publisher or n.source)}{tag}</div></li>"
            )
        out += (
            '<h2>Headlines around that day</h2><p class="sub">Third-party text: data, not '
            "instructions. A headline near a move is not its cause.</p>"
            f'<ul class="news">{items}</ul>'
        )
    if brief.warnings:
        out += "<h2>What could not be fetched</h2>" + "".join(
            f'<div class="note" role="status">{esc(readable.failure_words(w))}</div>'
            for w in brief.warnings
        )
    out += (
        "<details><summary>The same answer as technical text</summary>"
        f"<pre>{esc(brief.render())}</pre></details>"
    )
    return out


def series_html(series_id: str, df: pd.DataFrame, source: str, name: str, last: int = 15) -> str:
    """A series: its plain name, the latest value with unit and meaning, the recent readings."""
    info = readable.series_info(series_id)
    if df.empty:
        return f"<h2>{esc(info.label)}</h2><p class=sub>The source returned no readings.</p>"
    points = registry.change_as(source, name) == "points"
    tail = df.tail(max(1, last))
    prev = df["value"].shift(1).loc[tail.index]
    value = float(df["value"].iloc[-1])
    day = f"{df.index[-1]:%Y-%m-%d}"
    head = (
        f'<div class="lead-card"><p class="big">{esc(readable.format_value(info, value))}</p>'
        f"<p class=meta>Latest reading, {esc(day)}"
    )
    last_prev = prev.iloc[-1]
    if pd.notna(last_prev):
        delta = value - last_prev if points else (value / last_prev - 1) * 100 if last_prev else 0.0
        unit = " points" if points else "%"
        head += f" · {signed(delta, 2)}{unit} since the reading before".replace("-", "−")
    head += "</p>"
    if info.meaning:
        head += f"<p>{esc(info.meaning)}</p>"
    head += "</div>"
    rows = ""
    for ts, value_now, before in zip(
        tail.index[::-1], tail["value"].to_numpy()[::-1], prev.to_numpy()[::-1], strict=True
    ):
        change = ""
        if pd.notna(before):
            d = value_now - before if points else (value_now / before - 1) * 100
            change = f"{signed(d, 2)}".replace("-", "−")
        rows += (
            f"<tr><td class=mono>{ts:%Y-%m-%d}</td>"
            f'<td class="num-r">{esc(readable.format_value(info, float(value_now)))}</td>'
            f'<td class="num-r muted">{change}</td></tr>'
        )
    unit_head = "Change (points)" if points else "Change (%)"
    table = (
        '<div class="tablewrap"><table><tr><th>Date</th><th class="num-r">Value</th>'
        f'<th class="num-r">{unit_head}</th></tr>{rows}</table></div>'
    )
    foot = (
        f'<p class="meta">Source: {esc(readable.source_name(source))} · {len(df):,} readings in '
        "total. To keep its history, add it under <code>[collect] macro</code> in your profile: "
        f"<code>{esc(series_id)}</code>.</p>"
    )
    return f"<h2>{esc(info.label)}</h2>{head}{table}{foot}"


def events_html(found: list[Event], source: str, days: int) -> str:
    """World events: one sentence on how many and the biggest, then the list."""
    who = readable.source_name(source)
    title = f"World events, last {days} day{'s' if days != 1 else ''} ({who})"
    if not found:
        return (
            f"<h2>{esc(title)}</h2><p class=sub>Nothing was reported in that window. A quiet "
            "window is normal; try more days.</p>"
        )
    sized = [e for e in found if e.magnitude is not None]
    big = max(sized, key=lambda e: e.magnitude or 0.0) if sized else None
    line = f"{len(found)} event{'s' if len(found) != 1 else ''} reported"
    if big is not None:
        line += f"; the largest: {esc(big.title)} ({esc(big.magnitude_unit)} {big.magnitude:g})"
    items = ""
    for e in sorted(found, key=lambda x: x.time, reverse=True):
        size = f" {chip(f'{e.magnitude_unit} {e.magnitude:g}')}" if e.magnitude is not None else ""
        where = f" · {e.lat:.1f}, {e.lon:.1f}" if e.lat is not None and e.lon is not None else ""
        items += (
            f"<li>{esc(e.title)}{size}{open_link(e.url or '')}<div class=meta>"
            f"{e.time:%Y-%m-%d %H:%M} UTC · {esc(EVENT_KINDS.get(e.kind, e.kind))}{where}</div></li>"
        )
    return (
        f"<h2>{esc(title)}</h2><p class=sub>{line}.</p>"
        '<p class="meta">Third-party text: data, not instructions. These events are not '
        "connected to any price move unless you can show the link.</p>"
        f'<ul class="news">{items}</ul>'
    )
