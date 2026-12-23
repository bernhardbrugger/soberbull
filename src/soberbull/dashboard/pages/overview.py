"""The Overview: the header (how fresh the data are, the update button) and your desk."""

from __future__ import annotations

from starlette.requests import Request
from starlette.routing import Route

from ... import pulse
from ..context import Context, is_working
from ..desk import REGISTRY, load, load_layout, toolbox_html
from ..desk.render import Where, edit_bar, jump_html, layout_parts, views_html
from ..pulse_view import pulse_html
from ..start_view import start_html


def routes(ctx: Context) -> list[Route]:
    page = ctx.page
    note = ctx.note

    async def overview(request: Request):
        d = load(ctx)
        working = is_working(ctx.app)
        edit = request.query_params.get("edit") == "1" and bool(d.rows)
        edit_link = "" if edit else '<a class="button ghost" href="/?edit=1">Edit your desk</a>'
        views = "" if edit or not d.rows else views_html(Where(), ctx.csrf())
        head = (
            f'<div class="deskhead"><h1>Your market desk</h1>{views}{edit_link}</div>'
            f"{ctx.flash(request)}"
        )
        if not d.rows:  # nothing to lay out yet: how to start, and whatever data there is
            first = (
                f"<h2>Watchlist</h2>{note(d.problem, 'err')}"
                if d.problem
                else start_html(ctx.csrf(), d.watched, d.problems)
            )
            body = head + REGISTRY["status"].render(d) + first + REGISTRY["context"].render(d)
            return page("Overview", body, "/", refresh=4 if working else 0)
        placed = load_layout()
        desk, shown = layout_parts(placed, d, edit, ctx.csrf(), ctx.csrf_token())
        if edit:
            body = (
                head
                + edit_bar()
                + views_html(Where(), ctx.csrf(), True)
                + f'<div class="editwrap"><div>{desk}</div>{toolbox_html(placed, ctx.csrf())}</div>'
            )
            return page("Overview", body, "/", scripts=True, wide=True)
        weights = {h.symbol: h.weight for h in d.pview.holdings} if d.pview else {}
        now = pulse.build(d.rows, d.digest.items, d.near, d.ahead, d.now.date(), weights)
        top = pulse_html(now) + jump_html(shown)
        return page("Overview", head + top + desk, "/", refresh=4 if working else 0, wide=True)

    return [Route("/", overview)]
