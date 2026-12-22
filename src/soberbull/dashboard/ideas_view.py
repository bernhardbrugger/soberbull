"""One idea as HTML: how many checks it passed, its price against what the insiders paid, and each
check with its answer; plus the record of past ideas. Company names come from filings: `esc`."""

from __future__ import annotations

import pandas as pd

from .. import ideas
from ..readable import signed
from .widgets import avatar, chip, esc, open_link

STATE = {True: ("yes", "✓", "yes"), False: ("no", "–", "no"), None: ("na", "?", "not known")}
SHORT = 3  # cards on the Today page


def pips_html(i: ideas.Idea) -> str:
    """One segment per check: filled for yes, empty for no, dashed for not known."""
    marks = "".join(f'<i class="{STATE[c.ok][0]}"></i>' for c in i.checks)
    return f'<span class="pips" role="img" aria-label="{esc(ideas.score_words(i))}">{marks}</span>'


def chart_html(i: ideas.Idea) -> str:
    """The price line, a dashed line at what the insiders paid and a dot on each day they bought.
    Without words inside, so it scales on a phone; the caption below names everything."""
    if i.closes is None or len(i.closes) < 2:
        return ""
    close = i.closes
    values = [float(v) for v in close]
    paid = i.paid if i.gap is not None else None  # a price that does not fit is not drawn
    lo, hi = min([*values, *([paid] if paid else [])]), max([*values, *([paid] if paid else [])])
    span = (hi - lo) or 1.0
    w, h, pad = 480, 120, 8

    def x(n: int) -> float:
        return pad + (w - 2 * pad) * n / (len(values) - 1)

    def y(v: float) -> float:
        return pad + (h - 2 * pad) * (1 - (v - lo) / span)

    line = " ".join(f"{x(n):.1f},{y(v):.1f}" for n, v in enumerate(values))
    level = f'<line x1="0" x2="{w}" y1="{y(paid):.1f}" y2="{y(paid):.1f}"/>' if paid else ""
    dots = ""
    for day in i.bought:
        at = int(close.index.searchsorted(pd.Timestamp(day)))
        if at < len(values) and pd.Timestamp(day) >= close.index[0]:
            dots += (
                f'<circle cx="{x(at):.1f}" cy="{y(values[at]):.1f}" r="5">'
                f"<title>{esc(day)}: insiders bought</title></circle>"
            )
    label = f"{i.symbol}, last {len(values)} closing prices, and what insiders paid"
    return (
        f'<svg class="idchart" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">'
        f'{level}<polyline points="{line}"/>{dots}</svg>'
    )


def _caption(i: ideas.Idea) -> str:
    if i.price is None or i.gap is None or not i.paid:
        return ""
    return (
        f'<p class="idcap"><span><b>{i.price:,.2f}</b> last close</span>'
        f'<span class="paid"><b>{i.paid:,.2f}</b> insiders paid</span>'
        f'<span class="dot">a day they bought</span></p>'
    )


def _rows(checks: list[ideas.Check], label: str) -> str:
    rows = "".join(
        f'<li class="{STATE[c.ok][0]}"><i aria-hidden="true">{STATE[c.ok][1]}</i>'
        f'<span><b>{esc(c.label)}</b><span class="vh">: {STATE[c.ok][2]}. </span>'
        f'<small class="tdfacts">{esc(c.text)}</small></span></li>'
        for c in checks
    )
    return f'<ul class="idchecks" aria-label="{esc(label)}">{rows}</ul>'


def checks_html(i: ideas.Idea) -> str:
    """What it did not pass stays in sight; what it passed is one click away."""
    against = [c for c in i.checks if not c.ok]
    passed = [c for c in i.checks if c.ok]
    out = (
        '<p class="meta">Not passed, or not known</p>'
        + _rows(against, f"{i.symbol}: not passed or not known")
        if against
        else '<p class="tdfacts">No check failed. That is still no promise.</p>'
    )
    if passed:
        out += (
            f'<details class="manage"><summary>{len(passed)} passed</summary>'
            f"{_rows(passed, f'{i.symbol}: passed')}</details>"
        )
    return out


def _head(i: ideas.Idea, tag: str) -> str:
    return (
        f'<div class="idhead">{avatar(i.symbol)}<{tag}>{esc(i.symbol)}'
        f"<small>{esc(i.name)}</small></{tag}>"
        f'<span class="idscore"><b>{i.passed}</b> of {len(i.checks)}</span></div>{pips_html(i)}'
    )


def card_html(i: ideas.Idea, csrf: str) -> str:
    sym = esc(i.symbol)
    new = "" if i.listed else chip("new on the list")
    return (
        f'<article class="tdcell idea" id="idea-{sym}">{_head(i, "h2")}'
        f'<p class="tdfacts">{esc(ideas.bought_words(i))}. {open_link(i.url)} {new}</p>'
        f"{chart_html(i)}{_caption(i)}{checks_html(i)}"
        f'<form method="post" action="/portfolio/add">{csrf}'
        f'<input type="hidden" name="symbol" value="{sym}">'
        '<input type="hidden" name="watchlist" value="ideas">'
        '<input type="hidden" name="fetch" value="1">'
        f'<button class="ghost">Follow {sym}</button></form></article>'
    )


def track_html(track: ideas.Track) -> str:
    """The record: per group a bar for the share that beat its benchmark, half marked."""
    rows = "".join(
        f'<li><b>{esc(name)}</b><span class="half" aria-hidden="true">'
        f'<i style="width:{beat / n * 100:.0f}%"></i></span>'
        f'<span class="tdfacts">{beat} of {n} beat it, middle difference '
        f"{signed(mid * 100, 1)} points</span></li>"
        for name, n, beat, mid in ideas.groups(track)
    )
    bars = f'<ul class="idtrack" aria-label="Record of past ideas">{rows}</ul>' if rows else ""
    small = (
        '<p class="meta">The mark in each bar is one half, what a coin gives. The groups are small '
        "and overlap in time, so read them as a diary, not as proof.</p>"
        if rows
        else ""
    )
    return f'<p class="tdline">{esc(ideas.track_words(track))}</p>{bars}{small}'


def rules_html() -> str:
    items = "".join(f"<li><b>{esc(label)}.</b> {esc(why)}</li>" for _, label, why in ideas.RULES)
    return (
        '<details class="manage"><summary>How the list is made</summary>'
        f"<p>Only companies you do not follow, where directors or officers bought for "
        f"${ideas.MIN_TOTAL:,.0f} or more on the open market within {ideas.WINDOW_DAYS} days. "
        "Funds that own more than 10% do not count. Then seven questions, all worth the same:</p>"
        f"<ol>{items}</ol><p>{esc(ideas.NOTE)} The rules are fixed in the program, so they cannot "
        f"be bent until a favourite passes. At most {ideas.LIST} names are kept.</p></details>"
    )


def today_html(d: ideas.Ideas, chatter: list[dict]) -> str:
    """The short version for the Today page: the first names, and what people merely talk about."""
    title = "<h2>Ideas to read about</h2>"
    talk = ", ".join(f"{esc(c['symbol'])} ({esc(c['text'])})" for c in chatter)
    talk = f'<p class="meta">Only talked about: {talk}. Chatter, not research.</p>' if talk else ""
    if not d.found:
        words = esc(ideas.empty_words(d))
        return f'{title}<p class="sub">{words} <a href="/ideas">Open Ideas</a></p>{talk}'
    cards = "".join(
        f'<li class="tdcard">{_head(i, "h3")}'
        f'<span class="tdfacts">{esc(ideas.bought_words(i))}.</span>{chart_html(i)}</li>'
        for i in d.found[:SHORT]
    )
    return (
        f'{title}<ul class="tdcards" aria-label="Ideas">{cards}</ul>{talk}'
        '<p class="meta">Names you do not follow, ordered by seven fixed checks, not by their last '
        'jump. A place to start reading, not a reason to act. <a href="/ideas">All ideas and how '
        "past ones did</a></p>"
    )
