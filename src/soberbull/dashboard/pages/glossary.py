"""Glossary: the few terms the data carry that cannot be avoided, each in a sentence or two."""

from __future__ import annotations

from starlette.requests import Request
from starlette.routing import Route

from ... import glossary
from ..context import Context
from ..widgets import esc


def routes(ctx: Context) -> list[Route]:
    page = ctx.page

    async def glossary_get(request: Request):
        items = ""
        for t in sorted(glossary.TERMS, key=lambda t: t.name.lower()):
            example = f'<p class="meta">For example: {esc(t.example)}</p>' if t.example else ""
            items += (
                f'<div class="src" id="{esc(t.id)}"><div class="head"><h4>{esc(t.name)}</h4></div>'
                f"<p>{esc(t.meaning)}</p>{example}</div>"
            )
        body = (
            "<h1>Glossary</h1><p class=sub>The words the data bring with them, in plain terms. "
            "On every other page, the first mention of each is underlined with a dotted line: "
            "hover it, tab to it or tap it to read its meaning here. Everything described is the "
            "past; none of it is a forecast or advice.</p>"
            f'<div class="src-grid">{items}</div>'
        )
        return page("Glossary", body, "/glossary")

    return [Route("/glossary", glossary_get)]
