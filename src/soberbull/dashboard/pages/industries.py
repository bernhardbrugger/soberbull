"""Your industries: the news of whole industries, how long their themes last and how much of your
portfolio is in them; plus choosing the industries. The SEC is asked for the industry codes of
your stocks only when you press the button; what it answered before is shown at once."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import demo as demo_mod
from ... import industry_news, industry_setup, registry
from ...checks import check_symbol
from ...connectors.base import ConnectorError
from ...readable import failure_words
from ...store import Store
from ...store import default_path as store_path
from ..context import Context, is_working
from ..industries_view import card_html
from ..widgets import esc


def fields_html(name: str, query: str, symbols: list[str], fixed: bool = False) -> str:
    named = (
        f'<input type="hidden" name="name" value="{esc(name)}">'
        if fixed
        else f'<label>Name<input name="name" required maxlength="40" value="{esc(name)}" '
        'placeholder="Semiconductors"></label>'
    )
    return (
        f'{named}<label>Headlines must name one of (comma)<input name="query" required minlength="3" '
        f'maxlength="240" value="{esc(query)}" placeholder="semiconductor, chip"></label>'
        f'<label>Stocks it concerns (comma)<input name="symbols" maxlength="400" '
        f'value="{esc(", ".join(symbols))}" placeholder="MU, NVDA" autocomplete="off"></label>'
    )


def edit_html(i: industry_news.Industry, csrf: str) -> str:
    return (
        f'<details class="manage"><summary>Change or remove {esc(i.label)}</summary>'
        f'<form method="post" action="/industries/save" class="formgrid">{csrf}'
        f"{fields_html(i.key, i.query, i.symbols, True)}<button>Save</button></form>"
        f'<form method="post" action="/industries/remove">{csrf}'
        f'<input type="hidden" name="name" value="{esc(i.key)}">'
        '<button class="ghost">Stop following it</button></form></details>'
    )


def proposals_html(found: list[industry_setup.Proposal], csrf: str) -> str:
    out = []
    for p in found:
        verb = "Add to" if p.exists else "Follow"
        name = industry_setup.label(p.name)
        out.append(
            f'<li class="tdcard"><b>{esc(name)}</b>'
            f'<span class="tdfacts">{esc(", ".join(p.new))} · SEC: {esc(p.official)}</span>'
            f'<form method="post" action="/industries/save">{csrf}'
            f'<input type="hidden" name="name" value="{esc(p.name)}">'
            f'<input type="hidden" name="symbols" value="{esc(", ".join(p.symbols))}">'
            f'<label>Headlines must name one of (comma)<input name="query" required minlength="3" maxlength="240" '
            f'value="{esc(p.query)}"></label><button>{verb} {esc(name)}</button></form></li>'
        )
    return f'<ul class="tdcards indnew" aria-label="Proposed industries">{"".join(out)}</ul>'


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    note = ctx.note

    def load(ask: bool, now: datetime):
        """(industries, proposals, why the SEC gave none, whether it can be asked)."""
        prof = prov.profile()
        found: list[industry_setup.Proposal] = []
        problem, can_ask = "", False
        if not industry_setup.stocks(prof):
            problem = "Add a stock on the Portfolio page first, or name an industry yourself."
        elif not demo_mod.is_demo() and registry.missing_settings(registry.get("industry", "sec")):
            problem = (
                "The SEC wants a contact address before it answers. Set SOBERBULL_CONTACT under "
                "Setup, or name an industry yourself."
            )
        else:
            can_ask = not ask
            try:
                found = industry_setup.propose(prof, prov.industry(), ask)
                if ask and not found:
                    problem = "The SEC names no further industry for your stocks."
            except (ConnectorError, ValueError) as exc:
                problem, can_ask = f"No proposal: {failure_words(str(exc))}.", True
        path = store_path()
        st = Store(path) if path.exists() else Store(":memory:")
        try:
            return industry_news.build(st, prof, now), found, problem, can_ask
        finally:
            st.close()

    async def show(request: Request, ask: bool = False, bad: str = ""):
        now = datetime.now(UTC)
        title = "<h1>Your industries</h1>"
        try:
            mine, proposals, problem, can_ask = await asyncio.to_thread(load, ask, now)
        except ValueError as exc:  # the profile file does not load
            return ctx.page("Your industries", title + note(str(exc), "err"), "/industries", 400)
        csrf = ctx.csrf()
        out = [
            title,
            '<p class="sub">Some news concern every company of an industry: a new rule, a '
            "shortage, a drop in demand. Here you see which themes stay in the news and how much "
            "of your portfolio they concern.</p>",
            ctx.flash(request),
            note(bad, "err") if bad else "",
        ]
        out += [
            f'<section class="tdcell indcell">{card_html(i, now)}{edit_html(i, csrf)}</section>'
            for i in mine
        ]
        if mine:
            out.append(f'<p class="meta">{esc(industry_news.NOTE)} Third-party text.</p>')
        out.append(f"<h2>{'Follow another one' if mine else 'Choose what to follow'}</h2>")
        if proposals:
            out.append(proposals_html(proposals, csrf))
        if problem:
            setup = "SOBERBULL_CONTACT" in problem
            link = ' <a href="/setup#key-SOBERBULL_CONTACT">Open Setup</a>' if setup else ""
            kind = "err" if problem.startswith("No proposal") else ""
            out.append(f'<div class="note {kind}" role="status">{esc(problem)}{link}</div>')
        if can_ask:
            out.append(
                f'<form method="post" action="/industries/find">{csrf}'
                "<button>Find the industries of my stocks</button></form>"
                '<p class="meta">Free. Asks the SEC for the industry code of each US stock you '
                "follow, one small request each, and keeps the answer for a month.</p>"
            )
        out.append(
            f'<details class="manage"{"" if mine or proposals else " open"}>'
            "<summary>Name one yourself</summary>"
            f'<form method="post" action="/industries/save" class="formgrid">{csrf}'
            f"{fields_html('', '', [])}<button>Follow it</button></form></details>"
        )
        busy = is_working(ctx.app) and request.method == "GET"
        return ctx.page(
            "Your industries", "".join(out), "/industries", 400 if bad else 200,
            refresh=4 if busy else 0, wide=True,
        )  # fmt: skip

    async def industries_get(request: Request):
        return await show(request)

    async def industries_find(request: Request):
        await ctx.read_form(request)
        return await show(request, ask=True)

    async def change(request: Request, action, msg: str):
        try:
            action(await ctx.read_form(request))
        except ValueError as exc:
            return await show(request, bad=str(exc))
        return RedirectResponse(f"/industries?msg={msg}", status_code=303)

    async def industries_save(request: Request):
        def save(data: dict[str, str]) -> None:
            symbols = [
                check_symbol(x.strip()) for x in data.get("symbols", "").split(",") if x.strip()
            ]
            industry_setup.save(data.get("name", ""), data.get("query", ""), symbols)

        return await change(request, save, "industry-saved")

    async def industries_remove(request: Request):
        def drop(data: dict[str, str]) -> None:
            industry_setup.remove(data.get("name", ""))

        return await change(request, drop, "industry-removed")

    return [
        Route("/industries", industries_get),
        Route("/industries/find", industries_find, methods=["POST"]),
        Route("/industries/save", industries_save, methods=["POST"]),
        Route("/industries/remove", industries_remove, methods=["POST"]),
    ]
