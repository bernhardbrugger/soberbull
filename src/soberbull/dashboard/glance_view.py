"""The overview's top: a verdict per symbol, what is coming up, and the context as small cards.

Cards, not sentences: each says one thing (look, check, fine) with its reason beneath, so the
answer to "where do I have to look?" is visible without reading. Colour is never the only signal:
every verdict is also a word. Everything describes the past or names a date; nothing forecasts.
"""

from __future__ import annotations

import re
from datetime import date

from .. import glance, readable
from ..readable import signed
from .widgets import avatar, chip, esc, spark

STATUS = {"look": "Look", "check": "Glance", "fine": "Fine"}
SHOW_MAX = 8  # cards before the rest are folded into one line
REASONS_MAX = 3
AHEAD_MAX = 5  # dates in the list


def _move(ret1: float | None) -> str:
    if ret1 is None:
        return ""
    kind = "pos" if ret1 > 0 else "neg" if ret1 < 0 else ""
    return f'<span class="{kind}">{f"{signed(ret1 * 100, 1)}%".replace("-", "−")}</span>'


def card(g: glance.Glance) -> str:
    reasons = g.reasons[:REASONS_MAX]
    items = "".join(f"<li>{esc(r)}</li>" for r in reasons)
    if len(g.reasons) > REASONS_MAX:
        items += f'<li class="meta">and {len(g.reasons) - REASONS_MAX} more</li>'
    if not items:
        items = '<li class="meta">Nothing unusual today.</li>'
    why = (
        f'<a class="gwhy" href="/explore?symbol={esc(g.symbol)}&amp;run=1#result">Why did it move?</a>'
        if g.why
        else ""
    )
    price = f"{g.close:,.2f}" if g.close is not None else ""
    five = (
        f'<small class="meta">5 days {f"{signed(g.ret5 * 100, 1)}%".replace("-", "−")}</small>'
        if g.ret5 is not None
        else ""
    )
    return (
        f'<div class="gcard {g.status}"><div class="ghead">'
        f'<a class="tdmsym" href="/s/{esc(g.symbol)}">{avatar(g.symbol)}<b>{esc(g.symbol)}</b></a>'
        f'<span class="gpill {g.status}">{STATUS[g.status]}</span></div>'
        f'<div class="gnum"><b>{esc(price)}</b> {_move(g.ret1)}{five}</div>'
        f"{spark(g.spark, g.symbol)}"
        f'<ul class="greasons">{items}</ul>{why}</div>'
    )


def glance_html(items: list[glance.Glance]) -> str:
    """The watchlist as cards, the ones that need a look first."""
    if not items:
        return ""
    shown = [g for g in items if g.status != "fine"]
    fine = [g for g in items if g.status == "fine"]
    room = max(0, SHOW_MAX - len(shown))
    shown += fine[:room]
    folded = fine[room:]
    out = (
        "<h2>Your stocks</h2>"
        f'<p class="sub">{esc(glance.sentence(items))}</p>'
        f'<div class="glance">{"".join(card(g) for g in shown)}</div>'
    )
    if folded:
        names = ", ".join(g.symbol for g in folded)
        out += f'<p class="meta">{len(folded)} more look ordinary: {esc(names)}.</p>'
    return out


def coming_up_html(
    items: list[glance.Ahead], today: date, watch: list[glance.Watch] | None = None
) -> str:
    """What is ahead: your review dates, estimated results dates, the next collection, and the
    tripwires the price is closest to."""
    head = "<h2>Coming up</h2>"
    near = ""
    if watch:
        rows = "".join(f"<li>{esc(w.text)}</li>" for w in watch)
        near = (
            f'<h3>Closest to a tripwire</h3><ul class="list">{rows}</ul>'
            '<p class="meta">Measured from the last close to the line you wrote. Not a forecast '
            "that it gets there.</p>"
        )
    if not items and near:
        return head + near
    if not items:
        return (
            head + '<p class="sub">Nothing dated in the next two months. Give a thesis a review '
            "date in the Journal, and quarterly results appear here once a company's earlier "
            "reports are collected.</p>"
        )
    rows = ""
    for a in items[:AHEAD_MAX]:
        est = chip("estimate") if a.estimated else ""
        text = f'<a href="{esc(a.link)}">{esc(a.text)}</a>' if a.link else esc(a.text)
        rows += (
            f'<li class="tdahead"><span class="tdwhen">{esc(glance.when_words(a.when, today))}'
            f"<small>{a.when:%a} {a.when.day} {a.when:%b}</small></span>"
            f"<span>{text}</span>{est}</li>"
        )
    return (
        f'{head}<ul class="list ahead">{rows}</ul>{near}'
        '<p class="meta">An estimate comes from a company\'s own earlier reports; it is not an '
        "announced date.</p>"
    )


def context_cards(
    macro: list[dict], lines: dict[str, list[float]] | None = None, grouped: bool = True
) -> str:
    """Rates, positioning, mood and odds as small cards: label, value, change, one reading, and
    the last stored values as a line when `lines` (series id -> values) has them. Under a
    heading per group, or (`grouped` off) as one block without gaps, in the same order."""
    lines = lines or {}
    out = ""
    for group in readable.GROUP_ORDER:
        rows = [m for m in macro if m.get("group") == group]
        if not rows:
            continue
        cards = ""
        for m in rows:
            label = esc(m["label"])
            if m.get("meaning"):
                label = (
                    f'<span class="term" tabindex="0" data-tip="{esc(m["meaning"])}">{label}</span>'
                )
            change = m.get("change_short") or ""
            arrow = ""
            step = glance._sign(m.get("change_text"))
            if change and step is not None:
                arrow = "▲ " if step > 0 else "▼ " if step < 0 else "• "
            note = glance.verdict(m)
            reading = chip(note[0], note[1]) if note else ""
            cards += (
                f'<div class="ctxcard"><div class="clabel">{label}</div>'
                f'<div class="cval">{esc(m["display"])}</div>'
                f'<div class="cchg">{arrow}{esc(change)}</div>{reading}'
                f"{spark(lines.get(m.get('series', ''), []), m['label'], neutral=True)}</div>"
            )
        out += (
            f'<p class="grp">{esc(group)}</p><div class="ctxgrid">{cards}</div>'
            if grouped
            else cards
        )
    if out and not grouped:
        out = f'<div class="ctxgrid">{out}</div>'
    if out:
        out += '<p class="meta">Change is against the previous reading.</p>'
    return out


# ── what changed: a card per symbol, a row per thing ───────────────────────────────────────

KIND_LABEL = {
    "tripwire": "Tripwire",
    "review": "Review",
    "insider": "Insiders",
    "move": "Price",
    "filing": "Filing",
    "unusual": "Unusual",
    "attention": "Chatter",
}
_ZNOTE = re.compile(r"\s*\((?:z = [^)]*)\)")
_TRIP = re.compile(r"tripwire of your thesis #(\d+) fired: (.*)", re.S)
_REVIEW = re.compile(r"your review of thesis #(\d+) was due on (\S+)")
_FILED = re.compile(r"filed(?: (\S+))? on (\S+): (.*)", re.S)


def _strip(sym: str, text: str) -> str:
    for prefix in (f"{sym}: ", f"{sym} "):
        if text.startswith(prefix):
            return text[len(prefix) :]
    return text


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def describe(item: dict) -> dict:
    """One digest item as a row: a title, a detail, a tooltip for the technical part and the
    links that help (the journal, "Why did it move?")."""
    sym, text, kind = item["symbol"], item["text"], item.get("kind", "")
    body = _strip(sym, text)
    row: dict = {"kind": kind, "title": _cap(_strip(sym, item["short"])), "detail": body,
                 "tip": "", "links": []}  # fmt: skip
    if kind == "tripwire" and (m := _TRIP.search(body)):
        row.update(title="Your tripwire fired", detail=f"{_cap(m.group(2))} (thesis #{m.group(1)})")
        row["links"] = [("Open the journal", "/journal")]
    elif kind == "review" and (m := _REVIEW.search(body)):
        row.update(title="Thesis review is due", detail=f"Due {m.group(2)} (thesis #{m.group(1)})")
        row["links"] = [("Open the journal", "/journal")]
    elif kind == "move":
        row["tip"] = (_ZNOTE.search(body) or [""])[0].strip(" ()")
        detail = re.sub(r"^(?:rose|fell) [\d.]+%\s*", "", _ZNOTE.sub("", body)).rstrip(".")
        row["detail"] = _cap(detail) + "."
    elif kind == "filing" and (m := _FILED.search(body)):
        form, day, plain = m.group(1) or "", m.group(2), m.group(3)
        row.update(title=_cap(plain.rstrip(".")), detail=f"{form + ' ' if form else ''}filed {day}")
    elif kind == "attention":
        row["title"] = "Talked about on Reddit"
    elif kind == "insider":
        row["title"] = (
            "Insider purchase"
            if "bought" in body or "purchase" in body
            else "Insider sale"
            if "sold" in body or "sale" in body
            else "Insider reports"
        )
    row["detail"] = row["detail"].replace("day(s)", "days")
    return row


def _row_html(item: dict, why: bool) -> str:
    r = describe(item)
    label = KIND_LABEL.get(r["kind"], "Note")
    tip = f' title="{esc(r["tip"])}"' if r["tip"] else ""
    links = list(r["links"])
    if why and item.get("why"):
        links.append(("Why did it move?", f"/explore?symbol={item['symbol']}&amp;run=1#result"))
    acts = "".join(f'<a href="{esc(h)}">{esc(t)}</a>' for t, h in links)
    return (
        f'<li class="crow {esc(item["tier"])}"><span class="ckind">{esc(label)}</span>'
        f'<div class="cbody"><div class="ctitle">{esc(r["title"])}</div>'
        f'<div class="cdetail"{tip}>{esc(r["detail"])}</div></div>'
        f'<div class="cact">{acts}</div></li>'
    )


def _rows(digest, sym: str) -> str:
    """What is worth knowing about one symbol, the things that need a look first."""
    mine = sorted(
        (i for i in digest.items if i["symbol"] == sym and i["tier"] != "routine"),
        key=lambda i: i["tier"] != "attention",
    )
    rows = "".join(_row_html(i, True) for i in mine)
    for line in digest.checks.get(sym, []):
        rows += (
            '<li class="crow info"><span class="ckind">Unusual</span><div class="cbody">'
            '<div class="ctitle">Unusual against its own history</div>'
            f'<div class="cdetail">{esc(line)}</div></div><div class="cact"></div></li>'
        )
    return rows


def _routine_html(routine: list[dict]) -> str:
    if not routine:
        return ""
    items = "".join(f"<li>{esc(i['text'])}</li>" for i in routine)
    return (
        f'<details class="src"><summary>Routine, set aside ({len(routine)})</summary>'
        f'<ul class="list">{items}</ul></details>'
    )


def symbol_changes_html(digest, sym: str) -> str:
    """What changed for one symbol: a row for each thing, or that there is nothing."""
    rows = _rows(digest, sym)
    body = (
        f'<ul class="crows">{rows}</ul>'
        if rows
        else '<p class="sub">Nothing new needs your attention.</p>'
    )
    return body + _routine_html(digest.tier("routine"))


def changes_html(digest, glances: list[glance.Glance]) -> str:
    """What changed, one card per symbol: the symbol and its verdict, then a row for each thing
    (what it is, in a title; the detail beneath; the link that helps). Routine items fold away."""
    by = {g.symbol: g for g in glances}
    shown = [i for i in digest.items if i["tier"] != "routine" and i["symbol"]]
    routine = digest.tier("routine")
    syms = [g.symbol for g in glances if any(i["symbol"] == g.symbol for i in shown)]
    syms += [s for s in digest.checks if s not in syms]
    n_things = len(shown) + sum(len(v) for v in digest.checks.values())
    if not syms:
        quiet = f" {len(routine)} routine item(s) set aside." if routine else ""
        head = f'<p class="sub">Nothing new needs your attention.{quiet}</p>'
    else:
        head = (
            f'<p class="sub">{n_things} thing{"s" if n_things != 1 else ""} across '
            f"{len(syms)} symbol{'s' if len(syms) != 1 else ''}"
            + (f"; {len(routine)} routine item(s) set aside." if routine else ".")
            + "</p>"
        )
    cards = ""
    for sym in syms:
        g = by.get(sym)
        status = g.status if g else "check"
        price = (
            f'<span class="meta">{g.close:,.2f} {_move(g.ret1)}</span>'
            if g and g.close is not None
            else ""
        )
        cards += (
            f'<div class="chg {status}"><div class="chead"><a class="tdmsym" href="/s/{esc(sym)}">'
            f'{avatar(sym)}<b>{esc(sym)}</b></a><span class="gpill {status}">{STATUS[status]}</span>{price}</div>'
            f'<ul class="crows">{_rows(digest, sym)}</ul></div>'
        )
    return f'{head}<div class="chgs">{cards}</div>{_routine_html(routine)}'
