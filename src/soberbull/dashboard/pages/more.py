"""More: the rest of the desk, each area with one plain sentence about what it is for."""

from __future__ import annotations

from starlette.requests import Request
from starlette.routing import Route

from ..context import MORE, Context
from ..widgets import esc


def routes(ctx: Context) -> list[Route]:
    async def more_get(request: Request):
        rows = "".join(
            f'<li><a href="{esc(href)}"><b>{esc(name)}</b><span>{esc(what)}</span></a></li>'
            for href, name, what in MORE
        )
        body = (
            "<h1>More</h1><p class=sub>Everything else on this desk. Today, Portfolio and Ask "
            "cover the daily look; these are for going deeper.</p>"
            f'<ul class="list morelist">{rows}</ul>'
        )
        return ctx.page("More", body, "/more")

    return [Route("/more", more_get)]
