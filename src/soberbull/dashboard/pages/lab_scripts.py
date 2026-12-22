"""Your own scripts in the lab: switch, save, delete and run.

Every action here is a POST that carries the dashboard's form token (and passes its origin
check), needs the switch to be on and is refused in the demo. Nothing runs on a page load."""

from __future__ import annotations

import asyncio
import hmac

from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.routing import Route

from ... import demo, lab_scripts, script_report
from ...checks import check_symbol
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..script_view import manage_html, result_html
from ..widgets import esc


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note
    csrf = ctx.csrf

    def manage(message: str = "", status: int = 200):
        body = message + manage_html(csrf(), lab_scripts.listing(), demo.is_demo())
        return page("Your scripts", body, "/", status)

    async def form(request: Request):
        """The form of a POST with its token checked (a file may come with it)."""
        data = await request.form()
        if not hmac.compare_digest(str(data.get("csrf", "")), ctx.csrf_token()):
            raise PermissionError("bad form token")
        return data

    def refused(message: str):
        return manage(note(message, "err"), 403)

    async def scripts_get(request: Request):
        return manage()

    async def switch(request: Request):
        try:
            data = await form(request)
        except PermissionError:
            return page(
                "Scripts",
                note("The form token did not match. Reload and try again.", "err"),
                "/",
                403,
            )
        if demo.is_demo():
            return refused("Scripts are switched off in the demo.")
        on = data.get("on") == "1"
        if on and data.get("understood") != "yes":
            return manage(
                note("Tick the box to say you understand what a script can do.", "err"), 400
            )
        lab_scripts.set_enabled(on)
        return manage(note("Scripts are on." if on else "Scripts are off.", "good"))

    async def save(request: Request):
        try:
            data = await form(request)
        except PermissionError:
            return page(
                "Scripts",
                note("The form token did not match. Reload and try again.", "err"),
                "/",
                403,
            )
        if demo.is_demo() or not lab_scripts.enabled():
            return refused("Scripts are off. Switch them on first.")
        upload = data.get("file")
        raw_name = str(data.get("name", "")).strip()
        try:
            if isinstance(upload, UploadFile) and upload.filename:
                blob = await upload.read(lab_scripts.MAX_BYTES + 1)
                raw_name = raw_name or upload.filename
            else:
                blob = str(data.get("code", "")).encode("utf-8")
            saved = lab_scripts.save(raw_name, blob)
        except lab_scripts.ScriptError as exc:
            return manage(note(str(exc), "err"), 400)
        return manage(note(f"Saved {saved.name} (version {saved.sha}).", "good"))

    async def delete(request: Request):
        try:
            data = await form(request)
            lab_scripts.delete(str(data.get("name", "")))
        except PermissionError:
            return page(
                "Scripts",
                note("The form token did not match. Reload and try again.", "err"),
                "/",
                403,
            )
        except lab_scripts.ScriptError as exc:
            return manage(note(str(exc), "err"), 400)
        return manage(note("Deleted.", "good"))

    def work(sym: str, name: str):
        st = Store(store_path())
        try:
            rep = script_report.judge(st, prov.profile(), sym, name)
            looks = script_report.record_look(st, rep) if rep is not None else 0
            return rep, looks
        finally:
            st.close()

    async def run(request: Request):
        try:
            data = await form(request)
            sym = check_symbol(request.path_params["symbol"])
        except PermissionError:
            return page(
                "Scripts",
                note("The form token did not match. Reload and try again.", "err"),
                "/",
                403,
            )
        except ValueError as exc:
            return page("Lab", note(str(exc), "err"), "/", 400)
        if demo.is_demo() or not lab_scripts.enabled():
            return refused("Scripts are off. Switch them on first.")
        back = f'<p class="sub"><a href="/lab/{esc(sym)}">Back to the lab of {esc(sym)}</a></p>'
        if not store_path().exists():
            return page("Your script", note("Nothing is stored yet.", "err") + back, "/", 400)
        try:
            rep, looks = await asyncio.to_thread(work, sym, str(data.get("name", "")))
        except lab_scripts.ScriptError as exc:
            return page("Your script", note(str(exc), "err") + back, "/", 400)
        if rep is None:
            msg = note(f"No prices of {sym} are stored yet. Refresh data first.")
            return page("Your script", msg + back, "/")
        return page(f"Script on {sym}", result_html(rep, looks) + back, "/")

    return [
        Route("/lab/scripts", scripts_get),
        Route("/lab/scripts/switch", switch, methods=["POST"]),
        Route("/lab/scripts/save", save, methods=["POST"]),
        Route("/lab/scripts/delete", delete, methods=["POST"]),
        Route("/lab/{symbol}/run", run, methods=["POST"]),
    ]
