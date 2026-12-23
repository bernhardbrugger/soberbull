"""Voices: who else spoke about or traded your stocks, and whether they have been right. The page
reads the store; switching a source on writes one line of your profile and fetches it once."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import collector, profile, registry, setup_plain, voices
from ... import demo as demo_mod
from ...store import Store
from ...store import default_path as store_path
from .. import voices_view as view
from ..context import Context, is_working
from ..widgets import chip, esc

HERE = "/voices"
ABOUT = {
    "capitol-street-bets": "Stock trades that members of the US Congress disclosed. Free, no key.",
}


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    note = ctx.note

    def load(now: datetime) -> voices.Voices:
        prof = prov.profile()
        path = store_path()
        st = Store(path) if path.exists() else Store(":memory:")
        try:
            return voices.build(st, prof, now)
        finally:
            st.close()

    def source_html(name: str, on: bool) -> str:
        missing = [] if demo_mod.is_demo() else registry.missing_settings(
            registry.get("voices", name)
        )  # fmt: skip
        if missing:
            act = f'<a class="button" href="/setup#key-{esc(missing[0])}">Set it up</a>'
            state = chip("needs its address")
        else:
            act = (
                f'<form method="post" action="/voices/switch">{ctx.csrf()}'
                f'<input type="hidden" name="source" value="{esc(name)}">'
                f'<input type="hidden" name="on" value="{"" if on else "1"}">'
                f"<button{' class=ghost' if on else ''}>Switch {'off' if on else 'on'}</button>"
                "</form>"
            )
            state = chip("on", "ok") if on else chip("off")
        return (
            f"<li><b>{esc(setup_plain.display(name))}</b> {state}"
            f"<small>{esc(ABOUT[name])}</small>{act}</li>"
        )

    async def voices_get(request: Request, bad: str = ""):
        title = "<h1>Voices</h1>"
        try:
            v = await asyncio.to_thread(load, datetime.now(UTC))
        except ValueError as exc:  # the profile file does not load
            return ctx.page("Voices", title + note(str(exc), "err"), HERE, 400)
        busy = is_working(ctx.app) and request.method == "GET"
        sources = "".join(source_html(s, s in v.sources) for s in profile.VOICE_SOURCES)
        sources = (
            f'<section class="tdcell" id="sources"><h2>Where they come from</h2>'
            f'<ul class="vosrc">{sources}</ul></section>'
        )
        head = (
            f'{title}<p class="sub">Who else spoke about or traded your stocks, and what the '
            f"price did after everyone could know.</p>{ctx.flash(request)}"
            f"{note(bad, 'err') if bad else ''}"
        )
        if not v.stored:
            empty = (
                "Nothing has arrived yet. The Runs page says what came and what failed."
                if v.sources
                else "Switch on a source to see who else is in your stocks."
            )
            link = ' <a href="/runs">Open Runs</a>' if v.sources else ""
            body = f'{head}<div class="note">{esc(empty)}{link}</div>{sources}{view.how_html()}'
        else:
            stocks = "".join(view.stock_html(s) for s in v.stocks) or (
                '<section class="tdcell"><p class="sub">The names on your lists were not among '
                "them. This page fills as new voices arrive.</p></section>"
            )
            body = (
                f'{head}<p class="tdline">{esc(voices.headline(v))}</p>'
                f'<div class="vogrid"><div>{stocks}</div>'
                f"<div>{view.records_html(v.records)}{view.names_html(v.names)}{sources}</div></div>"
                f"{view.how_html()}"
            )
        return ctx.page(
            "Voices", body, HERE, 400 if bad else 200, refresh=4 if busy else 0, wide=True
        )

    async def switch(request: Request):
        data = await ctx.read_form(request)
        if demo_mod.is_demo():
            return RedirectResponse(f"{HERE}?msg=demo-off", status_code=303)
        on = data.get("on") == "1"
        try:
            profile.set_voice(data.get("source", ""), on)
        except ValueError as exc:
            return await voices_get(request, str(exc))
        if not on:
            return RedirectResponse(f"{HERE}?msg=voice-off", status_code=303)
        if collector.is_running():
            return RedirectResponse(f"{HERE}?msg=voice-later", status_code=303)

        def work() -> None:
            try:
                collector.collect_now(prov, what=("voices",))
            except Exception:  # the Runs page has the details; the thread must not die loudly
                pass

        thread = threading.Thread(target=work, name="soberbull-voices", daemon=True)
        ctx.app.state.collect_thread = thread
        thread.start()
        return RedirectResponse(f"{HERE}?msg=voice-on", status_code=303)

    return [
        Route(HERE, voices_get),
        Route(f"{HERE}/switch", switch, methods=["POST"]),
    ]
