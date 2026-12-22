"""Daily: a yes or no a day about each stock, kept and settled by the next stored close."""

from __future__ import annotations

from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import daily, morning
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..daily_view import card, chart_html, history_html, score_html
from ..widgets import esc


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note
    read_form = ctx.read_form

    async def daily_page(request: Request, result: str = "", status: int = 200):
        try:
            prof = prov.profile()
        except ValueError as exc:
            return page("Daily", note(str(exc), "err"), "/portfolio", 400)
        head = f"<h1>Daily questions</h1>{ctx.flash(request)}{result}"
        if not daily.symbols_of(prof):
            body = (
                head + "<p class=sub>No stocks yet: add a position or a ticker to watch.</p>"
                '<p class="updaterow"><a class="button" href="/portfolio">Open Portfolio</a></p>'
            )
            return page("Daily", body, "/portfolio", status)
        if not store_path().exists():
            body = head + note("Nothing collected yet: there are no prices to ask about.")
            return page(
                "Daily",
                body + '<p><a class="button" href="/runs">Open Runs</a></p>',
                "/portfolio",
                status,
            )
        now = datetime.now(UTC)
        st = Store(store_path())
        try:
            qs = daily.questions(st, prof, now)
            done = daily.calls(st, prof, now)
            wanted = request.query_params.get("symbol", "").upper()
            with_calls = [c.symbol for c in done]
            sym = wanted if wanted in with_calls else (with_calls[0] if with_calls else "")
            close = morning.symbol_closes(st, prof, sym, now)[0] if sym else None
        finally:
            st.close()
        chart = chart_html(sym, close, done)
        picker = ""
        if len(set(with_calls)) > 1:
            picker = (
                '<p class="chips">'
                + " ".join(
                    f'<a class="chip" href="/daily?symbol={esc(s)}#chart">{esc(s)}</a>'
                    for s in dict.fromkeys(with_calls)
                )
                + "</p>"
            )
        body = (
            head
            + '<p class="sub">One question per stock and day: will it close higher on the next '
            "trading day than on its last stored close? Your answer is kept as given, settled by "
            "the next close that is stored, and counted against what luck would do. These are "
            "your own guesses, not a forecast from the program and not advice.</p>"
            + f'<div class="src-grid">{"".join(card(q, ctx.csrf()) for q in qs)}</div>'
            + "<h2>How often you were right</h2>"
            + score_html(daily.score(done))
            + (f'<div id="chart">{picker}{chart}</div>' if chart else "")
            + ("<h2>History</h2>" + history_html(done) if done else "")
        )
        return page("Daily", body, "/portfolio", status)

    async def daily_get(request: Request):
        return await daily_page(request)

    async def daily_answer(request: Request):
        data = await read_form(request)
        symbol = data.get("symbol", "").upper()
        try:
            prof = prov.profile()
            if not store_path().exists():
                raise ValueError("Nothing collected yet: there are no prices to ask about.")
            st = Store(store_path())
            try:
                daily.answer(st, prof, symbol, data.get("answer", ""), datetime.now(UTC))
            finally:
                st.close()
        except ValueError as exc:
            return await daily_page(request, note(str(exc), "err"), 400)
        return RedirectResponse(f"/daily?msg=daily-kept#q-{symbol}", status_code=303)

    return [
        Route("/daily", daily_get),
        Route("/daily/answer", daily_answer, methods=["POST"]),
    ]
