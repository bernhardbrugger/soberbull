"""Scan: insider buying across the market, with how much was read."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from starlette.requests import Request
from starlette.routing import Route

from ... import scan as scan_mod
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..desk.render import level_html
from ..scan_view import (
    INTRO,
    answer_html,
    company_card,
    coverage_sentence,
    days_table,
    filing_days,
    filter_html,
    group_by_company,
    read_this_way,
)
from ..widgets import (
    esc,
)


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note

    async def scan_get(request: Request):
        try:
            prof = prov.profile()
        except ValueError as exc:
            return page("Scan", note(str(exc), "err"), "/scan", 400)
        head = (
            '<h1>Scan</h1><p class="sub">Insider trades across the whole US market, and how '
            "much of it was read.</p>"
        )
        if not store_path().exists():
            body = head + note("Nothing read yet. Run `soberbull scan sync` in a terminal.")
            return page("Scan", body, "/scan")
        now = datetime.now(UTC)
        st = Store(store_path())
        try:
            since = (now.date() - timedelta(days=30)).isoformat()
            cov = st.scan_coverage(since)
            results = [scan_mod.run_filter(st, flt, now, prof) for flt in scan_mod.PRESETS.values()]
        finally:
            st.close()
        first = results[0]
        companies = group_by_company(results)
        partly = not all(r.complete for r in results)
        if companies:
            cards = "".join(company_card(e) for e in companies)
            top = f'<div class="src-grid">{cards}</div>'
        else:
            top = note("No company meets any of the four filters in this window.")
        how = (
            '<p class="sub">Read more with <code>soberbull scan sync</code>, or set '
            "<code>scan = true</code> under <code>[collect]</code> in your profile so every "
            "collection (and <code>soberbull serve</code>) does it. Changing a filter's numbers "
            "is possible on the command line and is then counted as an exploratory variant.</p>"
        )
        body = (
            f"{head}"
            f"{level_html(1)}"
            f"{answer_html(companies, first.filter.window_days, first.listed, first.read, partly)}"
            f"{level_html(2)}<h2>Companies to look at</h2>{top}"
            f"{level_html(3)}<h2>The four filters</h2>"
            f'<div class="src-grid one">{"".join(filter_html(r) for r in results)}</div>'
            f"<h2>How much was read</h2>"
            f'<p class="sub">{esc(coverage_sentence(first.listed, first.read, first.missing_days, filing_days(cov["days"])))}</p>'
            f"{days_table(cov['days'])}"
            f"{level_html(4)}"
            f'<details class="src"><summary><b>What this scan is, and how to read it</b></summary>'
            f"<p>{esc(INTRO)}</p>{read_this_way()}</details>{how}"
        )
        return page("Scan", body, "/scan")

    return [
        Route("/scan", scan_get),
    ]
