"""The application: the shared context, the pages, the guard."""

from __future__ import annotations

import secrets

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from .. import ui_prefs
from ..providers import Providers
from .context import PAGES, make_context
from .guard import Guard
from .pages import (
    analysis,
    ask,
    assistant,
    basket,
    brief,
    daily,
    desk,
    explore,
    glossary,
    hypotheses,
    ideas,
    industries,
    journal,
    lab,
    lab_scripts,
    more,
    outlook,
    overview,
    peers,
    portfolio,
    portfolio_import,
    profile,
    runs,
    scan,
    search,
    setup,
    symbol,
    today,
    voices,
)


def create_app(
    token: str | None = None, port: int = 8765, providers: Providers | None = None
) -> Starlette:
    token = token or secrets.token_urlsafe(32)
    ctx = make_context(token, providers)
    read_form = ctx.read_form

    async def layout_set(request: Request):
        data = await read_form(request)
        back = data.get("next", "/")
        ui_prefs.save({k: data[k] for k in ui_prefs.OPTIONS if k in data})
        return RedirectResponse(back if back in PAGES else "/", status_code=303)

    async def forbidden(request: Request, exc: Exception):
        return Response("Bad form token.", status_code=403)

    routes: list[Route] = []
    for module in (
        overview,
        brief,
        desk,
        setup,
        profile,
        peers,
        hypotheses,
        ideas,
        industries,
        explore,
        assistant,
        glossary,
        runs,
        portfolio,
        portfolio_import,
        analysis,
        search,
        scan,
        journal,
        basket,
        daily,
        ask,
        today,
        more,
        outlook,
        voices,
        lab_scripts,  # before lab: /lab/scripts is no ticker
        lab,
        symbol,
    ):
        routes += module.routes(ctx)
    routes.append(Route("/layout", layout_set, methods=["POST"]))
    app = Starlette(
        routes=routes,
        middleware=[Middleware(Guard, token=token, port=port)],
        exception_handlers={PermissionError: forbidden},
    )
    ctx.app = app
    app.state.token = token
    app.state.port = port
    return app


def run(port: int = 8765, open_browser: bool = True, providers: Providers | None = None) -> None:
    import uvicorn

    token = secrets.token_urlsafe(32)
    app = create_app(token, port, providers)
    url = f"http://127.0.0.1:{port}/?token={token}"
    print("soberbull dashboard (this machine only, Ctrl+C to stop)")
    print(url)
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
