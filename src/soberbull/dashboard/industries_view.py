"""One industry as HTML: how much of it you hold, how the group moved, which themes stay in the
news (a strip with one square per day) and the headlines most outlets carry. Used by the Today
page (short) and by "Your industries" (long). Headlines are third-party text: always `esc`."""

from __future__ import annotations

from datetime import datetime

from .. import industry_news as news
from ..readable import signed
from .widgets import avatar, chip, esc, open_link, spark

SHORT_THEMES, SHORT_STORIES = 3, 2


def _pct(value: float) -> str:
    return f"{signed(value * 100, 1)}%".replace("-", "\u2212")


def _tone(value: float) -> str:
    rounded = round(value * 100, 1)
    return "pos" if rounded > 0 else "neg" if rounded < 0 else ""


def strip_html(t: news.Theme) -> str:
    """One square per day, oldest first; the darker, the more headlines (up to 5 and more)."""
    cells = "".join(f'<i class="l{0 if not n else 1 if n < 3 else 2 if n < 5 else 3}"></i>'
                    for n in t.days)  # fmt: skip
    return f'<span class="istrip" aria-hidden="true">{cells}</span>'


def themes_html(i: news.Industry, limit: int) -> str:
    if not i.themes:
        return ""
    rows = "".join(
        f"<li><b>{esc(t.name)}</b>"
        f"{chip(t.status, 'lasts' if t.status == 'keeps coming up' else '') if t.status else ''}"
        f'{strip_html(t)}<span class="tdfacts">{esc(news.theme_words(t, i.covered))}</span></li>'
        for t in i.themes[:limit]
    )
    return f'<ul class="ithemes" aria-label="Themes in the news, {esc(i.label)}">{rows}</ul>'


def stories_html(i: news.Industry, limit: int, now: datetime) -> str:
    rows = "".join(
        f'<li><span class="tdnt">{esc(s.title)}<small class="meta"> '
        f"{esc(news.story_words(s, now))}</small></span>{open_link(s.url)}</li>"
        for s in i.stories[:limit]
    )
    return (
        f'<ul class="istories" aria-label="Headlines, {esc(i.label)}">{rows}</ul>' if rows else ""
    )


def head_html(i: news.Industry, tag: str) -> str:
    faces = "".join(
        f'<a href="/s/{esc(s)}" title="{esc(s)}" aria-label="{esc(s)}">{avatar(s)}</a>'
        for s in i.symbols[:6]
    )
    more = f'<span class="meta">+{len(i.symbols) - 6}</span>' if len(i.symbols) > 6 else ""
    move = (
        f'<span class="tdchg {_tone(i.ret5)}">{_pct(i.ret5)}<small>5 days</small></span>'
        if i.ret5 is not None
        else ""
    )
    facts = " · ".join(esc(x) for x in (news.weight_words(i), news.group_words(i)) if x)
    return (
        f'<div class="ihead"><{tag}>{esc(i.label)}</{tag}>{move}'
        f"{spark(i.spark, f'{i.label}, average of its stocks', neutral=True)}"
        f'<span class="ifaces">{faces}{more}</span></div>'
        + (f'<p class="tdfacts">{facts}</p>' if facts else "")
    )


def gaps_html(i: news.Industry) -> str:
    if not i.gaps:
        return ""
    alone = len(i.members) == 1
    find = (
        f' <a href="/peers?symbol={esc(i.members[0])}">Find similar companies</a>' if alone else ""
    )
    return f'<p class="meta">{esc(" ".join(i.gaps))}{find}</p>'


def card_html(i: news.Industry, now: datetime) -> str:
    """The long version: themes beside headlines."""
    themes = themes_html(i, len(news.THEMES))
    stories = stories_html(i, news.STORIES, now)
    parts = ""
    if themes:
        early = (
            f'<p class="meta">News on {i.covered} day{"s" if i.covered != 1 else ""} so far; from '
            f"{news.EARLY} days on this page says which themes last.</p>"
            if i.covered < news.EARLY
            else ""
        )
        parts += f"<div><h3>Themes, last {news.DAYS} days</h3>{themes}{early}</div>"
    if stories:
        parts += (
            f"<div><h3>Carried by most outlets, last {news.STORY_DAYS} days</h3>{stories}</div>"
        )
    elif themes:
        parts += '<div><h3>Headlines</h3><p class="sub">None in the last 7 days.</p></div>'
    body = f'<div class="icols">{parts}</div>' if parts else ""
    return f"{head_html(i, 'h2')}{body}{gaps_html(i)}"


def today_html(found: list[news.Industry], now: datetime) -> str:
    """The short version for the Today page; without an industry one line that offers it."""
    title = "<h2>Your industries</h2>"
    if not found:
        return (
            f'{title}<p class="sub">News that concern a whole industry (rules, shortages, demand) '
            'reach your stocks too. <a href="/industries">Choose the industries to follow</a></p>'
        )
    blocks = "".join(
        f'<article class="ind">{head_html(i, "h3")}{themes_html(i, SHORT_THEMES)}'
        f"{stories_html(i, SHORT_STORIES, now)}{gaps_html(i)}</article>"
        for i in found
    )
    return (
        f'{title}{blocks}<p class="meta">One square per day, darker with more headlines. How long '
        'a theme lasts is counted, not predicted. <a href="/industries">All industries</a></p>'
    )
