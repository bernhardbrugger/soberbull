"""The Hypotheses page as HTML: a guess as one card with every case drawn as a bar, the form to
write one down, and what the AI proposed. Words written by you or by an AI go through `esc`."""

from __future__ import annotations

import json

from .. import hypotheses as hypo
from ..ai.hypotheses import Draft
from ..analytics import hypothesis as hyp
from .widgets import avatar, chip, esc

SHOWN = 80  # cases drawn, the newest ones
TONE = {"held": "ok"}
EXPECT = (("better", "It does better than usual"), ("worse", "It does worse than usual"))
AGAINST = (("usual", "Its own usual move"), ("market", "The same, minus the market"))


def _day(iso: str) -> str:
    return iso[:10]


def chart_html(j: hypo.Judged) -> str:
    """One bar per case: up when it did better than usual, down when worse, in the accent colour
    when it went as expected. A dashed line marks the day the guess was written."""
    r = j.result
    cases = r.cases[-SHOWN:] if r else []
    if not cases or r is None:
        return ""
    w, h, pad = 480, 130, 6
    old = sum(not c.since for c in cases)
    slots = len(cases) + 1.5  # room for the line, also when nothing came after it yet
    step = min(w / slots, 34.0)
    left = (w - step * slots) / 2
    top = max(max(c.beyond for c in cases), 0.0)
    low = min(min(c.beyond for c in cases), 0.0)
    span = (top - low) or 1.0

    def y(v: float) -> float:
        return pad + (h - 2 * pad) * (top - v) / span

    sign = 1 if j.guess.expect == "better" else -1
    bars = ""
    for k, c in enumerate(cases):
        x = left + step * (k + (1.5 if c.since else 0))
        a, b = y(max(c.beyond, 0.0)), y(min(c.beyond, 0.0))
        css = ("yes" if c.beyond * sign > 0 else "no") + (" new" if c.since else "")
        bars += (
            f'<rect class="{css}" x="{x + step * 0.14:.1f}" y="{a:.1f}" rx="2" '
            f'width="{step * 0.72:.1f}" height="{max(b - a, 1.5):.1f}">'
            f"<title>{esc(c.day)}: {hypo.pct(c.move)}, {hypo.pct(c.beyond)} against usual"
            "</title></rect>"
        )
    at = left + step * (old + 0.75)
    went = sum(c.beyond * sign > 0 for c in cases)
    label = f"{len(cases)} cases, {went} went as expected, {len(cases) - old} since it was written"
    return (
        f'<svg class="hychart" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">'
        f'<line x1="0" x2="{w}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>{bars}'
        f'<line class="mark" x1="{at:.1f}" x2="{at:.1f}" y1="0" y2="{h}"/></svg>'
        '<p class="hykey"><span class="yes">went as expected</span><span class="no">did not</span>'
        '<span class="mark">the day you wrote it</span></p>'
    )


def _part(title: str, verdict: str, words: str, tone: str) -> str:
    return (
        f'<div><p class="meta">{esc(title)}</p>{chip(verdict, tone)}'
        f'<p class="tdfacts">{esc(words)}</p></div>'
    )


def card_html(j: hypo.Judged, csrf: str) -> str:
    r, g = j.result, j.guess
    tag = hypo.AUTHORS.get(j.author, "")
    head = (
        f'<div class="idhead">{avatar(g.symbol)}<h2><a href="/s/{esc(g.symbol)}">{esc(g.symbol)}'
        f"</a><small>Guess #{j.id}, written {esc(_day(j.created))}</small></h2>"
        f"{chip(tag) if tag else ''}</div>"
    )
    words = f"<blockquote>{esc(j.words)}</blockquote>" if j.words else ""
    if r is None:
        body = f'<p class="tdfacts">{esc(hypo.past_words(j))}</p>'
    else:
        body = chart_html(j) + '<div class="hyparts">'
        body += _part("Before you wrote it", hypo.PAST[r.past.verdict], hypo.past_words(j),
                      TONE.get(r.past.verdict, ""))  # fmt: skip
        since = hypo.since_words(j)
        if since:
            body += _part("Since then: the real test", hypo.SINCE[r.since.verdict], since,
                          TONE.get(r.since.verdict, ""))  # fmt: skip
        body += "</div>"
    return (
        f'<article class="tdcell idea" id="g-{j.id}">{head}'
        f'<p class="hysay">{esc(g.sentence)}</p>{words}{body}'
        f'<form method="post" action="/hypotheses/away">{csrf}'
        f'<input type="hidden" name="id" value="{j.id}">'
        f'<button class="ghost" aria-label="Put guess {j.id} away">Put away</button></form>'
        "</article>"
    )


def _options(items, chosen: str) -> str:
    return "".join(
        f'<option value="{esc(v)}"{" selected" if v == chosen else ""}>{esc(t)}</option>'
        for v, t in items
    )


def _menu(k: hyp.Kind) -> str:
    usual = [f"{n} {v.default:g}" for n, v in (("X", k.x), ("N", k.n)) if v]
    return f"{k.menu} ({', '.join(usual)})" if usual else k.menu


def form_html(csrf: str, symbols: list[str], values: dict[str, str]) -> str:
    """The guess in its fixed form. The numbers a kind does not take are hidden by CSS alone."""
    v = {"symbol": "", "kind": "fall", "x": "", "n": "", "expect": "better", "horizon": "5",
         "against": "usual", "words": "", "author": "you", **values}  # fmt: skip
    kinds = [(k.id, _menu(k)) for k in hyp.KINDS.values()]
    return (
        f'<form method="post" action="/hypotheses/test" class="hyform">{csrf}'
        f'<input type="hidden" name="words" value="{esc(v["words"])}">'
        f'<input type="hidden" name="author" value="{esc(v["author"])}">'
        f'<label>Stock<select name="symbol">{_options([(s, s) for s in symbols], v["symbol"])}'
        "</select></label>"
        f'<label class="w3">When this happens<select name="kind">{_options(kinds, v["kind"])}'
        "</select></label>"
        f'<label class="fx">X<input name="x" inputmode="decimal" maxlength="8" '
        f'placeholder="as listed" value="{esc(v["x"])}"></label>'
        f'<label class="fn">N<input name="n" inputmode="numeric" maxlength="4" '
        f'placeholder="as listed" value="{esc(v["n"])}"></label>'
        f'<label class="w2">What you expect<select name="expect">{_options(EXPECT, v["expect"])}'
        "</select></label>"
        f'<label>Trading days after<input name="horizon" type="number" min="1" '
        f'max="{hyp.MAX_HORIZON}" required value="{esc(v["horizon"])}"></label>'
        f'<label class="w3">Compared with<select name="against">{_options(AGAINST, v["against"])}'
        "</select></label>"
        "<button>Test it</button></form>"
    )


def values_of(d: Draft, words: str) -> dict[str, str]:
    g = d.guess
    return {
        "symbol": g.symbol, "kind": g.kind, "x": "" if g.x is None else f"{g.x:g}",
        "n": "" if g.n is None else str(g.n), "expect": g.expect, "horizon": str(g.horizon),
        "against": g.against, "words": words, "author": "ai",
    }  # fmt: skip


def pack(d: Draft) -> str:
    """A proposal as one form value; it is checked again when it comes back."""
    return json.dumps(values_of(d, d.words) | {"author": "idea"}, ensure_ascii=False)


def suggestions_html(csrf: str, drafts: list[Draft]) -> str:
    rows = "".join(
        f'<li><label class="check"><input type="checkbox" name="pick" value="{esc(pack(d))}" '
        f"checked><span><b>{esc(d.guess.sentence)}</b><small>{esc(d.words)}</small></span>"
        "</label></li>"
        for d in drafts
    )
    return (
        '<section class="tdcell hyideas" id="ideas"><h2>The AI proposes</h2>'
        '<p class="sub">It has seen no result. Untick what you do not find worth asking: every '
        "guess you test makes it harder for the others on the same stock.</p>"
        f'<form method="post" action="/hypotheses/test">{csrf}<ul>{rows}</ul>'
        "<button>Test the ticked ones</button></form></section>"
    )


def ai_html(csrf: str, why_not: str, sent: str, where: str, words: str) -> str:
    """Your own words, and the button for ideas. `why_not` is HTML: what is missing, if anything."""
    off = " disabled" if why_not else ""
    told = (
        f'<p class="meta">{why_not}</p>'
        if why_not
        else (
            f'<details class="manage"><summary>Goes to {esc(where)}: your sentence, your symbols '
            "and how much data is stored. No price, position or result.</summary>"
            f"<pre>{esc(sent)}</pre></details>"
        )
    )
    return (
        f'<form method="post" action="/hypotheses/draft" class="askform">{csrf}'
        '<label>In your own words<textarea name="words" rows="3" required '
        f'maxlength="{hypo.MAX_WORDS}" placeholder="For example: after three red days in a row '
        f'it usually bounces back within a week"{off}>{esc(words)}</textarea></label>'
        f"<button{off}>Turn it into a test</button></form>"
        f'<form method="post" action="/hypotheses/suggest" class="hyask">{csrf}'
        f'<button class="ghost"{off}>Suggest three guesses</button>'
        f'<button class="ghost" name="run" value="1"{off}>Suggest and test them</button></form>'
        f"{told}"
    )


def how_html() -> str:
    return (
        '<details class="manage"><summary>How a guess is tested</summary><ul>'
        "<li><b>Case.</b> A case starts at the close of the day it happened and ends the chosen "
        "number of trading days later. Cases never overlap.</li>"
        "<li><b>Usual.</b> Their average is compared with the average move over as many days from "
        "any day in the same period.</li>"
        "<li><b>Luck.</b> The same number of random days is picked 2,000 times. “Held up” needs "
        "random days to show as much in at most 5 of 100 tries, after multiplying by the number of "
        "guesses you tried on this stock, and the expected direction in both halves.</li>"
        "<li><b>Since then.</b> The past is where a guess comes from, so it fits easily. Days "
        f"after it was written were seen by nobody. {hyp.MIN_CASES} finished cases are needed to "
        "judge.</li>"
        f"</ul><p>{esc(hypo.FALSE_ALARMS)} {esc(hypo.NOTE)}</p></details>"
    )
