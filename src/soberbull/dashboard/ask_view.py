"""Ask your desk as a page: the box, the answer card and the questions that can be asked."""

from __future__ import annotations

from urllib.parse import quote_plus

from .. import ask
from .widgets import esc


def box(question: str) -> str:
    return (
        '<form method="get" action="/ask" class="f askbox" role="search">'
        '<label class="grow">Your question<input type="search" name="q" '
        f'maxlength="{ask.MAX_QUESTION}" value="{esc(question)}" autocomplete="off" '
        'placeholder="What changed since yesterday?"></label><button>Ask</button></form>'
    )


def examples(own: list[str]) -> str:
    items = "".join(
        f'<li><a href="/ask?q={quote_plus(q)}">{esc(q)}</a></li>' for q in ask.examples(own)
    )
    return f'<h2>Things to ask</h2><ul class="list">{items}</ul>'


def answer_html(ans: ask.Answer) -> str:
    lines = "".join(f"<li>{esc(x)}</li>" for x in ans.lines)
    links = "".join(
        f'<a class="button ghost" href="{esc(href)}">{esc(label)}</a>' for label, href in ans.links
    )
    source = f'<p class="meta">From: {esc(ans.source)}</p>' if ans.source else ""
    return (
        f'<div class="lead-card" role="region" aria-label="Answer"><h2>{esc(ans.title)}</h2>'
        f'<ul class="mv-short">{lines}</ul>{source}'
        f'<p class="updaterow">{links}</p></div>'
        '<p class="meta">A description of the past from stored data: no request, no AI, '
        "not a forecast and not advice.</p>"
    )
