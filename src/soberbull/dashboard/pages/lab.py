"""Lab: one stock's stored history taken apart and simple guesses tested on the past.

`/lab/{symbol}` reads the prices already stored (no request, no quota) and shows what share of the
daily movement is trend, weekday pattern or noise, whether any simple model beats "tomorrow is
like today" on days it never saw, and the range the stock's own past puts around today's price.
Every question it answers is a look: it goes into the ledger of looks."""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import demo, lab, lab_scripts
from ...checks import check_symbol
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..lab_view import lab_html
from ..script_view import section_html
from ..widgets import esc


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note

    def work(sym: str):
        st = Store(store_path())
        try:
            rep = lab.build(st, prov.profile(), sym)
            looks = lab.record_looks(st, rep) if rep is not None else 0
            return rep, looks
        finally:
            st.close()

    async def lab_get(request: Request):
        try:
            sym = check_symbol(request.path_params["symbol"])
        except ValueError as exc:
            return page("Lab", note(str(exc), "err"), "/", 400)
        links = (
            f'<a class="button ghost" href="/s/{esc(sym)}">{esc(sym)} page</a>'
            f'<a class="button ghost" href="/explore?symbol={esc(sym)}&amp;run=1#result">'
            "Why did it move?</a>"
        )
        head = f'<div class="updaterow"><h1 class="grow">Lab: {esc(sym)}</h1>{links}</div>'
        intro = (
            '<p class="sub">The lab takes this stock\'s stored prices apart and tests simple '
            "guesses on days they never saw. It describes the past: it is a lab, not a forecast "
            "to act on and not advice, and a pattern that held before can stop.</p>"
        )
        if not store_path().exists():
            empty = note("Nothing is stored yet, so there is nothing to take apart. Press "
                         "Refresh data at the top of the page first.")  # fmt: skip
            return page(f"Lab {sym}", head + intro + empty, "/")
        try:
            rep, looks = await asyncio.to_thread(work, sym)
        except ValueError as exc:
            return page("Lab", head + note(str(exc), "err"), "/", 400)
        if rep is None:
            empty = note(
                f"No prices of {sym} are stored yet. Press Refresh data at the top of the page "
                "(or add it on the Portfolio page), then come back."
            )
            return page(f"Lab {sym}", head + intro + empty, "/")
        mine = section_html(ctx.csrf(), sym, lab_scripts.listing(), demo.is_demo())
        return page(f"Lab {sym}", head + intro + lab_html(rep, looks) + mine, "/")

    async def entry(request: Request):
        """A form sends the symbol as a query."""
        try:
            sym = check_symbol(request.query_params.get("symbol", "").strip())
        except ValueError as exc:
            return page("Lab", note(str(exc), "err"), "/", 400)
        return RedirectResponse(f"/lab/{sym}", status_code=303)

    return [Route("/lab", entry), Route("/lab/{symbol}", lab_get)]
