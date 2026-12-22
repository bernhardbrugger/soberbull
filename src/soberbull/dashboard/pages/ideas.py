"""Ideas: names you do not follow yet, by seven fixed checks, and how past ideas did. The page
reads the store; the button asks the SEC for more insider reports in the background."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import collector, ideas, profile, registry
from ... import demo as demo_mod
from ...store import Store
from ...store import default_path as store_path
from ..context import Context, is_working
from ..ideas_view import card_html, rules_html, track_html
from ..widgets import esc

WHAT = ("scan", "ideas")


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    note = ctx.note

    def load(now: datetime) -> tuple[ideas.Ideas, bool]:
        prof = prov.profile()
        path = store_path()
        st = Store(path) if path.exists() else Store(":memory:")
        try:
            return ideas.build(st, prof, now), prof.collect.scan
        finally:
            st.close()

    def start_html(d: ideas.Ideas, on: bool) -> str:
        """The one next step: a missing contact address, or the button that reads more."""
        if d.listed and d.read >= d.listed and on:
            return ""
        if not demo_mod.is_demo() and registry.missing_settings(registry.get("scan", "sec")):
            return (
                '<div class="note">The SEC wants a contact address before it answers. '
                '<a href="/setup#key-SOBERBULL_CONTACT">Set SOBERBULL_CONTACT in Setup</a></div>'
            )
        daily = "" if on else " It is then part of every collection."
        return (
            f'<form method="post" action="/ideas/read">{ctx.csrf()}'
            f"<button>{'Read more insider reports' if d.listed else 'Read insider reports'}"
            "</button></form>"
            '<p class="meta">Free. Reads up to 300 reports from the SEC, which takes a few '
            f"minutes, then prices for the names on the list.{daily}</p>"
        )

    async def ideas_get(request: Request, bad: str = ""):
        title = "<h1>Ideas</h1>"
        try:
            d, on = await asyncio.to_thread(load, datetime.now(UTC))
        except ValueError as exc:  # the profile file does not load
            return ctx.page("Ideas", title + note(str(exc), "err"), "/ideas", 400)
        busy = is_working(ctx.app) and request.method == "GET"
        csrf = ctx.csrf()
        cards = "".join(card_html(i, csrf) for i in d.found)
        empty = ideas.empty_words(d)
        cut = (
            f" The first {len(d.found)} of {d.companies} companies."
            if d.companies > len(d.found)
            else ""
        )
        body = (
            f'{title}<p class="sub">Names you do not follow yet, where insiders put in their own '
            "money. Ordered by seven fixed checks, not by how far a price jumped.</p>"
            f"{ctx.flash(request)}{note(bad, 'err') if bad else ''}"
            f"{note(empty) if empty else ''}"
            f'<div class="idgrid">{cards}</div>'
            f'<p class="meta">{esc(ideas.coverage_words(d) + cut) if d.listed else ""}</p>'
            f"{'' if busy else start_html(d, on)}"
            f"<h2>How past ideas did</h2>{track_html(d.track)}{rules_html()}"
        )
        return ctx.page(
            "Ideas", body, "/ideas", 400 if bad else 200, refresh=4 if busy else 0, wide=True
        )

    async def ideas_read(request: Request):
        await ctx.read_form(request)
        if demo_mod.is_demo():
            return RedirectResponse("/ideas?msg=demo-off", status_code=303)
        if collector.is_running():
            return RedirectResponse("/ideas?msg=busy", status_code=303)
        try:
            if not prov.profile().collect.scan:
                profile.set_scan(True)
        except ValueError as exc:
            return await ideas_get(request, str(exc))

        def work() -> None:
            try:
                collector.collect_now(prov, what=WHAT)
            except Exception:  # the Runs page has the details; the thread must not die loudly
                pass

        thread = threading.Thread(target=work, name="soberbull-ideas", daemon=True)
        ctx.app.state.collect_thread = thread
        thread.start()
        return RedirectResponse("/ideas?msg=ideas-reading", status_code=303)

    return [
        Route("/ideas", ideas_get),
        Route("/ideas/read", ideas_read, methods=["POST"]),
    ]
