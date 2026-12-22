"""Explore: why did it move, world events, macro series, prediction markets."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from starlette.requests import Request
from starlette.routing import Route

from ... import (
    basket,
    demo_sources,
    explain_plain,
    move_report,
    readable,
    registry,
)
from ... import demo as demo_mod
from ...checks import check_date, check_symbol
from ...connectors import ConnectorError
from ...service import explain_for
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..parts import (
    markets_html,
)
from ..results import events_html, series_html, why_html
from ..widgets import (
    esc,
    source_options,
)

MACRO_CHOICES = (
    "treasury:10Y-2Y",
    "treasury:10Y",
    "nyfed:SOFR",
    "nyfed:EFFR_TARGET_UPPER",
    "EXR/D.USD.EUR.SP00.A",
    "fng:crypto",
    "wikipedia:Bitcoin",
    "eurostat:INFL_EA",
)


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    read_form = ctx.read_form

    def series_options() -> str:
        return "".join(
            f'<option value="{esc(sid)}">{esc(readable.series_info(sid).label)}</option>'
            for sid in MACRO_CHOICES
        )

    async def explore(request: Request, result: str = "", status: int = 200):
        try:
            prof = prov.profile()
            known = [s for members in prof.watchlists.values() for s in members] + list(
                prof.symbols
            )
        except ValueError:
            known = []
        symbols = "".join(f'<option value="{esc(s)}">' for s in dict.fromkeys(known))
        first = known[0] if known else "MU"
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        try:  # a link from a big move arrives with the symbol; asking still needs a click
            asked = (
                check_symbol(request.query_params.get("symbol", ""))
                if request.query_params.get("symbol")
                else ""
            )
        except ValueError:
            asked = ""
        why = (
            f'<form method="post" action="/explore/explain#result" class="askform">{csrf()}'
            f'<label>Symbol<input name="symbol" required maxlength="20" placeholder="{esc(first)}" value="{esc(asked)}" '
            f'list="watched" autocomplete="off"></label><datalist id="watched">{symbols}</datalist>'
            f'<label>Day (optional; default: the latest day)<input name="date" type="date" max="{today}"></label>'
            f"<button>Explain the move</button></form>"
        )
        events = (
            f'<form method="post" action="/explore/events#result" class="askform">{csrf()}'
            f"<label>Where from<select name=source>{source_options(registry.specs('events'), 'usgs')}"
            f'</select></label><label>How many days back<input name="days" value="3"></label>'
            f"<button>Show events</button></form>"
        )
        macro = (
            f'<form method="post" action="/explore/macro#result" class="askform">{csrf()}'
            f"<label>Pick one<select name=series>{series_options()}</select></label>"
            f'<label>Or type a series id<input name="custom" maxlength="80" '
            f'placeholder="fred:UNRATE" autocomplete="off"></label>'
            f"<button>Show series</button></form>"
        )

        markets = (
            f'<form method="post" action="/explore/markets#result" class="askform">{csrf()}'
            '<label>Words, or a Kalshi series<input name="query" required minlength="2" '
            'maxlength="80" placeholder="fed rate" list="mkt" autocomplete="off"></label>'
            '<datalist id="mkt"><option value="fed rate"><option value="recession">'
            '<option value="bitcoin"><option value="KXFED"><option value="KXCPI"></datalist>'
            "<label>Source<select name=source>"
            + source_options(registry.specs("markets"), blank="Automatic", names=True)
            + "</select></label><button>Search markets</button></form>"
        )

        def card(anchor: str, title: str, hint: str, form: str) -> str:
            return (
                f'<div class="src" id="{anchor}"><div class="head"><h4>{esc(title)}</h4></div>'
                f"<p>{esc(hint)}</p>{form}</div>"
            )

        body = (
            "<h1>Explore</h1><p class=sub>Ask a question and the answer comes from live public "
            "sources; the first time it can take up to a minute. An answer describes what "
            "happened. It never proves why, and it is not advice.</p>"
            '<div class="src-grid ask">'
            + card(
                "why",
                "Why did it move?",
                "Was it big for this stock, the market, its peers, a filing or the news?",
                why,
            )
            + card(
                "events",
                "What is happening in the world?",
                "Earthquakes, storms and wildfires of the last days, with the biggest first.",
                events,
            )
            + card(
                "macro",
                "Macro and attention",
                "Interest rates, the yield curve, exchange rates, the crypto mood and what people look up.",
                macro,
            )
            + card(
                "markets",
                "What does the crowd expect?",
                "What traders bet on: Polymarket by words, Kalshi by a series name such as KXFED. "
                "Automatic uses Kalshi when the name starts with KX.",
                markets,
            )
            + "</div>"
            + (f'<div id="result">{result}</div>' if result else "")
        )
        return page("Explore", body, "/explore", status)

    async def explore_get(request: Request):
        symbol = request.query_params.get("symbol", "").strip()
        if symbol and request.query_params.get("run"):  # the "Why did it move?" links
            return await explain(
                request, symbol, request.query_params.get("date", "").strip() or None
            )
        return await explore(request)

    async def explore_explain(request: Request):
        data = await read_form(request)
        return await explain(
            request, data.get("symbol", "").strip(), data.get("date", "").strip() or None
        )

    def keep_answer(symbol: str, r, brief) -> bool:
        """Put the answer into the basket of the stock, so it can be read again later."""
        if not store_path().exists():
            return False
        st = Store(store_path())
        try:
            basket.record_why(st, symbol, explain_plain.story(brief, r.benchmark))
        finally:
            st.close()
        return True

    def build_report(r, brief):
        """The charts and bullets from the bars the question just stored (None without a store)."""
        if not store_path().exists():
            return None
        st = Store(store_path())
        try:
            return move_report.build(st, prov.profile(), r, brief)
        except (ValueError, KeyError):
            return None
        finally:
            st.close()

    async def explain(request: Request, symbol: str, date: str | None):
        try:
            symbol = check_symbol(symbol)
            if date:
                check_date(date)
            r, brief = await asyncio.to_thread(explain_for, prov, symbol, date)
            report = await asyncio.to_thread(build_report, r, brief)
            result = why_html(r, brief, report)
            kept = await asyncio.to_thread(keep_answer, symbol, r, brief)
            if kept:
                result += (
                    f'<p class="sub">Kept in <a href="/s/{esc(symbol)}/basket">the basket of '
                    f"{esc(symbol)}</a>, with today's date.</p>"
                )
            if demo_mod.is_demo():
                result = note(demo_sources.EXPLAIN_NOTE) + result
        except (ConnectorError, ValueError) as exc:
            return await explore(request, note(readable.failure_words(str(exc)), "err"), 400)
        return await explore(request, result)

    async def explore_events(request: Request):
        data = await read_form(request)
        source = data.get("source") or "usgs"
        try:
            days = max(1, min(int(data.get("days") or 3), 60))
            until = datetime.now(UTC)
            found = await asyncio.to_thread(
                lambda: prov.events(source).events(until - timedelta(days=days), until, 25)
            )
            result = events_html(found, source, days)
        except (ConnectorError, ValueError) as exc:
            return await explore(request, note(readable.failure_words(str(exc)), "err"), 400)
        return await explore(request, result)

    async def explore_macro(request: Request):
        data = await read_form(request)
        series = (data.get("custom") or data.get("series") or "").strip()
        try:
            source, name = registry.split_series(series)
            df = await asyncio.to_thread(lambda: prov.macro(source).series(name))
            result = series_html(series, df, source, name)
        except (ConnectorError, ValueError) as exc:
            return await explore(request, note(readable.failure_words(str(exc)), "err"), 400)
        return await explore(request, result)

    async def explore_markets(request: Request):
        data = await read_form(request)
        query = " ".join(data.get("query", "").split())
        source = data.get("source") or "auto"
        try:
            if not 2 <= len(query) <= 80:
                raise ValueError("The search text must be 2 to 80 characters.")
            known = [s.id for s in registry.specs("markets")]
            if source == "auto":
                source = "kalshi" if query.upper().startswith("KX") else "polymarket"
            if source not in known:
                raise ValueError(f"Unknown source {source!r}; choose from {', '.join(known)}.")
            found = await asyncio.to_thread(lambda: prov.markets(source).search(query, 8))
        except (ConnectorError, ValueError) as exc:
            return await explore(request, note(readable.failure_words(str(exc)), "err"), 400)
        return await explore(
            request, markets_html(found, f"Prediction markets ({source}): {query}")
        )

    return [
        Route("/explore", explore_get),
        Route("/explore/explain", explore_explain, methods=["POST"]),
        Route("/explore/events", explore_events, methods=["POST"]),
        Route("/explore/macro", explore_macro, methods=["POST"]),
        Route("/explore/markets", explore_markets, methods=["POST"]),
    ]
