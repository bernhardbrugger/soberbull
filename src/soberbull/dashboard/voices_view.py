"""HTML of the voices: who spoke about or traded a stock, what the price did since, and the
record of each source. Names, quotes and titles are third-party text: always `esc`."""

from __future__ import annotations

from .. import voices
from .outlook_view import ARROW, TONE
from .widgets import avatar, chip, esc, open_link

TODAY = 3  # calls shown on Today
SHOWN = 4  # calls shown per stock before the rest folds away


def _call_html(c: voices.Call, named: bool = False) -> str:
    where = f" · {esc(c.place)}" if c.place and c.place != c.who else ""
    weight = voices.WEIGHTS.get(c.weight, "")
    delay = f" · traded {esc(c.acted)}" if c.acted and c.acted != c.day else ""
    title = f'<small class="meta">{esc(c.title)}</small>' if c.title else ""
    quote = f'<q class="voq">{esc(c.text)}</q>' if c.text else ""
    against = (
        f'<small class="voagainst"><b>Against it:</b> {esc(c.against)}</small>' if c.against else ""
    )
    state = {True: chip("right", "ok"), False: chip("wrong", "bad"), None: ""}[c.right]
    name = (
        f'<a class="tdmsym" href="/s/{esc(c.symbol)}">{avatar(c.symbol)}<b>{esc(c.symbol)}</b></a>'
        if named
        else ""
    )
    return (
        f'<li>{name}<span class="olsay"><b>{esc(c.who)}</b>{where}<br>'
        f'<span class="{TONE.get(c.lean, "")}">{ARROW.get(c.lean, "–")} {esc(voices.did_words(c))}</span>'
        f"{f', {esc(weight)}' if weight else ''}{quote}{against}{title}"
        f'<small class="meta">known since {esc(c.day)}{delay}{open_link(c.url) if c.url else ""}'
        f'</small></span><span class="olend">{state}<small>{esc(voices.since_words(c))}</small>'
        "</span></li>"
    )


def calls_html(calls: list[voices.Call], label: str) -> str:
    first = "".join(_call_html(c) for c in calls[:SHOWN])
    rest = "".join(_call_html(c) for c in calls[SHOWN:])
    more = (
        f'<details class="manage"><summary>{len(calls) - SHOWN} more</summary>'
        f'<ul class="ollist solo">{rest}</ul></details>'
        if rest
        else ""
    )
    return f'<ul class="ollist solo" aria-label="{esc(label)}">{first}</ul>{more}'


def stock_html(s: voices.Stock) -> str:
    held = f" {chip('you hold it')}" if s.held else ""
    return (
        f'<section class="tdcell"><div class="vohead"><a class="tdmsym" href="/s/{esc(s.symbol)}">'
        f"{avatar(s.symbol)}<b>{esc(s.symbol)}</b></a>{held}"
        f"<span>{esc(voices.stock_words(s))}</span></div>"
        f"{calls_html(s.calls, f'Voices on {s.symbol}')}</section>"
    )


def records_html(found: list[voices.Record]) -> str:
    rows = ""
    for r in found:
        bar = (
            f'<p class="olscore" role="img" aria-label="{r.right} of {r.done} right, a coin gets '
            f'half"><i style="width:{r.right / r.done * 100:.0f}%"></i></p>'
            if r.done
            else ""
        )
        rows += f"<li><b>{esc(r.name)}</b>{bar}<small>{esc(voices.record_words(r))}</small></li>"
    if not rows:
        rows = (
            "<li><small>Nothing can be measured yet: that takes prices of the stock.</small></li>"
        )
    return (
        '<section class="tdcell"><h2>Have they been right?</h2><p class="sub">Beyond the '
        f"market, {voices.HORIZON} trading days after everyone could know. The mark is what a "
        f'coin gets.</p><ul class="vorec">{rows}</ul></section>'
    )


def names_html(found: list[voices.Name]) -> str:
    if not found:
        return ""
    rows = "".join(
        f'<li><a class="tdmsym" href="/search?q={esc(n.symbol)}">{avatar(n.symbol)}'
        f"<b>{esc(n.symbol)}</b></a><small>{esc(voices.name_words(n))}</small></li>"
        for n in found
    )
    return (
        '<section class="tdcell"><h2>Not on your lists</h2><p class="sub">Named or traded by '
        f'several people in the last {voices.RECENT_DAYS} days.</p><ul class="vonames">{rows}</ul>'
        "</section>"
    )


def how_html() -> str:
    return (
        '<details class="manage"><summary>How this works</summary><ul>'
        "<li><b>From when it counts.</b> From the first close after the day the public could know "
        "it: the day it was said, or the day a trade was disclosed. Congress may take 45 days, so "
        "the price has often moved before.</li>"
        "<li><b>What is measured.</b> The stock's move minus its benchmark's. Several trades of "
        "one person in one stock on one day count once.</li>"
        "<li><b>What is missing.</b> Only stocks whose prices you store can be measured, so this "
        "is not anybody's whole record. A sale can have many reasons and is not always a view."
        "</li>"
        f"</ul><p>{esc(voices.NOTE)}</p></details>"
    )


def today_html(found: voices.Voices) -> str:
    """The short version for Today: the latest calls on your stocks."""
    calls = sorted((c for s in found.stocks for c in s.calls), key=lambda c: c.day, reverse=True)
    rows = "".join(_short_html(c) for c in calls[:TODAY])
    return (
        f'<h2>Others on your stocks</h2><ul class="ollist solo">{rows}</ul>'
        '<p class="meta">Their words and trades, not a signal. '
        '<a href="/voices">All voices and how they did</a></p>'
    )


def _short_html(c: voices.Call) -> str:
    where = f" · {esc(c.place)}" if c.place and c.place != c.who else ""
    return (
        f'<li><span class="olsay"><a href="/s/{esc(c.symbol)}"><b>{esc(c.symbol)}</b></a> '
        f'<span class="{TONE.get(c.lean, "")}">{ARROW.get(c.lean, "–")} '
        f"{esc(voices.did_words(c))}</span>"
        f'<small class="meta">{esc(c.who)}{where}</small></span>'
        f'<span class="olend"><small>{esc(c.day)}</small></span></li>'
    )
