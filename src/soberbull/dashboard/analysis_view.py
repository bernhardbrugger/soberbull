"""The parts of the analysis page: what would be sent, the AI's reading, the follow-up chat.

The model's text is third-party text: it is escaped first and only then given the little
structure it may have (headings, bullets, bold), so it can never carry markup or a link. Every
reading is labelled as written by an AI on a date, against a close, and never as soberbull's own.
"""

from __future__ import annotations

import re

from ..ai.analysis import Dossier
from ..ai.needs import Need
from ..ai.needs import summary as needs_summary
from ..ai.providers import Config
from ..readable import signed
from .widgets import chip, esc

_BOLD = re.compile(r"\*\*(.+?)\*\*")
KIND = {"constructive": "ok", "neutral": "", "cautious": "exp"}


def markdown(text: str) -> str:
    """`##` headings, `-` bullets, paragraphs and **bold**, from escaped text only."""
    out: list[str] = []
    bullets: list[str] = []

    def flush() -> None:
        if bullets:
            out.append('<ul class="list">' + "".join(f"<li>{b}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    def inline(s: str) -> str:
        return _BOLD.sub(r"<b>\1</b>", esc(s))

    para: list[str] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.startswith(("- ", "* ")):
            if para:
                out.append(f"<p>{inline(' '.join(para))}</p>")
                para.clear()
            bullets.append(inline(line[2:]))
            continue
        flush()
        if line.startswith("#"):
            if para:
                out.append(f"<p>{inline(' '.join(para))}</p>")
                para.clear()
            out.append(f"<h3>{inline(line.lstrip('#').strip())}</h3>")
        elif line:
            para.append(line)
        elif para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
    flush()
    if para:
        out.append(f"<p>{inline(' '.join(para))}</p>")
    return "".join(out)


def stance_chips(row: dict) -> str:
    parts = []
    for key, label in (("short", "Short term"), ("medium", "Medium term")):
        word = str(row.get(key) or "")
        parts.append(
            chip(f"{label}: {word}" if word else f"{label}: not stated", KIND.get(word, ""))
        )
    if row.get("confidence"):
        parts.append(chip(f"Confidence: {row['confidence']}"))
    return f'<p class="chips">{"".join(parts)}</p>'


def dossier_box(dossier: Dossier, cfg: Config | None) -> str:
    """The exact text a request would carry, with its gaps named first."""
    dest = (
        "stays on this machine"
        if cfg and cfg.local
        else f"would be sent to {esc(cfg.preset.name) if cfg else 'the provider you choose'}"
    )
    gaps = (
        '<p class="meta">Gaps the analysis will have to say out loud:</p><ul class="list">'
        + "".join(f"<li>{esc(g)}</li>" for g in dossier.gaps)
        + "</ul>"
        if dossier.gaps
        else ""
    )
    return (
        f'<details class="src"><summary><b>Read the exact text ({dossier.tokens:,} tokens, '
        f"{len(dossier.sections)} sections)</b></summary>"
        f'<p class="sub">This exact text {dest}, with a fixed instruction that asks for scenarios '
        "and a tendency. Your theses, weights and share counts are not in it. No key and no "
        f"file path is.</p><pre>{esc(dossier.text)}</pre></details>{gaps}"
    )


def since_line(row: dict, last_close: float | None, last_day: str | None) -> str:
    """How the price moved since the analysis was written: the start of its track record."""
    if not row.get("price"):
        return f"Written on {esc(row['at'][:10])}; no price was stored with it."
    base = f"Written on {esc(row['at'][:10])} against a close of {row['price']:,.2f}"
    base += f" ({esc(row['price_day'])})." if row.get("price_day") else "."
    if last_close and last_day and last_day > (row.get("price_day") or ""):
        move = last_close / row["price"] - 1
        base += f" The last stored close is {last_close:,.2f} ({signed(move * 100, 1)}%, {esc(last_day)})."
    return base


def reading(row: dict, last_close: float | None, last_day: str | None) -> str:
    """One stored analysis, labelled as the AI's."""
    return (
        '<div class="msg ai analysis-text">'
        f"<b>AI reading ({esc(row['provider'])}, {esc(row['model'])})</b>"
        '<span class="meta"> · an opinion written by an AI from the dossier above, not a '
        "signal, not advice and not checked by soberbull</span>"
        f"{stance_chips(row)}{markdown(row['text'])}"
        f'<p class="meta">{since_line(row, last_close, last_day)}</p></div>'
    )


def earlier(symbol: str, rows: list[dict], current: int) -> str:
    """Earlier readings of the symbol, one line each."""
    if len(rows) < 2:
        return ""
    items = ""
    for r in rows:
        mark = " (shown)" if r["id"] == current else ""
        close = f", close {r['price']:,.2f}" if r.get("price") else ""
        items += (
            f'<li><a href="/analyze/{esc(symbol)}?id={r["id"]}">{esc(r["at"][:10])}</a>: '
            f"short {esc(r.get('short') or '?')}, medium {esc(r.get('medium') or '?')}"
            f"{close}{mark}</li>"
        )
    return f'<h2>Earlier readings</h2><ul class="list">{items}</ul>'


def follow_chat(
    csrf: str, symbol: str, analysis_id: int, messages: list[dict], can_ask: bool
) -> str:
    """The questions asked about this reading, and the box for the next one."""
    out = ""
    for m in messages:
        if m["role"] == "user":
            out += f'<div class="msg you"><b>You</b><p>{esc(m["text"])}</p></div>'
        else:
            who = f"AI ({esc(m.get('provider') or '')}, {esc(m.get('model') or '')})"
            out += (
                f'<div class="msg ai"><b>{who}</b><span class="meta"> · written by an AI</span>'
                f"{markdown(m['text'])}</div>"
            )
    form = (
        f'<form method="post" action="/analyze/{esc(symbol)}/ask" class="askform wide">{csrf}'
        f'<input type="hidden" name="id" value="{analysis_id}">'
        '<label class="wide">Ask about this reading<textarea name="q" required maxlength="1500" '
        'placeholder="What would change your view on the medium term?"></textarea></label>'
        f"<button{'' if can_ask else ' disabled'}>Ask</button></form>"
    )
    return f'<h2>Questions about it</h2><div class="chat">{out}</div>{form}'


def notes_line(on: bool, cfg: Config | None) -> str:
    """Whether your own basket notes are in the dossier below, and where that is changed."""
    change = '<a href="/assistant#provider">Change this on the Assistant page</a>.'
    if not on:
        return (
            '<p class="meta">Your basket notes are not part of the dossier and are never sent. '
            f"{change}</p>"
        )
    where = "stay on this machine" if cfg and cfg.local else "are sent to the provider with it"
    return (
        '<p class="meta"><b>Your newest basket notes are part of the dossier</b> (the section '
        f"below) and {where}. {change}</p>"
    )


def needs_box(needs: list[Need]) -> str:
    """The checklist: a mark, the step, and the one place to do it. Left out when all is done."""
    if all(n.done for n in needs):
        return ""
    items = ""
    for n in needs:
        mark = "✓" if n.done else "○"
        tag = "" if n.required else " " + chip("optional")
        act = ""
        if not n.done:
            act = (
                f' <a href="{esc(n.href)}">{esc(n.how)}</a>'
                if n.href
                else f' <span class="muted">{esc(n.how)}</span>'
            )
        items += (
            f'<li class="{"done" if n.done else "todo"}"><span class="mark" aria-hidden="true">'
            f'{mark}</span><span class="what"><span class="sr-only">'
            f"{'Done' if n.done else 'Missing'}: </span>{esc(n.label)}{tag}{act}</span></li>"
        )
    return (
        f'<div class="src" id="needs"><b>{esc(needs_summary(needs))}</b>'
        f'<ul class="needs">{items}</ul></div>'
    )
