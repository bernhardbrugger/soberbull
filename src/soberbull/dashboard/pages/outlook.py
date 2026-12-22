"""What could come next: `/next/{symbol}` counts what followed days like the last one and holds the
AI's reading of it, asked on your click; `/next` lists all readings and how they turned out."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import hypotheses, outlook
from ...ai import outlook as ai_outlook
from ...ai import providers, settings
from ...checks import check_symbol
from ...store import Store
from ...store import default_path as store_path
from .. import outlook_view as view
from ..assistant_view import ai_missing
from ..context import Context
from ..today_view import evidence_html
from ..widgets import avatar, esc

HERE = "/next"
SHOWN = 30


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    note = ctx.note

    def with_store(work):
        prof = prov.profile()
        path = store_path()
        st = Store(path) if path.exists() else Store(":memory:")
        try:
            return work(st, prof, datetime.now(UTC))
        finally:
            st.close()

    def missing() -> str:
        return ai_missing("The counts work without it.")

    async def overview(request: Request):
        title = "<h1>What could come next</h1>"

        def load(st: Store, prof, now):
            stored = [
                s for s in hypotheses.symbols(prof)
                if hypotheses.prices(st, prof, s, now) is not None
            ]  # fmt: skip
            return outlook.readings(st, prof, now), stored

        try:
            found, stored = await asyncio.to_thread(with_store, load)
        except ValueError as exc:  # the profile file does not load
            return ctx.page("What could come next", title + note(str(exc), "err"), HERE, 400)
        sub = (
            '<p class="sub">Pick a stock: what followed days like its last one, and what your AI '
            "makes of the news. Below, how its earlier readings turned out.</p>"
        )
        picks = "".join(
            f'<a class="chip" href="/next/{esc(s)}">{esc(s)}</a>' for s in stored
        ) or (
            '</p><div class="note">No prices are stored yet. <a href="/portfolio">Add a stock</a> '
            "or press Refresh data.</div><p>"
        )  # fmt: skip
        rows = view.list_html(found[:SHOWN])
        body = (
            f'{title}{sub}<p class="chips">{picks}</p>'
            '<section class="tdcell olcell"><h2>How the AI has done</h2>'
            f"{view.score_html(outlook.score(found))}{rows}</section>{view.how_html()}"
        )
        return ctx.page("What could come next", body, HERE, wide=True)

    async def show(request: Request, sym: str, top: str = "", status: int = 200):
        def load(st: Store, prof, now):
            return outlook.build(st, prof, sym, now), outlook.readings(st, prof, now)

        try:
            o, found = await asyncio.to_thread(with_store, load)
        except ValueError as exc:
            return ctx.page("What could come next", note(str(exc), "err"), HERE, 400)
        head = (
            f'<div class="deskhead symhead">{avatar(sym)}<h1>What could come next'
            f'<small>{esc(sym)}</small></h1><div class="symacts">'
            f'<a class="button ghost" href="/s/{esc(sym)}">Open {esc(sym)}</a>'
            f'<a class="button ghost" href="/explore?symbol={esc(sym)}&amp;run=1#result">'
            "Why did it move?</a></div></div>"
        )
        if o is None or o.reason is None:
            empty = (
                f'<div class="note">No prices of {esc(sym)} are stored yet. '
                f'<a href="/search?q={esc(sym)}">Find it and fetch its prices</a>.</div>'
            )
            return ctx.page(f"Next: {sym}", head + top + empty, HERE, 404)
        cfg = settings.config()
        where = f"{cfg.preset.name} ({cfg.host})" if cfg else ""
        ai = (
            view.reading_html(o.reading)
            if o.reading
            else view.ask_html(ctx.csrf(), o, missing(), ai_outlook.facts_text(o), where)
        )
        gaps = f'<p class="meta">{esc(" ".join(o.reason.gaps))}</p>' if o.reason.gaps else ""
        earlier = (
            f"<h3>Earlier readings of {esc(sym)}</h3>{view.list_html(o.earlier[:SHOWN], named=False)}"
            if o.earlier
            else ""
        )
        body = (
            f'{head}{ctx.flash(request)}<p class="tdline">{esc(outlook.headline(o))}</p>{top}'
            f'<div class="olgrid"><div><section class="tdcell">{view.spans_html(o)}</section>'
            f'<section class="tdcell"><h2>The day it goes by</h2>'
            f'<p class="rverdict">{esc(sym)} {outlook.pct(o.ret)} on {esc(o.day)}. '
            f"{esc(o.reason.verdict)}</p>{evidence_html(o.reason)}{gaps}</section></div>"
            f'<div><section class="tdcell" id="ai"><h2>The AI\'s reading</h2>{ai}</section>'
            f'<section class="tdcell"><h2>How the AI has done</h2>'
            f"{view.score_html(outlook.score(found))}{earlier}"
            f'<p class="meta"><a href="/next">All readings</a></p></section></div></div>'
            f"{view.how_html()}"
        )
        return ctx.page(f"Next: {sym}", body, HERE, status, wide=True)

    async def one(request: Request):
        try:
            sym = check_symbol(request.path_params["symbol"])
        except ValueError as exc:
            return ctx.page("What could come next", note(str(exc), "err"), HERE, 400)
        return await show(request, sym)

    async def ask(request: Request):
        await ctx.read_form(request)
        try:
            sym = check_symbol(request.path_params["symbol"])
        except ValueError as exc:
            return ctx.page("What could come next", note(str(exc), "err"), HERE, 400)
        cfg = settings.config()
        if missing() or cfg is None:
            return await show(request, sym, note("The AI is not set up yet.", "err"), 400)

        def work(st: Store, prof, now) -> str:
            return "next-new" if ai_outlook.ask_and_keep(cfg, st, prof, sym, now) else "next-known"

        try:
            code = await asyncio.to_thread(with_store, work)
        except providers.AIError as exc:
            return await show(request, sym, note(f"The AI could not answer: {exc}.", "err"), 502)
        except ValueError as exc:
            return await show(request, sym, note(str(exc), "err"), 400)
        return RedirectResponse(f"/next/{sym}?msg={code}#ai", status_code=303)

    return [
        Route("/next", overview),
        Route("/next/{symbol}", one),
        Route("/next/{symbol}/ask", ask, methods=["POST"]),
    ]
