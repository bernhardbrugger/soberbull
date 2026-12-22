"""Similar companies: `/peers?symbol=MU` shows the ones a stock is compared with and proposes
others from its SEC industry. The SEC is asked only when you press the button (a stored answer is
shown at once), and nothing is written to your profile before you save a choice."""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import demo as demo_mod
from ... import onboard, peers, registry
from ... import profile as profile_mod
from ...checks import check_symbol
from ...connectors.base import ConnectorError
from ...readable import failure_words
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..widgets import avatar, chip, esc

PICK = "pick-"  # a ticked company is a form field of its own: pick-NVDA


def candidate_html(c: peers.Candidate) -> str:
    ticked = " checked" if c.picked else ""
    return (
        f'<li><label class="check peer"><input type="checkbox" name="{PICK}{esc(c.symbol)}" '
        f'value="1"{ticked}>{avatar(c.symbol)}<span class="peername"><b>{esc(c.symbol)}</b> '
        f"{esc(c.name)}<small>{esc(peers.facts(c))}</small></span></label></li>"
    )


def choose_html(s: peers.Suggestion, csrf: str) -> str:
    """The form: proposed (or current) companies to tick and one field for any other ticker."""
    rows = "".join(candidate_html(c) for c in s.candidates)
    listed = f'<ul class="list peerlist" aria-label="Companies to choose">{rows}</ul>'
    return (
        f'<form method="post" action="/peers/save">{csrf}'
        f'<input type="hidden" name="symbol" value="{esc(s.symbol)}">{listed if rows else ""}'
        '<div class="f stackf"><label>Other tickers (comma)'
        '<input name="other" maxlength="80" placeholder="NVDA, AMD" autocomplete="off"></label>'
        f"<button>Save, up to {profile_mod.MAX_PEERS}</button></div></form>"
        f'<p class="meta">{esc(peers.cost_words(s))}</p>'
    )


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    note = ctx.note

    def load(symbol: str, ask: bool) -> tuple[peers.Suggestion, str, bool]:
        """(proposal, why the SEC gave no answer, whether it can still be asked)."""
        prof = prov.profile()
        found, problem, can_ask = None, "", False
        if onboard.is_crypto(symbol):
            problem = "Coins have no SEC industry. Type the pairs you want to compare with."
        elif not demo_mod.is_demo() and registry.missing_settings(registry.get("industry", "sec")):
            problem = (
                "The SEC wants a contact address before it answers. Set SOBERBULL_CONTACT under "
                "Setup, then look up the industry here."
            )
        else:
            source = prov.industry()
            can_ask = not ask
            if ask or source.known(symbol):
                try:
                    found, can_ask = source.industry(symbol), False
                except (ConnectorError, ValueError) as exc:
                    problem, can_ask = f"No proposal: {failure_words(str(exc))}.", True
        path = store_path()
        st = Store(path) if path.exists() else None
        try:
            return peers.suggest(st, prof, symbol, found), problem, can_ask
        finally:
            if st is not None:
                st.close()

    async def show(request: Request, symbol: str, ask: bool = False, bad: str = ""):
        try:
            sym = check_symbol(symbol)
            s, problem, can_ask = await asyncio.to_thread(load, sym, ask)
        except ValueError as exc:
            body = f"<h1>Similar companies</h1>{note(str(exc), 'err')}"
            return ctx.page("Similar companies", body, "/profile", 400)
        now = " ".join(chip(p) for p in s.current)
        head = (
            f"<h1>Similar companies of {esc(sym)}</h1>"
            '<p class="sub">They tell a move of the whole group from a move of this stock alone: '
            "Today compares each large move with what they did on the same day.</p>"
            f"{ctx.flash(request)}{note(bad, 'err') if bad else ''}"
            f'<p class="chips">Compared with now: {now or "none yet"}</p>'
        )
        parts = []
        if s.industry:
            parts.append(
                f'<h2>{esc(s.industry)}</h2><p class="sub">{esc(peers.origin_words(s))}</p>'
            )
        elif problem:
            setup = "SOBERBULL_CONTACT" in problem
            link = ' <a href="/setup#key-SOBERBULL_CONTACT">Open Setup</a>' if setup else ""
            parts.append(f'<div class="note" role="status">{esc(problem)}{link}</div>')
        if can_ask:
            parts.append(
                f'<form method="post" action="/peers/find" class="f">{ctx.csrf()}'
                f'<input type="hidden" name="symbol" value="{esc(sym)}">'
                "<button>Find them at the SEC</button></form>"
                '<p class="meta">Free. Asks for the industry of this company and who else is in '
                "it; a large industry takes a while the first time, then the answer is kept for "
                "a month.</p>"
            )
        parts.append(f"<h2>Choose</h2>{choose_html(s, ctx.csrf())}")
        parts.append(
            '<p class="meta">An industry code is a rough label and not proof that two companies '
            "are alike. Moving together describes the past.</p>"
            f'<p class="updaterow"><a class="button ghost" href="/s/{esc(sym)}">{esc(sym)}</a>'
            '<a class="button ghost" href="/today">Today</a></p>'
        )
        status = 400 if bad else 200
        return ctx.page(f"Similar companies of {sym}", head + "".join(parts), "/profile", status)

    async def peers_get(request: Request):
        return await show(request, request.query_params.get("symbol", ""))

    async def peers_find(request: Request):
        data = await ctx.read_form(request)
        return await show(request, data.get("symbol", ""), ask=True)

    async def peers_save(request: Request):
        data = await ctx.read_form(request)
        symbol = data.get("symbol", "")
        chosen = [k.removeprefix(PICK) for k in data if k.startswith(PICK)]
        chosen += [x.strip() for x in data.get("other", "").split(",") if x.strip()]
        try:
            for x in chosen:
                check_symbol(x)
            sym = check_symbol(symbol)
            profile_mod.set_peers(sym, chosen)
        except ValueError as exc:
            return await show(request, symbol, bad=str(exc))
        return RedirectResponse(f"/peers?symbol={sym}&msg=peers-set", status_code=303)

    return [
        Route("/peers", peers_get),
        Route("/peers/find", peers_find, methods=["POST"]),
        Route("/peers/save", peers_save, methods=["POST"]),
    ]
