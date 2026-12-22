"""Runs: what the collector did, and a Collect now button."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import (
    collector,
    readable,
)
from ... import demo as demo_mod
from ...store import Store
from ...store import default_path as store_path
from .. import freshness
from ..context import Context, is_working
from ..widgets import (
    chip,
    esc,
)


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    flash = ctx.flash
    read_form = ctx.read_form

    async def runs_get(request: Request):
        now = datetime.now(UTC)
        body = (
            "<h1>Runs</h1><p class=sub>Each time soberbull fetched data into your local store, "
            "and what went wrong.</p>"
        )
        body += flash(request)
        if collector.is_running():
            body += note("A collection is running right now.")
        runs: list[dict] = []
        items: dict[int, list[dict]] = {}
        info: dict = {}
        if store_path().exists():
            st = Store(store_path())
            try:
                runs = st.recent_runs(10)
                for r in runs:
                    items[r["id"]] = [i for i in st.run_items(r["id"]) if i["status"] != "ok"]
                info = st.info()
            finally:
                st.close()
        last = runs[0] if runs else None
        body += note(
            readable.run_story(last, items.get(last["id"], []) if last else [], now),
            "good" if last and not last["failed"] else "",
        )
        sched = getattr(ctx.app.state, "schedule", None)
        if sched:
            done = f" Last scheduled run: {sched.last_result}." if sched.last_result else ""
            body += note(
                f"Collecting by itself: {sched.describe()}. Next run "
                f"{sched.next_run():%a %d %b, %H:%M}.{done}",
                "good",
            )
        else:
            body += note(
                "Nothing collects by itself right now. To collect every morning, start "
                '`soberbull serve --at 07:30` (or set at = "07:30" under [collect] in your '
                "profile)."
            )
        body += (
            f'<form method="post" action="/runs/start" class="f">{csrf()}'
            "<button>Collect now</button> <span class=sub>Fetches prices, news, filings and "
            "insider trades for everything on your watchlists, plus the world events and economic "
            "series you listed. Free plans have daily limits; they are respected.</span></form>"
        )
        rows = ""
        for r in runs:
            problems = items[r["id"]]
            detail = "".join(
                f'<div title="{esc(i["detail"])}"><b>'
                f"{esc(readable.target_words(i['kind'], i['source'], i['target']))}</b>: "
                f"{esc(readable.failure_words(i['detail']))}</div>"
                for i in problems[:12]
            )
            if len(problems) > 12:
                detail += f'<div class="meta">and {len(problems) - 12} more</div>'
            result = chip(f"{r['ok']} worked", "ok")
            if r["failed"]:
                result += " " + chip(f"{r['failed']} failed", "bad")
            if r["skipped"]:
                result += " " + chip(f"{r['skipped']} left out (daily limit)")
            kinds = ", ".join(readable.KIND_NAMES.get(k, k) for k in str(r["what"]).split(",") if k)
            rows += (
                f'<tr><td title="{esc(r["started"])}">{esc(readable.ago(r["started"], now))}'
                f'<div class="meta">{esc(r["started"][:16].replace("T", " "))} UTC</div></td>'
                f"<td>{esc(kinds[:1].upper() + kinds[1:])}</td><td>{result}</td>"
                f"<td>{detail or '<span class=sub>nothing went wrong</span>'}</td></tr>"
            )
        body += "<h2>Recent collections</h2>" + (
            '<div class="tablewrap"><table><tr><th>When</th><th>What was fetched</th>'
            f"<th>Result</th><th>What went wrong</th></tr>{rows}</table></div>"
            if rows
            else "<p class=sub>None yet. Press Collect now, or schedule one with "
            "<code>soberbull schedule</code>.</p>"
        )
        if info:
            facts = "".join(
                f"<tr><td>{esc(label)}</td><td>{esc(text)}</td></tr>"
                for label, text in readable.store_rows(info)
            )
            body += (
                "<h2>What is in your local store</h2>"
                f'<div class="tablewrap"><table>{facts}</table></div>'
            )
        return page("Runs", body, "/runs", refresh=4 if is_working(ctx.app) else 0)

    async def runs_start(request: Request):
        data = await read_form(request)
        back = freshness.local_target(data.get("next", ""), "/runs")  # never an outside address
        if demo_mod.is_demo():
            return RedirectResponse(freshness.with_message(back, "demo-off"), status_code=303)
        if collector.is_running():
            return RedirectResponse(freshness.with_message(back, "busy"), status_code=303)
        try:
            targets = collector.plan(prov.profile())
        except ValueError as exc:
            return page("Runs", f"<h1>Runs</h1>{note(str(exc), 'err')}", "/runs", 400)
        if not targets:
            return RedirectResponse(freshness.with_message(back, "empty"), status_code=303)

        def work():
            try:
                collector.collect_now(prov)
            except (
                Exception
            ):  # the run log in the store has the details; the thread must not die loudly
                pass

        thread = threading.Thread(target=work, name="soberbull-collect", daemon=True)
        ctx.app.state.collect_thread = thread
        thread.start()
        return RedirectResponse(freshness.with_message(back, "started"), status_code=303)

    return [
        Route("/runs", runs_get),
        Route("/runs/start", runs_start, methods=["POST"]),
    ]
