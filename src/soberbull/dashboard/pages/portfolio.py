"""Portfolio: what you hold, how it behaved, and adding tickers and positions."""

from __future__ import annotations

import threading
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import (
    collector,
    commands,
    daily,
    fx,
    morning,
    onboard,
)
from ... import demo as demo_mod
from ... import profile as profile_mod
from ...analytics.portfolio import summary_lines as portfolio_lines
from ...readable import signed
from ...setup_plain import display
from ...store import Store
from ...store import default_path as store_path
from ..context import Context, is_working
from ..currency_view import (
    BASE_CHOICES,
    conversion_note,
    currency_box,
    position_select,
    quoted_in,
    unconverted_note,
)
from ..daily_view import teaser
from ..desk.render import level_html
from ..hero import DEFAULT_RANGE, RANGES, hero_html, tone
from ..parts import (
    tiers_html,
)
from ..ticker_jobs import jobs_html, outcome_line
from ..widgets import (
    chip,
    corr_grid,
    esc,
    kpi,
    share_rows,
)
from .portfolio_import import fetch_button, import_box


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    flash = ctx.flash
    read_form = ctx.read_form

    def money(value: float, cur: str, signed: bool = False) -> str:
        return f"{value:+,.0f} {cur}" if signed else f"{value:,.0f} {cur}"

    def price_cell(h) -> str:
        """The price as quoted; a foreign one shows its currency (the value is converted)."""
        if not h.currency:
            return f"{h.price:,.2f}"
        return f'{h.local_price:,.2f} <span class="muted">{esc(h.currency)}</span>'

    def signed_span(value: float, text: str) -> str:
        return f'<span class="{"pos" if value > 0 else "neg" if value < 0 else ""}">{text}</span>'

    def ticker_jobs() -> str:
        """The last batch of added tickers and what their first collection did, kept in memory
        so the page you are sent back to can show progress instead of a bare 'saved'."""
        jobs = getattr(ctx.app.state, "ticker_jobs", [])
        return jobs_html(jobs, budget_lines(), fetch_button(csrf())) if jobs else ""

    def budget_lines() -> list[str]:
        """How much of each limited source's daily budget is used today (only those in use)."""
        if not store_path().exists():
            return []
        try:
            budgets = prov.profile().collect.budgets
        except ValueError:
            return []
        st = Store(store_path())
        try:
            used = {name: st.requests_today(name) for name in budgets}
        finally:
            st.close()
        return [
            f"{display(name)} today: {used[name]} of {budgets[name]} requests used."
            for name in budgets
            if used[name]
        ]

    def start_rate_fetch() -> None:
        """Fetch the ECB's rates in the background when what you hold needs them (the page then
        reloads itself while the collection lock is held). Nothing in the demo, no-op without
        a foreign holding; a collection that is already running will have to be waited for."""
        if demo_mod.is_demo():
            return
        try:
            prof = prov.profile()
        except ValueError:
            return
        targets = [
            collector.Target("macro", fx.PROVIDER, fx.series_id(cur)) for cur in fx.needed(prof)
        ]
        if not targets:
            return

        def work() -> None:
            try:
                with collector.collect_lock():
                    st = Store(store_path())
                    try:
                        collector.run(prov, prof, targets, st)
                    finally:
                        st.close()
            except collector.CollectorBusy:
                pass  # the running collection fetches them too (they are part of its plan)

        threading.Thread(target=work, daemon=True).start()

    def start_ticker_fetch(setups: list[onboard.TickerSetup]) -> None:
        jobs = [
            {
                "symbol": s.symbol,
                "state": "fetching",
                "setup": s.describe(),
                "outcomes": [],
                "missing": [],
                "done": 0,
                "total": 0,
            }
            for s in setups
        ]
        ctx.app.state.ticker_jobs = jobs

        by_symbol = {job["symbol"]: job for job in jobs}

        def progress(symbol: str, report: onboard.FetchReport) -> None:
            job = by_symbol[symbol]
            job["done"], job["total"] = len(report.outcomes), report.expected
            job["outcomes"] = [outcome_line(o) for o in report.outcomes]

        def work():
            try:
                reports = onboard.collect_tickers(
                    prov, [s.symbol for s in setups], store_path(), progress
                )
            except collector.CollectorBusy:
                for job in jobs:
                    job["state"] = "busy"
                return
            except Exception as exc:  # the job cards say so; the thread must not die loudly
                detail = str(exc).strip()
                for job in jobs:
                    job["state"] = "error"
                    job["outcomes"] = [
                        f"{type(exc).__name__}: {detail[:160]}" if detail else type(exc).__name__
                    ]
                return
            for symbol, report in reports.items():
                job = by_symbol[symbol]
                job["outcomes"] = [outcome_line(o) for o in report.outcomes]
                job["missing"] = report.missing_settings
                job["done"], job["total"] = len(report.outcomes), report.expected
                job["state"] = report.status

        thread = threading.Thread(target=work, name="soberbull-ticker-fetch", daemon=True)
        ctx.app.state.ticker_thread = thread
        thread.start()

    async def portfolio_page(request: Request, result: str = "", status: int = 200):
        try:
            prof = prov.profile()
        except ValueError as exc:
            return page("Portfolio", note(str(exc), "err"), "/portfolio", 400)
        held = prof.portfolio
        cur = held.currency
        form = (
            '<div class="src"><b>Add a position — or just a ticker to watch</b>'
            f'<form method="post" action="/portfolio/add" class="formgrid">{csrf()}'
            '<label>Symbols<input name="symbol" required maxlength="200" '
            'placeholder="MU, NVDA, BTCUSDT"></label>'
            '<label>Shares (single ticker)<input name="shares" inputmode="decimal" '
            'placeholder="optional"></label>'
            '<label>Average price paid<input name="cost" inputmode="decimal" '
            'placeholder="optional, for gains"></label>'
            f"<label>Quoted in{position_select(None, '')}</label>"
            '<label>Watchlist<input name="watchlist" value="portfolio" maxlength="40"></label>'
            '<label class="check"><input type="checkbox" name="fetch" value="1" checked> '
            "Fetch all its data now</label>"
            "<button>Add ticker</button></form>"
            '<p class="sub">Several symbols at once: separate them with commas. Each gets settings '
            "that fit it (equities: news, SEC filings and insider trades; crypto pairs: Binance) "
            "and is fetched right away; a source that still needs a key is named in the result."
            "</p>"
            '<p class="sub">Stored in your profile file on this machine only. Shares, price paid '
            "and the currency belong to one ticker. Values are shown in "
            f'{esc(cur)} (<a href="#currency">change</a>); a price quoted in another currency is '
            "converted with the ECB's daily rates.</p></div>"
        ) + import_box(csrf())
        manage_cards = ""
        for sym, pos in sorted(held.positions.items()):
            cost_value = f"{pos.cost:g}" if pos.cost is not None else ""
            manage_cards += (
                f'<details class="src"><summary><b>{esc(sym)}</b> · {pos.shares:g} shares'
                f"{f' · cost {pos.cost:g}' if pos.cost is not None else ''}"
                f" · quoted in {esc(quoted_in(sym, pos.currency))}</summary>"
                f'<form method="post" action="/portfolio/position" class="formgrid">{csrf()}'
                f'<input type="hidden" name="symbol" value="{esc(sym)}">'
                f'<label>Shares<input name="shares" required inputmode="decimal" '
                f'value="{pos.shares:g}"></label>'
                f'<label>Average price paid<input name="cost" inputmode="decimal" '
                f'value="{cost_value}" placeholder="optional"></label>'
                f"<label>Quoted in{position_select(pos.currency, sym)}</label>"
                "<button>Save changes</button></form>"
                f'<form method="post" action="/portfolio/position/remove" class="f">{csrf()}'
                f'<input type="hidden" name="symbol" value="{esc(sym)}">'
                '<input type="hidden" name="confirm" value="remove">'
                '<button class="ghost">Remove position</button>'
                '<span class="sub">The ticker stays on its watchlists and keeps collecting.</span>'
                f'</form><p class="sub"><a href="/s/{esc(sym)}/basket">Open the basket of '
                f"{esc(sym)}</a>: your notes, thesis, analyses and insider trades over time.</p>"
                "</details>"
            )
        manage = (
            f'<h2 id="manage-positions">Manage positions</h2><div class="src-grid">'
            f"{manage_cards}</div>"
            if manage_cards
            else ""
        )
        watched = dict.fromkeys(
            m for members in prof.watchlists.values() for m in members if m not in held.positions
        )
        watching = (
            '<p class="watching"><b>Watching, not held:</b> '
            + " ".join(f'<a class="chip" href="/s/{esc(m)}">{esc(m)}</a>' for m in sorted(watched))
            + ' <span class="sub">Collected like the rest; add shares under Manage when you buy '
            "one.</span></p>"
            if watched
            else ""
        )
        jobs = ticker_jobs()
        head = "<h1>Portfolio</h1>"
        if not held.positions:
            body = (
                head
                + f"{result}{jobs}<p class=sub>No positions yet. Add what you hold, or a ticker "
                "to watch.</p>"
                + form
                + watching
                + currency_box(csrf(), cur)
                + "<p class=sub>Or from the terminal: <code>soberbull config add-ticker MU "
                "--shares 10 --cost 85.5</code></p>"
            )
            return page(
                "Portfolio", body, "/portfolio", status, refresh=4 if is_working(ctx.app) else 0
            )
        if not store_path().exists():
            return page(
                "Portfolio",
                head
                + jobs
                + note("Nothing collected yet.")
                + ("" if "/runs/start" in jobs or not held.positions else fetch_button(csrf()))
                + form
                + manage,
                "/portfolio",
            )
        st = Store(store_path())
        try:
            now = datetime.now(UTC)
            view, flags = commands.portfolio_state(st, prof, now)
            digest = morning.build(st, prof, now, symbols=list(held.positions))
            asks = teaser(daily.questions(st, prof, now), daily.score(daily.calls(st, prof, now)))
        finally:
            st.close()
        if not view.holdings:
            return page(
                "Portfolio",
                head
                + jobs
                + note("No prices stored yet for your positions.")
                + fetch_button(csrf())
                + form
                + watching
                + manage,
                "/portfolio",
            )

        kpis = '<div class="kpis">' + kpi(
            "5 days",
            f"{signed(view.ret5 * 100, 1)}" if view.ret5 is not None else "n/a",
            "%" if view.ret5 is not None else "",
            "with today's holdings",
            "" if view.ret5 is None else tone(view.ret5 * 100),
        )
        if view.pnl is not None:
            kpis += kpi(
                "Against cost",
                f"{signed(view.pnl_pct * 100, 1)}",
                "%",
                money(view.pnl, cur, True),
                tone(view.pnl_pct * 100) if view.pnl_pct is not None else "",
            )
        if view.vol is not None:
            kpis += kpi(
                "Volatility",
                f"{view.vol * 100:.0f}",
                "% a year",
                f"how much it typically swings, last {view.window} days",
                "",
            )
        kpis += "</div>"

        lead = "".join(f"<li>{esc(t)}</li>" for t in portfolio_lines(view, cur))
        bars = (
            "<h2>Size and risk</h2>"
            + share_rows([(h.symbol, h.weight, h.risk_share) for h in view.holdings])
            + "<p class=\"sub\">Risk is each holding's share of the portfolio's day-to-day swings. "
            "Amber: the holding moves more than its size suggests. Both bars share one scale, "
            "the largest share.</p>"
            if len(view.holdings) > 1
            else ""
        )

        trs = ""
        for h in view.holdings:
            five = (
                signed_span(h.ret5, f"{signed(h.ret5 * 100, 1)}%") if h.ret5 is not None else "n/a"
            )
            cost = (
                signed_span(h.pnl, f"{signed(h.pnl_pct * 100, 1)}%")
                + f' <span class="muted">{h.pnl:+,.0f}</span>'
                if h.pnl is not None
                else '<span class="muted">no cost</span>'
            )
            chips = "".join(chip(f, "bad") for f in dict.fromkeys(flags.get(h.symbol, [])))
            if h.stale:
                chips += chip("stale")
            trs += (
                f'<tr><td><b><a href="/s/{esc(h.symbol)}">{esc(h.symbol)}</a></b></td>'
                f'<td class="num-r">{h.shares:g}</td><td class="num-r">{price_cell(h)}</td>'
                f'<td class="num-r">{h.value:,.0f}</td>'
                f'<td>{signed_span(h.day_ret, f"{signed(h.day_ret * 100, 1)}%")} <span class="muted">{h.day_pnl:+,.0f}</span></td>'
                f'<td class="num-r">{five}</td><td>{cost}</td><td class="flags">{chips}</td></tr>'
            )
        table = (
            '<h2>Positions</h2><div class="tablewrap"><table class="wl"><tr><th>Symbol</th>'
            '<th class="num-r">Shares</th><th class="num-r">Price</th><th class="num-r">Value</th>'
            "<th>Today</th>"
            '<th class="num-r">5 days</th>'
            '<th title="Price now against the average price you paid">Against cost</th>'
            '<th title="Things worth a look on this holding, in plain words">Worth a look</th></tr>'
            f"{trs}</table></div>"
        )
        grid = ""
        if view.corr is not None:
            grid = (
                f'<h2>How they move together</h2><div class="tablewrap">{corr_grid(view.corr)}</div>'
                f'<p class="sub">Correlation of daily moves over the last {view.window} days. Close '
                "to 1: they rise and fall together, so holding both diversifies little.</p>"
            )
        missing = (
            note(
                f"No prices stored yet for {', '.join(view.missing)}: left out until the next collection."
            )
            if view.missing
            else ""
        )
        missing += note(unconverted_note(view, cur)) if view.unconverted else ""
        picked = request.query_params.get("range", DEFAULT_RANGE)
        picked = picked if picked in dict(RANGES) else DEFAULT_RANGE
        hero = hero_html(view, cur, picked, "/portfolio", height=260)
        # Adding, editing and the currency sit in one block that stays shut until you act: it
        # opens by itself after any action (a message, a refusal or `?open=manage`).
        opened = " open" if result or status != 200 or request.query_params.get("open") else ""
        tools = (
            f'<details class="src manage" id="manage"{opened}><summary><b>Manage: add a ticker '
            f"or position, edit positions, currency, import</b></summary>"
            f"{form}{manage}{currency_box(csrf(), cur)}</details>"
        )
        body = (
            f"{head}{result}{jobs}"
            f"{level_html(1)}{hero}{conversion_note(view, cur)}{table}{kpis}{missing}{asks}"
            f"{level_html(2)}{tiers_html(digest, summary=False, compact=True)}"
            f"{level_html(3) + bars if bars else ''}"
            f"{level_html(4)}"
            f'<details class="src"><summary><b>The portfolio in a few sentences</b></summary>'
            f'<div class="lead-card"><ul class="lead">{lead}</ul></div></details>'
            f'<details class="src"><summary><b>How they move together</b></summary>{grid}</details>'
            f"{watching}{tools}"
            '<p class="sub">Describes what you hold and how it behaved; it is not advice and not a '
            "forecast. Holdings and gains stay on this machine.</p>"
        )
        return page(
            "Portfolio", body, "/portfolio", status, refresh=4 if is_working(ctx.app) else 0
        )

    async def portfolio_get(request: Request):
        return await portfolio_page(request, flash(request))

    async def portfolio_add(request: Request):
        data = await read_form(request)
        try:
            symbols = onboard.split_symbols(data.get("symbol", ""))
            shares_text = data.get("shares", "").strip().replace(",", ".")
            shares = float(shares_text) if shares_text else None
            cost_text = data.get("cost", "").strip().replace(",", ".")
            cost = float(cost_text) if cost_text else None
        except ValueError:
            return await portfolio_page(
                request, note("Shares and price must be numbers.", "err"), 400
            )
        if shares is not None and len(symbols) != 1:
            return await portfolio_page(
                request,
                note("Shares belong to a single ticker; add the others without shares.", "err"),
                400,
            )
        if cost is not None and shares is None:
            return await portfolio_page(
                request,
                note("Average price paid needs a share count for one ticker.", "err"),
                400,
            )
        if shares is not None and shares <= 0:
            return await portfolio_page(
                request, note("Shares must be a number above zero.", "err"), 400
            )
        currency = (data.get("currency") or "").strip().upper() or None
        if currency is not None and currency not in fx.CHOICES:
            return await portfolio_page(
                request, note("Currency: choose one from the list.", "err"), 400
            )
        watchlist = (data.get("watchlist") or "portfolio").strip()
        if not profile_mod.NAME.match(watchlist):
            return await portfolio_page(
                request, note("Watchlist: letters, digits, _ or -, at most 40.", "err"), 400
            )
        try:
            setups = [
                onboard.ensure_ticker(
                    sym,
                    shares=shares,
                    cost=cost,
                    currency=currency if shares is not None else None,
                    watchlist=watchlist,
                )
                for sym in symbols
            ]
        except ValueError as exc:
            return await portfolio_page(request, note(str(exc), "err"), 400)
        if data.get("fetch"):
            start_ticker_fetch(setups)
        else:
            ctx.app.state.ticker_jobs = [
                {
                    "symbol": s.symbol,
                    "state": "off",
                    "setup": s.describe(),
                    "outcomes": ["not fetched — press Collect now on Runs when you are ready"],
                    "missing": [],
                }
                for s in setups
            ]
        code = "held" if shares is not None else "ticker"
        return RedirectResponse(f"/portfolio?msg={code}#new-tickers", status_code=303)

    async def portfolio_position(request: Request):
        data = await read_form(request)
        try:
            shares = float(data.get("shares", "").strip().replace(",", "."))
            cost_text = data.get("cost", "").strip().replace(",", ".")
            cost = float(cost_text) if cost_text else None
            currency = (data.get("currency") or "").strip().upper() or None
            if currency is not None and currency not in fx.CHOICES:
                raise ValueError("Currency: choose one from the list.")
            profile_mod.update_position(data.get("symbol", ""), shares, cost, currency=currency)
        except ValueError as exc:
            return await portfolio_page(request, note(str(exc), "err"), 400)
        start_rate_fetch()
        return RedirectResponse("/portfolio?msg=position-updated#manage-positions", status_code=303)

    async def portfolio_currency(request: Request):
        data = await read_form(request)
        currency = (data.get("currency") or "").strip().upper()
        if currency not in BASE_CHOICES:
            return await portfolio_page(
                request, note("Currency: choose one from the list.", "err"), 400
            )
        try:
            profile_mod.set_base_currency(currency)
        except ValueError as exc:
            return await portfolio_page(request, note(str(exc), "err"), 400)
        start_rate_fetch()
        return RedirectResponse("/portfolio?msg=currency-set#currency", status_code=303)

    async def portfolio_position_remove(request: Request):
        data = await read_form(request)
        if data.get("confirm") != "remove":
            return await portfolio_page(request, note("Removal was not confirmed.", "err"), 400)
        try:
            profile_mod.remove_position(data.get("symbol", ""))
        except ValueError as exc:
            return await portfolio_page(request, note(str(exc), "err"), 400)
        return RedirectResponse("/portfolio?msg=position-removed", status_code=303)

    return [
        Route("/portfolio", portfolio_get),
        Route("/portfolio/add", portfolio_add, methods=["POST"]),
        Route("/portfolio/position", portfolio_position, methods=["POST"]),
        Route("/portfolio/currency", portfolio_currency, methods=["POST"]),
        Route("/portfolio/position/remove", portfolio_position_remove, methods=["POST"]),
    ]
