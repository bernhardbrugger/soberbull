"""Search: find a stock by name or ticker without knowing the exact symbol.

`/search?q=` shows the matches among your own symbols and the US company list (the SEC's, free,
kept for a day) from local data. The worldwide matches come from Alpha Vantage `SYMBOL_SEARCH`:
one request, counted against the daily budget, only when you press the button; a repeated search
is served from the cache and costs nothing."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from urllib.parse import quote_plus

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import ask, cache, registry, search
from ... import demo as demo_mod
from ...connectors.base import ConnectorError
from ...connectors.lookup import clean_query
from ...readable import failure_words
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..search_view import (
    carry_note,
    carry_of,
    currency_note,
    empty_state,
    search_box,
    section,
    world_form,
)

SOURCE = "alphavantage"  # the budget a worldwide search is counted against


@dataclass
class Found:
    desk: list[search.Hit] = field(default_factory=list)
    us: list[search.Hit] = field(default_factory=list)
    world: list[search.Hit] = field(default_factory=list)
    own: set[str] = field(default_factory=set)
    problems: list[str] = field(default_factory=list)  # a source that could not answer, in words
    world_state: str = "ready"  # ready, cached or off
    world_why: str = ""


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    read_form = ctx.read_form

    def known_names(prof, companies: list[tuple[str, str]]) -> dict[str, str]:
        """What is known of the names of your own symbols: the profile's search text, the SEC
        list, then a stored company overview."""
        from ... import profile as profile_mod

        listed = {s: search.tidy(n) for s, n in companies}
        names: dict[str, str] = {}
        stored = Store(store_path()) if store_path().exists() else None
        try:
            for sym in search.mine(prof):
                name = profile_mod.resolve(prof, sym).query or listed.get(sym, "")
                if not name and stored is not None:
                    row = stored.latest_fundamentals(sym)
                    name = str((row or {}).get("data", {}).get("name") or "")
                names[sym] = name
        finally:
            if stored is not None:
                stored.close()
        return names

    def gather(query: str, world: bool) -> Found:
        """Everything a search shows. `world` asks Alpha Vantage (spends a request unless the
        answer is cached); otherwise only a stored answer is used."""
        found = Found()
        prof = prov.profile()
        own = search.mine(prof)
        found.own = set(own)
        companies: list[tuple[str, str]] = []
        try:
            companies = prov.filings().companies()
        except (ConnectorError, ValueError) as exc:
            found.problems.append(f"US company list: {failure_words(str(exc))}.")
        found.desk = search.desk_hits(query, own, known_names(prof, companies))
        found.us = search.company_hits(query, companies, set(own))
        spec = registry.get("lookup", "alphavantage-search")
        missing = registry.missing_settings(spec)
        if demo_mod.is_demo():
            found.world_state, found.world_why = "off", "Demo: worldwide search is switched off."
            return found
        if missing:
            found.world_state = "off"
            found.world_why = (
                "Worldwide search needs the Alpha Vantage key "
                '(<a href="/setup#key-ALPHAVANTAGE_API_KEY">Setup</a>; free).'
            )
            return found
        lookup = prov.lookup()
        limit = prof.collect.budgets.get(SOURCE)
        matches = lookup.cached(query)
        if matches is None and world:
            st = Store(store_path())
            try:
                if limit is not None and st.requests_today(SOURCE) >= limit:
                    raise ConnectorError(f"daily budget of {limit} requests for {SOURCE} used")
                before = cache.traffic()[1]
                try:
                    matches = lookup.find(query)
                finally:
                    if cache.traffic()[1] > before:  # only a real request spends the budget
                        st.count_request(SOURCE)
            finally:
                st.close()
        if matches is not None:
            found.world_state = "cached"
            found.world = search.world_hits(matches, found.own | {h.symbol for h in found.us})
        return found

    def render(
        query: str,
        found: Found | None,
        world_note: str = "",
        status: int = 200,
        carry: dict[str, str] | None = None,
    ):
        carry = carry or {}
        body = f"<h1>Find a stock</h1>{carry_note(carry)}{search_box(query, carry)}"
        body += world_note
        if found is None:
            return page("Find a stock", body + empty_state(), "/search", status)
        for problem in found.problems:
            body += note(problem, "err")
        shown = found.desk + found.us + found.world
        body += section("Your symbols", found.desk, csrf(), found.own, carry=carry)
        body += section("US-listed companies", found.us, csrf(), found.own, carry=carry)
        body += section(
            "Worldwide", found.world, csrf(), found.own, currency_note(found.world), carry
        )
        if not shown:
            body += empty_state(query)
        body += world_form(csrf(), query, found.world_state, found.world_why, carry)
        return page(f"Find {query}", body, "/search", status)

    async def search_get(request: Request):
        text = request.query_params.get("q", "")
        carry = carry_of(request.query_params.get)
        if not text.strip():
            return render("", None, carry=carry)
        if ask.looks_like_question(text):  # a question, not a company name
            return RedirectResponse(f"/ask?q={quote_plus(text[: ask.MAX_QUESTION])}", 303)
        try:
            query = clean_query(text)
        except ValueError as exc:
            return render(text[:60], None, note(str(exc), "err"), 400, carry)
        try:
            found = await asyncio.to_thread(gather, query, False)
        except ValueError as exc:
            return page("Find a stock", note(str(exc), "err"), "/search", 400)
        return render(query, found, carry=carry)

    async def search_world(request: Request):
        data = await read_form(request)
        carry = carry_of(data.get)
        try:
            query = clean_query(data.get("q", ""))
        except ValueError as exc:
            return render(data.get("q", "")[:60], None, note(str(exc), "err"), 400, carry)
        try:
            try:
                found = await asyncio.to_thread(gather, query, True)
            except ConnectorError as exc:  # a limit or a refusal: show the rest and say why
                found = await asyncio.to_thread(gather, query, False)
                reason = note(f"Worldwide search: {failure_words(str(exc))}.", "err")
                return render(query, found, reason, 502, carry)
        except ValueError as exc:  # the profile file does not load
            return page("Find a stock", note(str(exc), "err"), "/search", 400)
        return render(query, found, carry=carry)

    return [
        Route("/search", search_get),
        Route("/search/world", search_world, methods=["POST"]),
    ]
