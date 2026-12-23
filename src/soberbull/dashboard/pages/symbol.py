"""One symbol: the chart with its events, the checks, insiders, headlines, studies.

The page is a desk like the Overview: the same grid, the same editor, the same toolbox, with
widgets about one symbol. One layout is shared by every symbol page."""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.routing import Route

from ..context import Context
from ..desk import load_layout, toolbox_html
from ..desk.render import Where, edit_bar, jump_html, layout_parts, views_html
from ..desk.symbol import SymbolProblem, load_symbol
from ..widgets import avatar, esc


def routes(ctx: Context) -> list[Route]:
    page = ctx.page
    note = ctx.note

    async def symbol_get(request: Request):
        raw = request.path_params["symbol"]
        try:
            data = await asyncio.to_thread(
                load_symbol,
                ctx,
                raw,
                request.query_params.get("compare", "")[:200],
                request.query_params.get("range", "")[:8],
            )
        except SymbolProblem as exc:
            if exc.plain:  # nothing collected yet, or no prices for this one: say what to do next
                step = (
                    '<a class="button" href="/portfolio">Add it on Portfolio</a>'
                    if exc.status == 404
                    else '<a class="button" href="/runs">Open Runs to collect</a>'
                )
                body = (
                    f"<h1>{esc(raw.upper())}</h1>{note(exc.message)}"
                    f'<p class="updaterow">{step}<a class="button ghost" href="/">Overview</a></p>'
                )
                return page(raw.upper(), body, "/", exc.status)
            return page("Symbol", note(exc.message, "err"), "/", exc.status)
        sym = data.sym
        where = Where("symbol", sym)
        edit = request.query_params.get("edit") == "1"
        placed = load_layout("symbol")
        desk, shown = layout_parts(placed, data, edit, ctx.csrf(), ctx.csrf_token(), where)
        tools = (
            f'<a class="button ghost" href="/s/{esc(sym)}/basket">Basket</a>'
            f'<a class="button ghost" href="/lab/{esc(sym)}">Lab</a>'
            f'<a class="button ghost" href="/next/{esc(sym)}">What next?</a>'
            f'<a class="button ghost" href="/hypotheses?symbol={esc(sym)}">Test a guess</a>'
            f'<a class="button ghost" href="/peers?symbol={esc(sym)}">Similar companies</a>'
        )
        if not edit:
            tools += f'<a class="button ghost" href="/s/{esc(sym)}?edit=1">Edit this page</a>'
        acts = (
            f'<a class="button" href="/analyze/{esc(sym)}">Analyze</a>'
            f'<details class="symmenu"><summary class="button ghost">More tools</summary>'
            f"<div>{tools}</div></details>"
        )
        name = f"<small>{esc(data.name)}</small>" if data.name else ""
        head = (
            f'<div class="deskhead symhead">{avatar(sym)}<h1>{esc(sym)}{name}</h1>'
            f'<div class="symacts">{acts}</div></div>{ctx.flash(request)}'
        )
        if edit:
            body = (
                head
                + edit_bar(where)
                + views_html(where, ctx.csrf(), True)
                + f'<div class="editwrap"><div>{desk}</div>'
                + f"{toolbox_html(placed, ctx.csrf(), where)}</div>"
            )
            return page(sym, body, "/", scripts=True, wide=True)
        back = '<p class="sub symback"><a href="/">Back to the Overview</a></p>'
        body = head + views_html(where, ctx.csrf()) + jump_html(shown) + desk + back
        return page(sym, body, "/", wide=True)

    return [
        Route("/s/{symbol}", symbol_get),
    ]
