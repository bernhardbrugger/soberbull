"""The daily questions: one card per stock, the score beside what luck gives, the history."""

from __future__ import annotations

import pandas as pd

from .. import daily
from ..daily import Call, Question
from .widgets import chip, esc, price_chart


def card(q: Question, csrf: str) -> str:
    sym = esc(q.symbol)
    head = f'<h3><a href="/s/{sym}">{sym}</a></h3>'
    if q.reason:
        body = f'<p class="muted">Not asked: {esc(q.reason)}.</p>'
    elif q.answered:
        body = (
            f"<p>You said <b>{esc(q.answered.upper())}</b> against the close of {esc(q.day)} "
            f"({q.close:,.2f}). It is settled by the next stored close and cannot be changed.</p>"
        )
    else:
        body = (
            f"<p>Close {q.close:,.2f} on {esc(q.day)}. Will it close <b>higher</b> on the next "
            "trading day?</p>"
            f'<form method="post" action="/daily/answer" class="updaterow">{csrf}'
            f'<input type="hidden" name="symbol" value="{sym}">'
            '<button name="answer" value="yes">Yes, higher</button>'
            '<button name="answer" value="no" class="ghost">No, not higher</button></form>'
        )
    return f'<div class="src" id="q-{sym}">{head}{body}</div>'


def score_html(s: daily.Score) -> str:
    lines = "".join(f"<li>{esc(t)}</li>" for t in daily.score_words(s))
    return f'<div class="lead-card"><ul class="lead">{lines}</ul></div>'


def result_chip(c: Call) -> str:
    if not c.settled:
        return chip("waiting")
    return chip("right", "ok") if c.hit else chip("wrong", "bad")


def history_html(calls: list[Call]) -> str:
    if not calls:
        return ""
    rows = ""
    for c in calls[:60]:
        move = f"{c.change * 100:+.1f}% on {esc(c.next_day)}" if c.change is not None else ""
        rows += (
            f'<tr><td>{esc(c.asked_day)}</td><td><a href="/s/{esc(c.symbol)}">{esc(c.symbol)}</a>'
            f'</td><td>{esc(c.answer.upper())}</td><td class="num-r">{c.close:,.2f}</td>'
            f"<td>{result_chip(c)}</td><td>{move}</td></tr>"
        )
    return (
        '<div class="tablewrap"><table class="wl"><tr><th>Asked against</th><th>Stock</th>'
        '<th>You said</th><th class="num-r">Close</th><th>Result</th><th>Next close</th></tr>'
        f"{rows}</table></div>"
    )


def chart_html(sym: str, close: pd.Series | None, calls: list[Call]) -> str:
    """The closes of one stock with a mark on every day you answered: green right, red wrong,
    grey still waiting."""
    mine = [c for c in calls if c.symbol == sym]
    if close is None or not mine:
        return ""
    marks = [
        (
            pd.Timestamp(c.asked_day),
            "guess-open" if not c.settled else ("guess-hit" if c.hit else "guess-miss"),
            f"{c.answer.upper()} against {c.close:,.2f}",
        )
        for c in mine
    ]
    first = min(pd.Timestamp(c.asked_day) for c in mine)
    shown = int(close.index.searchsorted(first))  # zoom in on the time you have answered in
    days = min(max(len(close) - shown + 10, 30), 250)
    chart = price_chart(close, marks=marks, days=days, label=f"{sym} closing prices")
    key = (
        '<p class="sub">Marks: <span style="color:var(--ok)">green</span> your answer was right, '
        '<span style="color:var(--bad)">red</span> wrong, grey still waiting.</p>'
    )
    return f"<h2>{esc(sym)} with your answers</h2>{chart}{key}"


def teaser(qs: list[Question], s: daily.Score) -> str:
    """One quiet line on the Portfolio page: how many questions wait, and the score so far."""
    open_n = sum(q.open for q in qs)
    if not qs:
        return ""
    state = f"{open_n} open" if open_n else "all answered for now"
    score = f" · {s.hits} of {s.settled} right so far" if s.settled else ""
    return f'<p class="sub">Daily questions: {state}{score}. <a href="/daily">Answer them</a></p>'
