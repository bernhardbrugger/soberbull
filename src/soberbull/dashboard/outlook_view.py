"""What could come next, as HTML: a strip per horizon with every earlier case as a dot, the AI's
reading as a card, and the list of what became of earlier readings. Everything an AI wrote goes
through `esc` and is labelled as its opinion."""

from __future__ import annotations

from .. import outlook
from ..readable import signed
from .widgets import avatar, chip, esc

ARROW = {"up": "▲", "down": "▼", "unclear": "◆"}
TONE = {"up": "pos", "down": "neg", "unclear": ""}


def _pct(v: float, digits: int = 1) -> str:
    return f"{signed(v * 100, digits)}%".replace("-", "−")


def _strip(o: outlook.Outlook, s: outlook.Span, top: float) -> str:
    """One horizon: the ordinary range as a band, each earlier case as a dot, their mean as a bar."""

    def x(v: float) -> float:
        return 2 + 96 * (min(max(v, -top), top) + top) / (2 * top)

    dots = "".join(
        f'<i class="dot r{k % 3}" style="left:{x(c.move):.1f}%" '
        f'title="{esc(c.day)}: {_pct(c.move)}"></i>'
        for k, c in enumerate(s.result.cases)
    )
    p = s.result.past
    mean = f'<i class="mean" style="left:{x(p.mean):.1f}%"></i>' if p.luck is not None else ""
    label = f"Next {outlook.days_words(s.horizon)}: {outlook.span_words(o, s)}"
    return (
        f'<div class="olstrip" role="img" aria-label="{esc(label)}">'
        f'<i class="band" style="left:{x(s.low):.1f}%;width:{max(x(s.high) - x(s.low), 0.5):.1f}%" '
        f'title="{esc(outlook.range_words(o, s))}"></i><i class="zero"></i>{dots}{mean}</div>'
    )


def spans_html(o: outlook.Outlook) -> str:
    title = "<h2>After days like this</h2>"
    if not o.spans:
        return f'{title}<p class="sub">{esc(outlook.headline(o))}</p>'
    ends = [abs(v) for s in o.spans for v in (s.low, s.high, *(c.move for c in s.result.cases))]
    top = max(ends, default=0.0) * 1.04 or 0.01
    rows = "".join(
        f"<li><b>Next {esc(outlook.days_words(s.horizon))}</b>{_strip(o, s, top)}"
        f'<p class="tdfacts">{esc(outlook.span_words(o, s))}</p></li>'
        for s in o.spans
    )
    beyond = f"its move minus {esc(o.market)}'s" if o.market else "its own move"
    return (
        f'{title}<p class="sub">Earlier days when {esc(outlook.alike_words(o))}, and what came '
        f'after: {beyond}.</p><ul class="olrows">{rows}</ul>'
        f'<p class="olaxis" aria-hidden="true"><span>{_pct(-top, 0)}</span><span>0</span>'
        f"<span>{_pct(top, 0)}</span></p>"
        '<p class="hykey"><span class="yes">one earlier case</span>'
        '<span class="avg">their average</span><span class="band">8 of 10 ordinary periods</span></p>'
    )


def reading_html(r: outlook.Reading) -> str:
    rows = "".join(
        f"<dt>{name}</dt><dd>{esc(words)}</dd>"
        for name, words in (
            ("Why", r.why),
            ("In the price already?", r.priced),
            ("What speaks against it", r.against),
            ("Watch for", r.watch),
        )
        if words
    )
    strange = (
        f'<p class="note err">It wrote numbers it was not given: {esc(r.strange)}. Treat them as '
        "invented.</p>"
        if r.strange
        else ""
    )
    return (
        f'<p class="ollean {TONE[r.lean]}"><span aria-hidden="true">{ARROW[r.lean]}</span> '
        f"{esc(outlook.LEANS[r.lean])}</p>"
        f'<p class="chips">{chip(outlook.over_words(r.horizon))}'
        f"{chip(f'{r.confidence} confidence')}{chip('an opinion of an AI')}</p>"
        f'<dl class="olwhy">{rows}</dl>{strange}'
        f'<p class="meta">{esc(r.by)}, {esc(r.at[:10])}. Counted from the close of '
        f"{esc(r.start)}. {esc(outlook.result_words(r))}</p>"
    )


def ask_html(csrf: str, o: outlook.Outlook, why_not: str, sent: str, where: str) -> str:
    """The button, what it sends, or (as HTML) what is still missing."""
    off = " disabled" if why_not else ""
    told = (
        f'<p class="meta">{why_not}</p>'
        if why_not
        else (
            f'<details class="manage"><summary>Goes to {esc(where)}: the day, its news and the '
            "counts beside this card. Nothing about what you hold.</summary>"
            f"<pre>{esc(sent)}</pre></details>"
        )
    )
    return (
        '<p class="sub">Your AI reads the news of the day and says which way it leans, why, and '
        "what speaks against it. The first answer stands and is scored later.</p>"
        f'<form method="post" action="/next/{esc(o.symbol)}/ask">{csrf}'
        f"<button{off}>Ask the AI (1 request)</button></form>{told}"
    )


def score_html(s: outlook.Score) -> str:
    more = [
        f"{n} {words}"
        for n, words in ((s.running, "still running"), (s.unclear, "did not lean either way"))
        if n
    ]
    tail = f'<p class="meta">{esc("; ".join(more))}.</p>' if more else ""
    bar = ""
    if s.done:
        share = s.right / s.done * 100
        bar = (
            f'<p class="olscore" role="img" aria-label="{s.right} of {s.done} right, a coin gets '
            f'half"><i style="width:{share:.0f}%"></i></p>'
            '<p class="meta">The mark in the middle is what a coin gets.</p>'
        )
    return f'<p class="rverdict">{esc(outlook.score_words(s))}</p>{bar}{tail}'


def list_html(found: list[outlook.Reading], named: bool = True) -> str:
    """One line per reading; `named=False` on a stock's own page, where the name is known."""
    tones = {True: "ok", False: "bad", None: ""}
    rows = ""
    for r in found:
        state = (
            f"day {r.gone} of {r.horizon}"
            if r.move is None
            else {True: "right", False: "wrong", None: "no lean"}[r.right]
        )
        went = (
            "" if r.move is None else f"{_pct(r.move)}{f' beyond {r.market}' if r.market else ''}"
        )
        name = (
            f'<a class="tdmsym" href="/next/{esc(r.symbol)}">{avatar(r.symbol)}'
            f"<b>{esc(r.symbol)}</b></a>"
        )
        rows += (
            f"<li>{name if named else ''}"
            f'<span class="olsay"><span class="{TONE[r.lean]}">{ARROW[r.lean]} '
            f"{esc(outlook.LEANS[r.lean])}</span> {outlook.over_words(r.horizon)}"
            f'<small class="meta">{esc(r.start)} · {esc(r.why)}</small></span>'
            f'<span class="olend">{chip(state, tones[r.right])}<small>{esc(went)}</small></span></li>'
        )
    css = "ollist" if named else "ollist solo"
    return f'<ul class="{css}" aria-label="Earlier readings">{rows}</ul>' if rows else ""


def how_html() -> str:
    return (
        '<details class="manage"><summary>How this works</summary><ul>'
        "<li><b>Days like this.</b> Days on which the stock moved the same way at least half as "
        "far. What followed is counted from their close, and cases never overlap.</li>"
        "<li><b>Clear or not.</b> Random days are picked 2,000 times. A direction is called clear "
        "only if they show as much in at most 5 of 100 tries, after counting that three horizons "
        f"were looked at in both directions. {esc(outlook.FALSE_ALARMS)}</li>"
        "<li><b>The AI.</b> It gets the day's news and these counts, never what you hold or paid. "
        "Numbers it was not given are pointed out.</li>"
        "<li><b>The score.</b> One reading per stock and day, and the first answer stands. Asked "
        "after trading has opened again, it is counted from the next close, so it cannot be "
        "credited for a move it could already see. “No lean” is not scored. Readings of the same "
        "days move together, so treat the score as a rough one.</li>"
        f"</ul><p>{esc(outlook.NOTE)}</p></details>"
    )


def line_html(o: outlook.Outlook) -> str:
    """The short version for Today: the count in one sentence, and the AI's lean if you asked."""
    r = o.reading
    said = (
        f' <span class="chip">AI: {ARROW[r.lean]} {esc(outlook.LEANS[r.lean].lower())}, '
        f"{esc(r.confidence)} confidence</span>"
        if r
        else ""
    )
    link = "Read why" if r else "What could come next"
    return (
        f'<p class="olnext"><b>And now?</b> {esc(outlook.headline(o))}{said} '
        f'<a class="tdwhy" href="/next/{esc(o.symbol)}">{link}</a></p>'
    )
