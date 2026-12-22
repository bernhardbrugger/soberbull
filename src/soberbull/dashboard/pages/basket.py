"""Basket: everything about one stock over time (notes, thesis, analyses, answers, insiders)."""

from __future__ import annotations

from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import basket, morning
from ...checks import check_symbol
from ...store import Store
from ...store import default_path as store_path
from ..basket_view import chart_html, filter_nav, note_form, timeline_html
from ..context import Context
from ..widgets import esc


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note
    read_form = ctx.read_form

    def held_line(sym: str) -> str:
        try:
            pos = prov.profile().portfolio.positions.get(sym)
        except ValueError:
            return ""
        if pos is None:
            return '<p class="sub">Not in your portfolio; you can watch it from here.</p>'
        cost = f", average price paid {pos.cost:g}" if pos.cost is not None else ""
        return f'<p class="sub">You hold {pos.shares:g} shares{cost}.</p>'

    async def basket_page(request: Request, sym: str, result: str = "", status: int = 200):
        entries: list[basket.Entry] = []
        close = None
        if store_path().exists():
            st = Store(store_path())
            try:
                now, prof = datetime.now(UTC), prov.profile()
                entries = basket.timeline(st, sym, now, limit=basket.PAGE_LIMIT, prof=prof)
                close = morning.symbol_closes(st, prof, sym, now)[0]
            finally:
                st.close()
        group = request.query_params.get("kind", "all")
        group = group if group in basket.GROUPS else "all"
        links = (
            f'<a class="button" href="/s/{esc(sym)}">{esc(sym)} page</a>'
            f'<a class="button ghost" href="/analyze/{esc(sym)}">Analyze</a>'
            f'<a class="button ghost" href="/explore?symbol={esc(sym)}&amp;run=1">'
            "Why did it move?</a>"
        )
        body = (
            f'<div class="updaterow"><h1 class="grow">{esc(sym)} basket</h1>{links}</div>'
            f"{ctx.flash(request)}{result}{held_line(sym)}{note_form(ctx.csrf(), sym)}"
            f'<h2 id="timeline">Over time</h2>{filter_nav(entries, sym, group)}'
            f"{chart_html(sym, close, basket.only(entries, group))}"
            f"{timeline_html(entries, sym, group)}"
            '<p class="sub">Your notes and thesis, the answers to "Why did it move?", AI '
            "analyses, insider purchases and sales and company filings (Form 4 is shown as "
            "the insider trades it reports), newest first. It describes the past; nothing here "
            "is a view or advice.</p>"
        )
        return page(f"{sym} basket", body, "/portfolio", status)

    async def basket_get(request: Request):
        raw = request.path_params["symbol"]
        try:
            sym = check_symbol(raw)
        except ValueError as exc:
            return page("Basket", note(str(exc), "err"), "/portfolio", 400)
        return await basket_page(request, sym)

    async def basket_note(request: Request):
        data = await read_form(request)
        try:
            sym = check_symbol(data.get("symbol", ""))
        except ValueError as exc:
            return page("Basket", note(str(exc), "err"), "/portfolio", 400)
        try:
            st = Store(store_path())
            try:
                basket.add_note(st, sym, data.get("text", ""))
            finally:
                st.close()
        except ValueError as exc:
            return await basket_page(request, sym, note(str(exc), "err"), 400)
        return RedirectResponse(f"/s/{sym}/basket?msg=basket-noted#timeline", status_code=303)

    return [
        Route("/s/{symbol}/basket", basket_get),
        Route("/basket/note", basket_note, methods=["POST"]),
    ]
