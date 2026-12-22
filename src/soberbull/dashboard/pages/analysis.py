"""Analysis: one fixed dossier per stock, an AI's reading of it on request, and follow-up questions.

`/analyze/{symbol}` shows the dossier that would be sent (and its gaps), a button to fetch the
company overview (one Alpha Vantage request, counted against the daily budget), a button to ask
for the reading, and the stored readings with the questions asked about them. The reading is an
opinion of the model, labelled as such, and is stored with its date and the price it was written
against."""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import cache, registry
from ... import demo as demo_mod
from ...ai import analysis as ai_analysis
from ...ai import providers, settings
from ...ai.needs import analysis_needs
from ...checks import check_symbol
from ...connectors.base import ConnectorError
from ...readable import failure_words
from ...store import Store
from ...store import default_path as store_path
from ..analysis_view import dossier_box, earlier, follow_chat, needs_box, notes_line, reading
from ..assistant_view import disclosure
from ..context import Context
from ..widgets import esc

MAX_QUESTION = 1500
SOURCE = "alphavantage"  # the budget the overview request is counted against


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    read_form = ctx.read_form

    def symbol_of(request: Request) -> str:
        return check_symbol(request.path_params["symbol"])

    def bad_symbol(exc: ValueError):
        return page("Analysis", note(str(exc), "err"), "/assistant", 400)

    async def analysis_page(request: Request, sym: str, result: str = "", status: int = 200):
        cfg = settings.config()
        notes_on = settings.share_notes()
        if not store_path().exists():
            body = f"<h1>Analysis: {esc(sym)}</h1>" + note(
                "Nothing is collected yet: there is no dossier to read. Collect prices first."
            )
            return page(f"Analysis {sym}", body + '<a class="button" href="/runs">Open Runs</a>',
                        "/assistant", status)  # fmt: skip
        try:
            prof = prov.profile()
        except ValueError as exc:
            return page("Analysis", note(str(exc), "err"), "/assistant", 400)
        st = Store(store_path())
        try:
            dossier = ai_analysis.build_dossier(st, prof, sym, with_notes=notes_on)
            rows = st.analyses_for(sym, 20)
            wanted = request.query_params.get("id", "")
            row = next((r for r in rows if str(r["id"]) == wanted), rows[0] if rows else None)
            messages = st.ai_messages(f"analysis-{row['id']}") if row else []
            last = (dossier.price, dossier.price_day)
            has_fundamentals = st.latest_fundamentals(sym) is not None
        finally:
            st.close()
        key_ok = cfg is None or not cfg.preset.key_setting or bool(providers.key_for(cfg))
        demo = demo_mod.is_demo()
        can_ask = cfg is not None and key_ok and not demo and dossier.price is not None
        why = "Demo: asking is switched off." if demo else ""
        spec = registry.get("fundamentals", "alphavantage-overview")
        has_key = not registry.missing_settings(spec)
        fetch = (
            f'<form method="post" action="/analyze/{esc(sym)}/refresh" class="inline">{csrf()}'
            f'<button class="ghost"{"" if has_key and not demo else " disabled"}>'
            "Fetch company data (1 request)</button></form>"
        )
        needs = analysis_needs(
            sym,
            has_prices=dossier.price is not None,
            cfg=cfg,
            key_ok=key_ok,
            alpha_key=has_key,
            has_fundamentals=has_fundamentals,
        )
        run = (
            f'<form method="post" action="/analyze/{esc(sym)}/run" class="inline">{csrf()}'
            f"<button{'' if can_ask else ' disabled'}>Write the analysis</button></form>"
        )
        shown = (
            reading(row, *last) + earlier(sym, rows, row["id"])
            + follow_chat(csrf(), sym, row["id"], messages, can_ask)
            if row
            else '<p class="sub">No analysis written for this symbol yet.</p>'
        )  # fmt: skip
        body = (
            f'<div class="updaterow"><h1 class="grow">Analysis: {esc(sym)}</h1>'
            f'<a class="button ghost" href="/s/{esc(sym)}">Symbol page</a></div>'
            '<p class="sub">Always the same steps: soberbull collects a fixed dossier from your '
            "local data (price and trend, fundamentals and the analysts' consensus, news, "
            "attention, insiders), you see it, and an AI reads it and gives scenarios and a "
            "tendency for the short and medium term, with what it does not know and what would "
            "prove it wrong. It is an AI's opinion on your request, not a signal, not advice, "
            "and it may be wrong. It never makes up price targets: the analysts' targets are "
            "the provider's numbers.</p>"
            f"{ctx.flash(request)}{result}{disclosure(cfg, here=False)}"
            f"{needs_box(needs)}<h2>The dossier</h2>{notes_line(notes_on, cfg)}"
            f"{dossier_box(dossier, cfg)}"
            f'<p class="updaterow" id="actions">{fetch}{run}</p>'
            + (f'<p class="meta">{why}</p>' if why else "")
            + f"<h2>The reading</h2>{shown}"
        )
        return page(f"Analysis {sym}", body, "/assistant", status)

    async def analysis_get(request: Request):
        try:
            sym = symbol_of(request)
        except ValueError as exc:
            return bad_symbol(exc)
        return await analysis_page(request, sym)

    async def entry(request: Request):
        """The small form on the Assistant page sends the symbol as a query."""
        try:
            sym = check_symbol(request.query_params.get("symbol", "").strip())
        except ValueError as exc:
            return bad_symbol(exc)
        return RedirectResponse(f"/analyze/{sym}", status_code=303)

    async def refresh(request: Request):
        await read_form(request)
        try:
            sym = symbol_of(request)
        except ValueError as exc:
            return bad_symbol(exc)
        if demo_mod.is_demo():
            return await analysis_page(
                request, sym, note("Demo: fetching is switched off.", "err"), 400
            )
        try:
            prof = prov.profile()
        except ValueError as exc:
            return bad_symbol(ValueError(str(exc)))
        limit = prof.collect.budgets.get(SOURCE)

        def work() -> None:
            st = Store(store_path())
            try:
                if limit is not None and st.requests_today(SOURCE) >= limit:
                    raise ConnectorError(f"daily budget of {limit} requests for {SOURCE} used")
                before = cache.traffic()[1]
                try:
                    data = prov.fundamentals().overview(sym)
                finally:
                    if cache.traffic()[1] > before:  # only a real request spends the budget
                        st.count_request(SOURCE)
                st.save_fundamentals(sym, data, "alphavantage-overview")
            finally:
                st.close()

        try:
            await asyncio.to_thread(work)
        except (ConnectorError, ValueError) as exc:
            return await analysis_page(
                request, sym, note(f"Company data: {failure_words(str(exc))}.", "err"), 502
            )
        return RedirectResponse(f"/analyze/{sym}?msg=fundamentals-saved", status_code=303)

    async def run(request: Request):
        await read_form(request)
        try:
            sym = symbol_of(request)
        except ValueError as exc:
            return bad_symbol(exc)
        cfg = settings.config()
        if demo_mod.is_demo() or cfg is None or not store_path().exists():
            return await analysis_page(
                request, sym, note("Choose a provider first; demo cannot ask.", "err"), 400
            )
        try:
            prof = prov.profile()
        except ValueError as exc:
            return bad_symbol(ValueError(str(exc)))

        def work() -> int:
            st = Store(store_path())
            try:
                dossier = ai_analysis.build_dossier(
                    st, prof, sym, with_notes=settings.share_notes()
                )
                if dossier.price is None:
                    raise providers.AIError("there are no stored prices for this symbol yet")
                reply, text, stance = ai_analysis.analyse(cfg, dossier)
                del reply
                return st.analysis_add(
                    sym, cfg.provider, cfg.model, text, stance, dossier.price, dossier.price_day,
                    "dossier", dossier.text,
                )  # fmt: skip
            finally:
                st.close()

        try:
            new_id = await asyncio.to_thread(work)
        except providers.AIError as exc:
            return await analysis_page(
                request, sym, note(f"The analysis could not be written: {exc}.", "err"), 502
            )
        return RedirectResponse(f"/analyze/{sym}?id={new_id}#reading", status_code=303)

    async def ask(request: Request):
        data = await read_form(request)
        try:
            sym = symbol_of(request)
        except ValueError as exc:
            return bad_symbol(exc)
        cfg = settings.config()
        question = (data.get("q") or "").strip()
        if demo_mod.is_demo() or cfg is None or not store_path().exists():
            return await analysis_page(
                request, sym, note("Choose a provider first; demo cannot ask.", "err"), 400
            )
        if not question or len(question) > MAX_QUESTION:
            return await analysis_page(
                request, sym, note(f"Write a question of up to {MAX_QUESTION} characters.", "err"),
                400,
            )  # fmt: skip
        try:
            analysis_id = int(data.get("id", ""))
        except ValueError:
            analysis_id = 0

        def work() -> int:
            st = Store(store_path())
            try:
                row = st.analysis(analysis_id)
                if row is None or row["symbol"] != sym:
                    raise providers.AIError("that analysis was not found")
                chat_id = f"analysis-{analysis_id}"
                history = [(m["role"], m["text"]) for m in st.ai_messages(chat_id)]
                reply = ai_analysis.follow_up(cfg, row, history, question)
                st.ai_add(chat_id, "user", question)
                st.ai_add(chat_id, "assistant", reply.text, cfg.provider, cfg.model)
                return analysis_id
            finally:
                st.close()

        try:
            found = await asyncio.to_thread(work)
        except providers.AIError as exc:
            return await analysis_page(
                request, sym, note(f"The answer could not be written: {exc}.", "err"), 502
            )
        return RedirectResponse(f"/analyze/{sym}?id={found}#chat-end", status_code=303)

    return [
        Route("/analyze", entry),
        Route("/analyze/{symbol}", analysis_get),
        Route("/analyze/{symbol}/refresh", refresh, methods=["POST"]),
        Route("/analyze/{symbol}/run", run, methods=["POST"]),
        Route("/analyze/{symbol}/ask", ask, methods=["POST"]),
    ]
