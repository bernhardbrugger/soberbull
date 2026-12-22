"""Desk: edit your layout (add, remove, move, resize, reset). Works without any script."""

from __future__ import annotations

import asyncio
from importlib import resources
from typing import Any

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from ... import demo as demo_mod
from ... import readable
from ...checks import check_symbol
from ...connectors import ConnectorError
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..desk import model
from ..desk.render import Where


def routes(ctx: Context) -> list[Route]:
    read_form = ctx.read_form

    def where_of(params) -> Where:
        """Which desk a request is about: the Overview's, or the symbol pages' (with the symbol
        to come back to). Anything unclear means the Overview."""
        if params.get("page") == "symbol":
            try:
                return Where("symbol", check_symbol(params.get("symbol", "")))
            except ValueError:
                pass
        return Where()

    def edit_url(where: Where, fragment: str = "") -> RedirectResponse:
        return RedirectResponse(f"{where.home()}?edit=1{fragment}", status_code=303)

    async def desk_add(request: Request):
        data = await read_form(request)
        w = where_of(data)
        layout = model.add(model.load(w.page), data.get("id", ""), data.get("span"), w.page)
        model.save(layout, w.page)
        return edit_url(w, "#toolbox")

    async def desk_remove(request: Request):
        data = await read_form(request)
        w = where_of(data)
        model.save(model.remove(model.load(w.page), data.get("id", "")), w.page)
        return edit_url(w, "#toolbox")

    async def desk_move(request: Request):
        data = await read_form(request)
        w = where_of(data)
        model.save(model.move(model.load(w.page), data.get("id", ""), data.get("dir", "")), w.page)
        return edit_url(w, f"#w-{data.get('id', '')}")

    async def desk_size(request: Request):
        data = await read_form(request)
        w = where_of(data)
        model.save(model.resize(model.load(w.page), data.get("id", ""), data.get("span")), w.page)
        return edit_url(w, f"#w-{data.get('id', '')}")

    async def desk_reset(request: Request):
        data = await read_form(request)
        w = where_of(data)
        model.save(model.reset(w.page), w.page)
        return edit_url(w, "#toolbox")

    def after_view(w: Where, data, code: str = "") -> RedirectResponse:
        """Back to the page the view buttons were on: its editor, or the page itself."""
        base = f"{w.home()}?edit=1" if data.get("edit") == "1" else w.home()
        if code:
            base += ("&" if "?" in base else "?") + f"msg={code}"
        return RedirectResponse(base, status_code=303)

    async def view_switch(request: Request):
        data = await read_form(request)
        w = where_of(data)
        model.switch_view(w.page, data.get("name", ""))
        return after_view(w, data)

    async def view_new(request: Request):
        data = await read_form(request)
        w = where_of(data)
        made = model.add_view(w.page, data.get("name", ""))
        return after_view(w, data, "" if made else "view-bad")

    async def view_delete(request: Request):
        data = await read_form(request)
        w = where_of(data)
        model.delete_view(w.page, data.get("name", ""))
        return after_view(w, data)

    async def desk_save(request: Request):
        """The whole layout at once, from the script: `id:width,id:width`. It is the truth the
        page now shows, so it replaces the stored one (unknown ids and bad widths are dropped)."""
        data = await read_form(request)
        w = where_of(data)
        saved = model.save(
            model.parse_layout(data.get("layout", ""), w.page), w.page, data.get("view") or None
        )
        return Response(
            ",".join(f"{i}:{s}" for i, s in saved), media_type="text/plain", status_code=200
        )

    async def desk_widget(request: Request):
        """One widget in its edit frame, so the script can put it on the page without a reload."""
        from ..desk import data as desk_data
        from ..desk.render import frame_for
        from ..desk.symbol import SymbolProblem, load_symbol

        wid = request.query_params.get("id", "")
        w = where_of(request.query_params)
        if wid not in model.REGISTRY or model.REGISTRY[wid].page != w.page:
            return Response("Unknown widget.", status_code=404)
        span = model.span_of(request.query_params.get("span"), model.REGISTRY[wid].span)
        d: Any
        if w.page == "symbol":
            try:
                d = await asyncio.to_thread(load_symbol, ctx, w.symbol)
            except SymbolProblem as exc:
                return Response(exc.message, status_code=exc.status if exc.status >= 400 else 404)
        else:
            d = await asyncio.to_thread(desk_data.load, ctx)
        return Response(
            frame_for(wid, span, d, ctx.csrf(), w), media_type="text/html; charset=utf-8"
        )

    async def fetch_attention(request: Request):
        """Fetch boards of chatter once, right now: one request to each source asked for (the
        Reddit ones by default, or the `sources` the form names)."""
        form = await read_form(request)
        if demo_mod.is_demo():
            return RedirectResponse("/?msg=demo-off", status_code=303)
        app = ctx.app
        known = ("reddit-board", "apewisdom", "coingecko")
        asked = [s for s in form.get("sources", "").split(",") if s in known]
        sources = tuple(asked or ("reddit-board", "apewisdom"))
        trending = bool(asked) and not {"reddit-board", "apewisdom"} & set(asked)
        slot = "trending_error" if trending else "attention_error"
        setattr(app.state, slot, "")

        def work() -> str:
            problems = []
            st = Store(store_path())
            try:
                for source in sources:
                    try:
                        st.save_attention(ctx.prov.attention(source).snapshots())
                    except ConnectorError as exc:
                        problems.append(f"{source}: {readable.failure_words(str(exc))}")
            finally:
                st.close()
            return " ".join(problems)

        error = await asyncio.to_thread(work)
        setattr(app.state, slot, error)
        return RedirectResponse("/" + ("?msg=attention-failed" if error else ""), status_code=303)

    async def fetch_x(request: Request):
        """Fetch the followed accounts once, right now. X bills what it returns: the budget, the
        monthly limit and the cache apply exactly as in a collection."""
        await read_form(request)
        if demo_mod.is_demo():
            return RedirectResponse("/?msg=demo-off", status_code=303)
        app = ctx.app
        app.state.x_error = ""

        def work() -> str:
            from ... import collector

            prof = ctx.prov.profile()
            targets = [collector.Target("social", "x", account) for account in prof.collect.x]
            if not targets:
                return "No accounts in your profile yet."
            st = Store(store_path())
            try:
                report = collector.run(ctx.prov, prof, targets, st)
            finally:
                st.close()
            return " ".join(
                f"@{o.target.key}: {readable.failure_words(o.detail)}"
                for o in report.outcomes
                if o.status != "ok"
            )

        error = await asyncio.to_thread(work)
        app.state.x_error = error
        return RedirectResponse("/" + ("?msg=x-failed" if error else ""), status_code=303)

    async def fetch_trends(request: Request):
        """Fetch the tracked search terms once, right now. Each term is one SerpApi search; the
        daily budget, the monthly limit and the 20-hour cache apply exactly as in a collection."""
        await read_form(request)
        if demo_mod.is_demo():
            return RedirectResponse("/?msg=demo-off", status_code=303)
        app = ctx.app
        app.state.trends_error = ""

        def work() -> str:
            from ... import collector

            prof = ctx.prov.profile()
            targets = [
                collector.Target("macro", "google-trends", sid.partition(":")[2])
                for sid in prof.collect.macro
                if sid.startswith("google-trends:")
            ]
            if not targets:
                return "No search terms in your profile yet."
            st = Store(store_path())
            try:
                report = collector.run(ctx.prov, prof, targets, st)
            finally:
                st.close()
            return " ".join(
                f"{o.target.key.replace('_', ' ')}: {readable.failure_words(o.detail)}"
                for o in report.outcomes
                if o.status != "ok"
            )

        error = await asyncio.to_thread(work)
        app.state.trends_error = error
        return RedirectResponse("/" + ("?msg=trends-failed" if error else ""), status_code=303)

    def script(name: str):
        """One of the dashboard's two scripts, from this package (never from elsewhere)."""
        text = resources.files("soberbull.dashboard").joinpath(f"static/{name}").read_text("utf-8")

        async def serve(request: Request):
            return Response(text, media_type="text/javascript; charset=utf-8")

        return serve

    return [
        Route("/static/desk.js", script("desk.js")),  # the edit mode's drag and drop
        Route("/static/live.js", script("live.js")),  # progress while a fetch is running
        Route("/desk/fetch-attention", fetch_attention, methods=["POST"]),
        Route("/desk/fetch-trends", fetch_trends, methods=["POST"]),
        Route("/desk/fetch-x", fetch_x, methods=["POST"]),
        Route("/desk/add", desk_add, methods=["POST"]),
        Route("/desk/remove", desk_remove, methods=["POST"]),
        Route("/desk/move", desk_move, methods=["POST"]),
        Route("/desk/size", desk_size, methods=["POST"]),
        Route("/desk/reset", desk_reset, methods=["POST"]),
        Route("/desk/save", desk_save, methods=["POST"]),
        Route("/desk/view", view_switch, methods=["POST"]),
        Route("/desk/view/new", view_new, methods=["POST"]),
        Route("/desk/view/delete", view_delete, methods=["POST"]),
        Route("/desk/widget", desk_widget),
    ]
