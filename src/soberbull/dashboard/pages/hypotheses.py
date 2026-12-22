"""Hypotheses: write a guess down, have it tested on the past and on every day after it. An AI can
word a guess or propose some; the desk checks what it says and does the arithmetic itself."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import hypotheses as hypo
from ...ai import hypotheses as ai_hyp
from ...ai import providers, settings
from ...analytics import hypothesis as hyp
from ...checks import check_symbol
from ...store import Store
from ...store import default_path as store_path
from ..assistant_view import ai_missing
from ..context import Context
from ..hypotheses_view import ai_html, card_html, form_html, how_html, suggestions_html, values_of
from ..widgets import esc

MAX_PICKS = 5


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    note = ctx.note

    def with_store(work):
        """Run `work(store, profile)` on the stored data (an empty store when there is none)."""
        prof = prov.profile()
        path = store_path()
        st = Store(path) if path.exists() else Store(":memory:")
        try:
            return work(st, prof)
        finally:
            st.close()

    def known(st: Store, prof) -> tuple[list[hypo.Fact], list[str]]:
        rows = st.guesses() + st.guesses("away")
        return hypo.facts(st, prof, datetime.now(UTC)), [hypo.guess_of(r).sentence for r in rows]

    def why_not() -> str:
        return ai_missing("The form works without it.")

    async def show(
        request: Request, top: str = "", status: int = 200, values: dict | None = None,
        words: str = "",
    ):  # fmt: skip
        title = "<h1>Hypotheses</h1>"

        def load(st: Store, prof):
            return hypo.build(st, prof), *known(st, prof)

        try:
            board, facts, done = await asyncio.to_thread(with_store, load)
        except ValueError as exc:  # the profile file does not load
            return ctx.page("Hypotheses", title + note(str(exc), "err"), "/hypotheses", 400)
        sub = (
            '<p class="sub">Write a guess down first, then see it tested: on the past, and on '
            "every day after you wrote it.</p>"
        )
        if not facts:
            empty = (
                '<div class="note">A guess needs prices to be tested on, and none are stored yet. '
                '<a href="/portfolio">Add a stock</a> or press Refresh data.</div>'
            )
            return ctx.page("Hypotheses", title + sub + top + empty, "/hypotheses", status)
        csrf = ctx.csrf()
        cfg = settings.config()
        where = f"{cfg.preset.name} ({cfg.host})" if cfg else ""
        values = dict(values or {})
        asked = request.query_params.get("symbol", "").upper()
        if asked and "symbol" not in values:
            values["symbol"] = asked
        cards = "".join(card_html(j, csrf) for j in board.found)
        away = (
            f'<p class="meta">{board.away} put away; they still count as tries.</p>'
            if board.away
            else ""
        )
        body = (
            f'{title}{sub}{ctx.flash(request)}<p class="tdline">{esc(hypo.summary(board))}</p>{top}'
            '<section class="tdcell hynew" id="new"><h2>A new guess</h2><div>'
            f"<div>{ai_html(csrf, why_not(), ai_hyp.facts_text(facts, done), where, words)}</div>"
            f"<div>{form_html(csrf, [f.symbol for f in facts], values)}</div></div></section>"
            f'<div class="idgrid hygrid">{cards}</div>{away}{how_html()}'
        )
        return ctx.page("Hypotheses", body, "/hypotheses", status, wide=True)

    async def page_get(request: Request):
        return await show(request)

    def parsed(raw: dict) -> tuple[hyp.Guess, str, str]:
        g = hyp.make(
            check_symbol(str(raw.get("symbol", ""))), str(raw.get("kind", "")), raw.get("x"),
            raw.get("n"), str(raw.get("expect", "")), raw.get("horizon"),
            str(raw.get("against") or "usual"),
        )  # fmt: skip
        return g, str(raw.get("words") or ""), str(raw.get("author") or "you")

    def keep(rows: list[tuple[hyp.Guess, str, str]]) -> tuple[int, bool]:
        def work(st: Store, prof):
            now = datetime.now(UTC)
            done = [hypo.add(st, prof, g, words, author, now) for g, words, author in rows]
            return done[-1][0], any(new for _, new in done)

        return with_store(work)

    def to_card(guess_id: int, code: str) -> RedirectResponse:
        return RedirectResponse(f"/hypotheses?msg={code}#g-{guess_id}", status_code=303)

    async def test_post(request: Request):
        data = await ctx.read_form(request)
        picks = [str(p) for p in (await request.form()).getlist("pick")][:MAX_PICKS]
        try:
            rows = [parsed(dict(json.loads(p))) for p in picks] if picks else [parsed(data)]
            guess_id, new = await asyncio.to_thread(keep, rows)
        except (ValueError, TypeError) as exc:
            bad = "That proposal could not be read." if picks else str(exc)
            return await show(request, note(bad, "err"), 400, None if picks else data)
        return to_card(guess_id, "guess-new" if new else "guess-known")

    async def draft_post(request: Request):
        data = await ctx.read_form(request)
        words = " ".join(data.get("words", "").split())
        cfg = settings.config()
        if why_not() or cfg is None:
            return await show(request, note("The AI is not set up yet.", "err"), 400, words=words)
        try:
            facts, _ = await asyncio.to_thread(with_store, known)
            draft = await asyncio.to_thread(ai_hyp.translate, cfg, facts, words)
        except ai_hyp.CannotTest as exc:
            return await show(request, note(f"Not testable like this: {exc}", "err"), 200,
                              words=words)  # fmt: skip
        except providers.AIError as exc:
            return await show(request, note(f"The AI could not answer: {exc}.", "err"), 502,
                              words=words)  # fmt: skip
        except ValueError as exc:
            return await show(request, note(str(exc), "err"), 400, words=words)
        read = (
            f'<div class="note good" role="status"><b>Read as:</b> {esc(draft.guess.sentence)} '
            f"{esc(draft.words)} Check it below, change what is off, then press Test it.</div>"
        )
        return await show(request, read, values=values_of(draft, words), words=words)

    async def suggest_post(request: Request):
        data = await ctx.read_form(request)
        cfg = settings.config()
        if why_not() or cfg is None:
            return await show(request, note("The AI is not set up yet.", "err"), 400)
        try:
            facts, done = await asyncio.to_thread(with_store, known)
            if not facts:
                return await show(request)
            drafts = await asyncio.to_thread(ai_hyp.suggest, cfg, facts, done)
            if data.get("run"):
                rows = [(d.guess, d.words, "idea") for d in drafts]
                return to_card((await asyncio.to_thread(keep, rows))[0], "guess-new")
        except providers.AIError as exc:
            return await show(request, note(f"The AI could not answer: {exc}.", "err"), 502)
        except ValueError as exc:
            return await show(request, note(str(exc), "err"), 400)
        return await show(request, suggestions_html(ctx.csrf(), drafts))

    async def away_post(request: Request):
        data = await ctx.read_form(request)
        found = data.get("id", "")
        if found.isdigit():
            await asyncio.to_thread(with_store, lambda st, _: st.guess_put_away(int(found)))
        return RedirectResponse("/hypotheses?msg=guess-away", status_code=303)

    return [
        Route("/hypotheses", page_get),
        Route("/hypotheses/test", test_post, methods=["POST"]),
        Route("/hypotheses/draft", draft_post, methods=["POST"]),
        Route("/hypotheses/suggest", suggest_post, methods=["POST"]),
        Route("/hypotheses/away", away_post, methods=["POST"]),
    ]
