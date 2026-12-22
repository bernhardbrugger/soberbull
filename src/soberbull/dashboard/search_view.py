"""The search page as HTML: the box, then the matches of your own symbols, of the US list and of
the worldwide lookup, each with the one next step that fits (open, analyse, add)."""

from __future__ import annotations

import math
from collections.abc import Callable

from .. import fx
from ..search import Hit
from .widgets import chip, esc

EXAMPLES = ("Siemens", "Micron", "SAP", "NVDA", "bitcoin")
WORLD_LIMIT = (
    "Worldwide search is one Alpha Vantage request from your daily budget; "
    "the answer is kept for a week."
)


def carry_of(get: Callable[[str], str | None]) -> dict[str, str]:
    """The position numbers an import hands to the search (shares, price paid, currency).
    Anything that is not a plain positive number or a known currency is dropped, so a made-up
    link cannot put odd text into the profile."""
    out: dict[str, str] = {}
    for key in ("shares", "cost"):
        raw = str(get(key) or "").strip().replace(",", ".")
        try:
            value = float(raw)
        except ValueError:
            continue
        if math.isfinite(value) and value > 0:
            out[key] = format(value, ".10g")
    if "shares" not in out:
        return {}  # a price without shares is no position
    cur = str(get("currency") or "").strip().upper()
    if cur in fx.CHOICES:
        out["currency"] = cur
    return out


def carry_fields(carry: dict[str, str]) -> str:
    """The carried numbers as hidden fields, so they survive a new search and the add button."""
    return "".join(f'<input type="hidden" name="{k}" value="{esc(v)}">' for k, v in carry.items())


def carry_note(carry: dict[str, str]) -> str:
    if not carry:
        return ""
    bits = [f"{carry['shares']} shares"]
    if "cost" in carry:
        bits.append(f"bought at {carry['cost']}")
    if "currency" in carry:
        bits.append(f"quoted in {carry['currency']}")
    return (
        '<div class="note" role="status"><b>From your import:</b> '
        f"{esc(', '.join(bits))}. Pressing Add on the matching result also adds this position."
        "</div>"
    )


def search_box(query: str = "", carry: dict[str, str] | None = None) -> str:
    return (
        '<form method="get" action="/search" role="search" class="bigsearch">'
        f"{carry_fields(carry or {})}"
        '<label for="q">Company name or ticker</label>'
        f'<input id="q" name="q" type="search" value="{esc(query)}" maxlength="60" required '
        'placeholder="Siemens, Micron, SAP, NVDA" autocomplete="off">'
        "<button>Search</button></form>"
    )


def _actions(hit: Hit, csrf: str, in_profile: bool, carry: dict[str, str]) -> str:
    sym = esc(hit.symbol)
    if in_profile:
        return (
            f'<a class="button ghost" href="/s/{sym}">Open</a>'
            f'<a class="button" href="/analyze/{sym}">Analyze</a>'
        )
    return (
        f'<form method="post" action="/portfolio/add" class="inline">{csrf}'
        f'<input type="hidden" name="symbol" value="{sym}">'
        '<input type="hidden" name="watchlist" value="portfolio">'
        '<input type="hidden" name="fetch" value="1">'
        f"{carry_fields(carry)}"
        f'<button aria-label="Add {sym} to your profile and fetch its data">Add and fetch</button>'
        "</form>"
    )


def _row(hit: Hit, csrf: str, in_profile: bool, carry: dict[str, str]) -> str:
    bits = []
    if hit.mine:
        bits.append(chip(hit.note, "ok"))
    for text in (hit.kind, hit.region, hit.currency):
        if text:
            bits.append(chip(text, ""))
    name = f'<span class="nm">{esc(hit.name)}</span>' if hit.name else ""
    return (
        f'<li class="hit"><div class="who"><b>{esc(hit.symbol)}</b>{name}{"".join(bits)}</div>'
        f'<div class="acts">{_actions(hit, csrf, in_profile, carry)}</div></li>'
    )


def section(
    title: str,
    hits: list[Hit],
    csrf: str,
    own: set[str],
    hint: str = "",
    carry: dict[str, str] | None = None,
) -> str:
    if not hits:
        return ""
    rows = "".join(_row(h, csrf, h.symbol in own, carry or {}) for h in hits)
    return (
        f'<h2>{esc(title)} <span class="count">{len(hits)}</span></h2>'
        f'<ul class="hits">{rows}</ul>{hint}'
    )


def empty_state(query: str = "") -> str:
    """No search yet, or nothing found: what to type and where else to look."""
    if query:
        return (
            f'<p class="sub">Nothing among your own symbols or the US list fits '
            f"<b>{esc(query)}</b>. A company outside the US is found by the worldwide search "
            "below, or add its ticker directly on the "
            '<a href="/portfolio">Portfolio</a> page.</p>'
        )
    examples = ", ".join(f"<i>{esc(e)}</i>" for e in EXAMPLES)
    return (
        '<p class="sub">Type part of a company\'s name or its ticker: for example '
        f"{examples}. You see your own symbols first, then US-listed companies from the SEC "
        "list (free), and on request matches from all over the world.</p>"
    )


def world_form(
    csrf: str, query: str, state: str, why: str = "", carry: dict[str, str] | None = None
) -> str:
    """The button for the worldwide search. `state`: ready, cached, or off; `why` is our own
    text (it may hold a link) saying why it is off."""
    if state == "cached":
        return ""
    off = "" if state == "ready" else " disabled"
    return (
        f'<form method="post" action="/search/world" class="worldform">{csrf}'
        f'<input type="hidden" name="q" value="{esc(query)}">{carry_fields(carry or {})}'
        f'<button class="ghost"{off}>Search worldwide (1 request)</button></form>'
        f'<p class="meta">{esc(WORLD_LIMIT) if state == "ready" else why}</p>'
    )


def currency_note(hits: list[Hit]) -> str:
    foreign = sorted({h.currency for h in hits if h.currency and h.currency != "USD"})
    if not foreign:
        return ""
    return (
        '<p class="meta">Some are quoted in '
        f"{esc(', '.join(foreign))}. soberbull shows prices as the source quotes them and does "
        "not convert between currencies yet.</p>"
    )
