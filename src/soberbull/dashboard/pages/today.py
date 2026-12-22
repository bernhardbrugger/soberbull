"""Today: how the portfolio moved, why, what is going on, what is coming up, what to watch."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.routing import Route

from ... import today
from ...store import Store
from ...store import default_path as store_path
from ..context import Context, is_working
from ..today_view import TODAY_RANGE, page_body


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note

    def compute(now: datetime) -> today.Today | None:
        prof = prov.profile()
        if not store_path().exists():
            return None
        st = Store(store_path())
        try:
            return today.build(st, prof, now, getattr(ctx.app.state, "schedule", None))
        finally:
            st.close()

    async def today_get(request: Request):
        now = datetime.now(UTC)
        try:
            built = await asyncio.to_thread(compute, now)
        except ValueError as exc:  # the profile file does not load
            return page("Today", "<h1>Today</h1>" + note(str(exc), "err"), "/today", 400)
        if built is None:  # no store yet: the same empty state as a store with no prices
            built = today.Today(
                generated=now.isoformat(timespec="seconds"), today=now.date().isoformat()
            )
            built.gaps = {
                "headline": "Nothing is stored yet. Add a ticker on the Portfolio page and fetch it.",
                "drivers": "", "backdrop": "", "world": "", "ahead": "",
            }  # fmt: skip
        picked = request.query_params.get("range", TODAY_RANGE)
        body = ctx.flash(request) + page_body(built, note, now, picked)
        return page("Today", body, "/today", refresh=4 if is_working(ctx.app) else 0, wide=True)

    return [Route("/today", today_get)]
