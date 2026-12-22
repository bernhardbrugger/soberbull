"""Portfolio import: paste or choose a broker's export, check what would be taken, then import.

Two steps, so nothing is written before the person has seen it: `/portfolio/import` reads the text
and shows a preview (what is taken, what is left out and why, what already exists); the button on
the preview posts the checked rows to `/portfolio/import/apply`, which writes them into the profile
the same way the add form does. Positions you already hold are kept as they are unless you say
the file should replace them. The file is read in memory and never stored."""

from __future__ import annotations

import hmac
import json
from urllib.parse import urlencode

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import fx, onboard, portfolio_import
from ... import profile as profile_mod
from ..context import Context
from ..widgets import chip, esc

MAX_UPLOAD = 600_000  # bytes; a positions list is far smaller


def import_box(csrf: str) -> str:
    """The folded form on the Portfolio page: paste the export or choose the file."""
    return (
        '<details class="src" id="import"><summary><b>Import your positions from a file</b>'
        "</summary>"
        '<p class="sub">Export your positions from your broker as a CSV (or copy the table) and '
        "paste it here or choose the file. You see what would be imported before anything is "
        "written. The file is read on this machine and not kept.</p>"
        f'<form method="post" action="/portfolio/import" enctype="multipart/form-data" '
        f'class="formgrid">{csrf}'
        '<label class="wide">Choose the file<input type="file" name="file" '
        'accept=".csv,.tsv,.txt,text/csv,text/plain"></label>'
        '<label class="wide">Or paste it<textarea name="text" rows="6" '
        'placeholder="Symbol,Quantity,Average Cost&#10;MU,10,85.50"></textarea></label>'
        "<button>Check the file</button></form>"
        '<p class="meta">Needs a column like Symbol (or Ticker) and one like Quantity (or Shares, '
        "Anzahl); the price you paid is optional (Average Cost, Einstandskurs), and so is a "
        "currency column (Currency, Währung). A file that names securities only by ISIN or name "
        "works too: you find each ticker with one click. Comma and semicolon files, decimal "
        "points and commas work.</p></details>"
    )


def fetch_button(csrf: str) -> str:
    """One button that starts the collection from the Portfolio page."""
    return (
        f'<form method="post" action="/runs/start" class="inline">{csrf}'
        '<input type="hidden" name="next" value="/portfolio">'
        "<button>Fetch the prices now</button></form>"
    )


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):  # Windows exports are often cp1252
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def _cost(x: float | None) -> str:
    return f"{x:,.2f}" if x else '<span class="muted">none</span>'


def _quoted(symbol: str, currency: str | None) -> str:
    """The currency a position will be quoted in: the file's, or the symbol's usual (said so)."""
    return esc(currency) if currency else f'{esc(fx.guess(symbol))} <span class="meta">usual</span>'


def pending_box(rows: list[portfolio_import.Pending]) -> str:
    """Rows the file gave without a ticker: one link each to the search, numbers attached.
    The list is the one the search results use, so it reads the same on a phone."""
    items = ""
    for r in rows:
        query = {"q": r.query, "shares": format(r.shares, ".10g")}
        bits = [chip(f"{r.shares:g} shares")]
        if r.cost:
            query["cost"] = format(r.cost, ".10g")
            bits.append(chip(f"paid {r.cost:,.2f}"))
        if r.currency:
            query["currency"] = r.currency
            bits.append(chip(r.currency))
        name = f'<span class="nm">{esc(r.isin)}</span>' if r.name and r.isin else ""
        label = f"Find the ticker for {r.query}"
        items += (
            f'<li class="hit"><div class="who"><b>{esc(r.query)}</b>{name}{"".join(bits)}</div>'
            f'<div class="acts"><a class="button" href="/search?{esc(urlencode(query))}" '
            f'aria-label="{esc(label)}">Find the ticker</a></div></li>'
        )
    return (
        f"<h2>Still needs a ticker ({len(rows)})</h2>"
        '<p class="sub">The file names these by ISIN or name but gives no ticker. Look each one '
        "up: the search keeps its shares, price and currency, so adding the right result also "
        f'adds the position.</p><ul class="hits">{items}</ul>'
    )


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note

    async def checked_form(request: Request):
        """The submitted form with its token checked (a file field must stay a file)."""
        form = await request.form()
        if not hmac.compare_digest(str(form.get("csrf", "")), ctx.csrf_token()):
            raise PermissionError("bad form token")
        return form

    def back(message: str, kind: str = "err", status: int = 400):
        body = f"<h1>Import positions</h1>{note(message, kind)}"
        body += '<p><a class="button" href="/portfolio#import">Back to the Portfolio</a></p>'
        return page("Import positions", body, "/portfolio", status)

    async def preview(request: Request):
        form = await checked_form(request)
        upload = form.get("file")
        raw = b""
        if upload is not None and hasattr(upload, "read"):
            raw = await upload.read(MAX_UPLOAD + 1)
            if len(raw) > MAX_UPLOAD:
                return back("That file is too large for a positions list.")
        text = _decode(raw) if raw.strip() else str(form.get("text", ""))
        try:
            held = prov.profile().portfolio.positions
        except ValueError as exc:
            return back(str(exc))
        result = portfolio_import.parse(text)
        if result.problem:
            return back(result.problem)
        rows = ""
        for p in result.positions:
            have = held.get(p.symbol)
            if have is None:
                what = chip("new", "ok")
            elif abs(have.shares - p.shares) < 1e-9 and (have.cost or 0) == (p.cost or 0):
                what = chip("already the same")
            else:
                what = chip(f"you hold {have.shares:g} already", "exp")
            notes = "; ".join(p.notes)
            rows += (
                f'<tr><td><b>{esc(p.symbol)}</b></td><td class="num-r">{p.shares:g}</td>'
                f'<td class="num-r">{_cost(p.cost)}</td><td>{_quoted(p.symbol, p.currency)}</td>'
                f"<td>{what}</td>"
                f'<td class="meta">{esc(notes)}</td></tr>'
            )
        table = (
            '<div class="tablewrap"><table><tr><th>Symbol</th><th class="num-r">Shares</th>'
            '<th class="num-r">Average price paid</th><th>Quoted in</th>'
            f"<th>Compared with your portfolio</th><th></th></tr>{rows}</table></div>"
            if result.positions
            else ""
        )
        skipped = ""
        if result.skipped:
            items = "".join(
                f"<li>Line {s.line}: <code>{esc(s.text)}</code> "
                f'<span class="meta">{esc(s.reason)}</span></li>'
                for s in result.skipped[:30]
            )
            more = (
                f'<li class="meta">and {len(result.skipped) - 30} more</li>'
                if len(result.skipped) > 30
                else ""
            )
            skipped = (
                f'<details class="src"><summary><b>Left out ({len(result.skipped)})</b></summary>'
                f'<ul class="list">{items}{more}</ul></details>'
            )
        found = ", ".join(f"{role}: {esc(name)}" for role, name in result.columns.items())
        warnings = "".join(note(w) for w in result.warnings)
        payload = json.dumps([[p.symbol, p.shares, p.cost, p.currency] for p in result.positions])
        existing = any(p.symbol in held for p in result.positions)
        choice = (
            "<fieldset><legend>For positions you already hold</legend>"
            '<label class="check"><input type="radio" name="existing" value="keep" checked> '
            "Keep mine as they are</label>"
            '<label class="check"><input type="radio" name="existing" value="update"> '
            "Replace them with the file's numbers</label></fieldset>"
            if existing
            else '<input type="hidden" name="existing" value="keep">'
        )
        n = len(result.positions)
        waiting = len(result.pending)
        parts = [f"{n} position{'' if n == 1 else 's'} found"] if n else []
        if waiting:
            parts.append(f"{waiting} still need{'s' if waiting == 1 else ''} a ticker")
        counts = ", ".join(parts)
        apply_form = (
            f'<form method="post" action="/portfolio/import/apply" class="updaterow">{ctx.csrf()}'
            f'<input type="hidden" name="rows" value="{esc(payload)}">{choice}'
            f"<button>Import {n} position{'' if n == 1 else 's'}</button>"
            '<a class="button ghost" href="/portfolio#import">Cancel</a></form>'
            if n
            else '<p><a class="button" href="/portfolio#import">Back to the Portfolio</a></p>'
        )
        body = (
            "<h1>Import positions</h1>"
            f'<p class="sub">Check what would be imported. {counts}. Columns read: {found}. '
            "Nothing is written until you press the button.</p>"
            f"{warnings}{table}{pending_box(result.pending) if waiting else ''}{skipped}"
            f"{apply_form}"
        )
        if n:
            body += (
                '<p class="meta">Each new symbol gets the settings that fit it (equities: news, '
                "SEC filings and insider trades; crypto pairs: Binance) and a place on your "
                "<code>portfolio</code> watchlist. Prices are fetched afterwards, when you press "
                "the button on the Portfolio page.</p>"
            )
        return page("Import positions", body, "/portfolio")

    async def apply(request: Request):
        form = await checked_form(request)
        try:
            rows = json.loads(str(form.get("rows", "[]")))
            if not isinstance(rows, list) or len(rows) > portfolio_import.MAX_POSITIONS:
                raise ValueError("too many rows")
            cleaned = []
            for symbol, shares, cost, *rest in rows:
                currency = str(rest[0]).upper() if rest and rest[0] else None
                if currency is not None and currency not in fx.CHOICES:
                    raise ValueError("unknown currency")
                cleaned.append(
                    (str(symbol).upper(), float(shares), float(cost) if cost else None, currency)
                )
            held = prov.profile().portfolio.positions
        except (ValueError, TypeError):
            return back("The list to import could not be read. Check the file again.")
        replace = form.get("existing") == "update"
        jobs, errors = [], 0
        for symbol, shares, cost, currency in cleaned:
            try:
                if symbol in held:
                    if replace:  # a currency the file does not state keeps the one you set
                        profile_mod.update_position(
                            symbol, shares, cost, currency=currency or held[symbol].currency
                        )
                        what = f"updated: {shares:g} shares" + (f" at {cost:g}" if cost else "")
                    else:
                        what = "already in your portfolio: kept as it is"
                else:
                    setup = onboard.ensure_ticker(
                        symbol, shares=shares, cost=cost, currency=currency
                    )
                    what = setup.describe()
            except ValueError as exc:  # ProfileError is a ValueError
                errors += 1
                what = f"not imported: {exc}"
            jobs.append(
                {
                    "symbol": symbol,
                    "state": "off",
                    "setup": what,
                    "outcomes": ["not fetched yet: use the button below to fetch the prices"],
                    "missing": [],
                }
            )
        ctx.app.state.ticker_jobs = jobs
        code = "import-partly" if errors else "imported"
        return RedirectResponse(f"/portfolio?msg={code}#new-tickers", status_code=303)

    return [
        Route("/portfolio/import", preview, methods=["POST"]),
        Route("/portfolio/import/apply", apply, methods=["POST"]),
    ]
