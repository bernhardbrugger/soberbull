"""Ask your desk: `/ask?q=` answers a plain question from the stored data (no AI, no request)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.routing import Route

from ... import ask, search
from ...store import Store
from ...store import default_path as store_path
from ..ask_view import answer_html, box, examples
from ..context import Context


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note

    def compute(question: str):
        prof = prov.profile()
        schedule = getattr(ctx.app.state, "schedule", None)
        if not store_path().exists():
            return ask.answer(None, prof, question, datetime.now(UTC), schedule), prof
        st = Store(store_path())
        try:
            return ask.answer(st, prof, question, datetime.now(UTC), schedule), prof
        finally:
            st.close()

    async def ask_get(request: Request):
        question = " ".join(request.query_params.get("q", "").split())
        head = (
            "<h1>Ask your desk</h1><p class=sub>A question in plain words, answered from what "
            "is already stored on this machine. No AI and no new request.</p>"
        )
        if len(question) > ask.MAX_QUESTION:
            body = head + box(question[: ask.MAX_QUESTION])
            body += note(f"Please keep the question under {ask.MAX_QUESTION} characters.", "err")
            return page("Ask your desk", body, "/ask", 400)
        try:
            if not question:
                own = list(search.mine(prov.profile()))
                return page("Ask your desk", head + box("") + examples(own), "/ask")
            answered, prof = await asyncio.to_thread(compute, question)
        except ValueError as exc:  # the profile file does not load
            return page("Ask your desk", head + note(str(exc), "err"), "/ask", 400)
        body = head + box(question) + answer_html(answered)
        if answered.topic == "unknown":
            body += examples(list(search.mine(prof)))
        return page("Ask your desk", body, "/ask")

    return [Route("/ask", ask_get)]
