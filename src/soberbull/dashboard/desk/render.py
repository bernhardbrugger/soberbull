"""Putting the widgets of a layout on the page, and the controls that edit it.

The desk is a grid of 12 columns; a widget takes 3 to 12 of them (`--span`). Normal view: the
widgets that have something to show. Edit view: each one in a frame with a grip, its title, width
buttons and a remove button; empty widgets too (so they can be removed); and the toolbox. Every
control is a plain form, so the page works with scripts off; `static/desk.js` replaces the round
trips with direct manipulation when it is there.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..brand import accent
from ..widgets import chip, esc
from .model import (
    CATEGORIES,
    JUMP_LABELS,
    LEVELS,
    MAIN,
    MAX_SPAN,
    MAX_VIEWS,
    MIN_SPAN,
    PRESETS,
    REGISTRY,
    Placed,
    active_view,
    view_names,
    widgets_for,
)


@dataclass(frozen=True)
class Where:
    """Which page's desk is being drawn or edited: the Overview, or the desk every symbol page
    shares (then with the symbol it is being drawn for)."""

    page: str = "overview"
    symbol: str = ""

    def fields(self) -> str:
        """Hidden form fields that carry it, so a plain form changes the right desk."""
        if self.page == "overview":
            return ""
        return (
            f'<input type="hidden" name="page" value="{esc(self.page)}">'
            f'<input type="hidden" name="symbol" value="{esc(self.symbol)}">'
        )

    def home(self) -> str:
        return "/" if self.page == "overview" else f"/s/{self.symbol}"

    @property
    def noun(self) -> str:
        return "your desk" if self.page == "overview" else "this page"


def _form(
    csrf: str, action: str, wid: str, label: str, title: str, extra: str = "", cls: str = ""
) -> str:
    return (
        f'<form method="post" action="/desk/{action}" class="wctl {cls}">{csrf}'
        f'<input type="hidden" name="id" value="{esc(wid)}">{extra}'
        f'<button class="ghost" title="{esc(title)}" aria-label="{esc(title)}">{label}</button></form>'
    )


def _brand(w) -> str:
    return f' data-brand="{esc(w.brand)}"' if w.brand else ""


def _accent(w) -> str:
    style = accent(w.brand)
    return f";{style}" if style else ""


def level_html(n: int) -> str:
    """The heading of one step of the reading order, across the whole width."""
    return f'<div class="lvl" data-level="{n}"><b>{n}</b><span>{esc(LEVELS[n])}</span></div>'


def _frame(
    wid: str, span: int, body: str, csrf: str, first: bool, last: bool, where: Where = Where()
) -> str:
    w = REGISTRY[wid]
    widths = "".join(
        _form(
            csrf,
            "size",
            wid,
            mark,
            f"{w.title}: {name} width",
            f'<input type="hidden" name="span" value="{n}">{where.fields()}',
            "on" if n == span else "",
        )  # fmt: skip
        for n, mark, name in [
            (
                n,
                m,
                "one third" if n == 4 else "half" if n == 6 else "two thirds" if n == 8 else "full",
            )
            for n, m in PRESETS
        ]
    )
    moves = (
        ("" if first else _form(csrf, "move", wid, "↑", f"Move {w.title} up", f'<input type="hidden" name="dir" value="up">{where.fields()}', "nojs"))
        + ("" if last else _form(csrf, "move", wid, "↓", f"Move {w.title} down", f'<input type="hidden" name="dir" value="down">{where.fields()}', "nojs"))
    )  # fmt: skip
    inner = body or '<p class="sub">Nothing to show right now: this widget has no data yet.</p>'
    return (
        f'<section class="w editing" data-widget="{esc(wid)}" data-span="{span}"{_brand(w)} '
        f'style="--span:{span}{_accent(w)}" id="w-{esc(wid)}">'
        '<div class="wbar">'
        f'<span class="wgrip" role="button" tabindex="0" aria-roledescription="draggable widget" '
        f'aria-label="{esc(w.title)}. Drag to move, or use the arrow keys." title="Drag to move">'
        "<i></i><i></i><i></i><i></i><i></i><i></i></span>"
        f'<span class="wtitle">{esc(w.title)}</span>'
        f'<span class="wctls"><span class="wwidths" role="group" aria-label="Width">{widths}</span>'
        f"{moves}{_form(csrf, 'remove', wid, '✕', f'Take {w.title} off the desk', where.fields(), cls='wdel')}"
        f'</span></div><div class="wbody">{inner}</div></section>'
    )


def _filled(placed: list[Placed], bodies: dict[str, str]) -> dict[str, int]:
    """The widths to draw: where an empty widget is skipped, the last one shown on its row takes
    the room, so no hole is left. A row you left open yourself stays open."""
    widths = {wid: span for wid, span in placed}
    row: list[Placed] = []

    def close() -> None:
        shown = [wid for wid, _ in row if bodies.get(wid)]
        if shown:
            widths[shown[-1]] += sum(span for wid, span in row if not bodies.get(wid))

    for wid, span in placed:
        if sum(s for _, s in row) + span > MAX_SPAN:
            close()
            row = []
        row.append((wid, span))
    close()
    return widths


def layout_parts(
    placed: list[Placed],
    data: Any,
    edit: bool = False,
    csrf: str = "",
    csrf_token: str = "",
    where: Where = Where(),
) -> tuple[str, list[str]]:
    """The widgets in order, and the ids of those that showed something. In normal view an
    empty widget is skipped."""
    out = ""
    shown: list[str] = []
    bodies = {wid: REGISTRY[wid].render(data) for wid, _ in placed if wid in REGISTRY}
    widths = dict(placed) if edit else _filled(placed, bodies)
    for n, (wid, span) in enumerate(placed):
        if wid not in REGISTRY:
            continue
        body = bodies[wid]
        if body:
            shown.append(wid)
        if edit:
            out += _frame(wid, span, body, csrf, n == 0, n == len(placed) - 1, where)
        elif body:
            w = REGISTRY[wid]
            out += (
                f'<section class="w" data-widget="{esc(wid)}" data-span="{widths[wid]}"{_brand(w)} '
                f'style="--span:{widths[wid]}{_accent(w)}" id="w-{esc(wid)}">{body}</section>'
            )
    data_csrf = f' data-csrf="{esc(csrf_token)}"' if edit and csrf_token else ""
    extra = (
        f' data-min="{MIN_SPAN}" data-max="{MAX_SPAN}" data-page="{esc(where.page)}"'
        f' data-symbol="{esc(where.symbol)}" data-view="{esc(active_view(where.page))}"'
        f' aria-label="{esc(where.noun.capitalize())}"'
        if edit
        else ""
    )
    return f'<div class="desk cards" id="desk"{data_csrf}{extra}>{out}</div>', shown


def layout_html(
    placed: list[Placed],
    data: Any,
    edit: bool = False,
    csrf: str = "",
    csrf_token: str = "",
    where: Where = Where(),
) -> str:
    """The widgets in order (see `layout_parts`)."""
    return layout_parts(placed, data, edit, csrf, csrf_token, where)[0]


def views_html(where: Where, csrf: str, edit: bool = False) -> str:
    """Your views of this page as buttons (the one in use is marked). Shown on a page that has
    more than Main; in the editor always, with the way to make a view from the one in use and to
    delete one you made. Every control is a plain form."""
    names = view_names(where.page)
    if len(names) < 2 and not edit:
        return ""
    now = active_view(where.page)
    keep = where.fields() + ('<input type="hidden" name="edit" value="1">' if edit else "")
    chips = "".join(
        f'<form method="post" action="/desk/view">{csrf}{keep}'
        f'<input type="hidden" name="name" value="{esc(n)}">'
        f'<button class="vchip{" on" if n == now else ""}"'
        f"{' aria-current=true' if n == now else ''}>{esc(n)}</button></form>"
        for n in names
    )
    tools = ""
    if edit:
        tools = (
            f'<form method="post" action="/desk/view/new" class="vnew">{csrf}{keep}'
            '<input name="name" maxlength="24" placeholder="New view name" '
            'aria-label="Name of a new view, made from this one" required>'
            '<button class="ghost">Add view</button></form>'
        )
        if now != MAIN:
            tools += (
                f'<form method="post" action="/desk/view/delete">{csrf}{keep}'
                f'<input type="hidden" name="name" value="{esc(now)}">'
                f'<button class="ghost" title="Delete the view {esc(now)}">Delete this view</button>'
                "</form>"
            )
        if len(names) >= MAX_VIEWS:
            tools = tools.replace("<button", "<button disabled", 1)
    return f'<div class="views" role="group" aria-label="Views">{chips}{tools}</div>'


def jump_html(shown: list[str], minimum: int = 4) -> str:
    """ "On this page": links to the widgets on show, one short word each, for a long desk. With
    fewer than `minimum` of them there is nothing to jump over."""
    links = [(wid, JUMP_LABELS[wid]) for wid in shown if wid in JUMP_LABELS]
    if len(links) < minimum:
        return ""
    chips = "".join(f'<a href="#w-{esc(wid)}">{esc(label)}</a>' for wid, label in links)
    return f'<nav class="jump" aria-label="On this page">{chips}</nav>'


def frame_for(wid: str, span: int, data: Any, csrf: str, where: Where = Where()) -> str:
    """One widget in its edit frame, for the script to put on the page without a reload."""
    return _frame(wid, span, REGISTRY[wid].render(data), csrf, False, False, where)


def edit_bar(where: Where = Where()) -> str:
    """Undo, redo, the save state and Done: hidden until the script is there to make them work."""
    return (
        f'<div class="editbar" id="editbar"><strong>Editing {esc(where.noun)}</strong>'
        '<span class="editbtns" hidden>'
        '<button type="button" class="ghost" id="undo" disabled title="Undo (Ctrl+Z)">Undo</button>'
        '<button type="button" class="ghost" id="redo" disabled title="Redo (Ctrl+Shift+Z)">Redo</button>'
        '<label class="tickbox"><input type="checkbox" id="compact" checked> Compact previews</label>'
        '<span id="savestate" role="status" class="savestate">Saved</span></span>'
        f'<a class="button" href="{esc(where.home())}">Done editing</a></div>'
        '<div id="desk-live" class="sr-only" aria-live="polite"></div>'
        '<div id="desk-toast" class="toast" hidden></div>'
    )


def toolbox_html(placed: list[Placed], csrf: str, where: Where = Where()) -> str:
    """Everything that exists, by category, searchable, with an Add button for what is not on the
    desk."""
    on = {wid for wid, _ in placed}
    groups = ""
    for cat in CATEGORIES:
        items = [w for w in widgets_for(where.page) if w.category == cat]
        if not items:
            continue
        cards = ""
        for w in items:
            if w.id in on:
                state = chip(f"on {where.noun}", "ok")
            else:
                state = (
                    f'<form method="post" action="/desk/add" class="wctl">{csrf}'
                    f'<input type="hidden" name="id" value="{esc(w.id)}">{where.fields()}'
                    f'<button aria-label="Add {esc(w.title)} to {where.noun}">Add</button></form>'
                )
            hay = f"{w.title} {w.blurb} {cat}".lower()
            cards += (
                f'<div class="tool{" on" if w.id in on else ""}" data-tool="{esc(w.id)}" '
                f'data-span="{w.span}" data-title="{esc(w.title)}" data-hay="{esc(hay)}">'
                f"<b>{esc(w.title)}</b><span class=meta>{esc(w.blurb)}</span>"
                f'<span class="tstate">{state}</span></div>'
            )
        groups += (
            f'<details class="toolcat" open data-cat="{esc(cat)}"><summary>{esc(cat)}</summary>'
            f'<div class="tools">{cards}</div></details>'
        )
    return (
        '<aside class="toolbox" id="toolbox" aria-label="Toolbox"><h2>Toolbox</h2>'
        '<p class="sub">Drag a widget onto the desk, or press Add. Drop a widget here to take it '
        "off.</p>"
        '<input type="search" id="toolsearch" class="toolsearch" placeholder="Search widgets" '
        'aria-label="Search widgets" hidden>'
        f'{groups}<p class="meta" id="toolnone" hidden>No widget matches.</p>'
        f'<form method="post" action="/desk/reset" class="inline">{csrf}{where.fields()}'
        f'<button class="ghost">Back to the standard {"desk" if where.page == "overview" else "page"}'
        "</button></form></aside>"
    )
