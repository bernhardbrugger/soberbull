"""Profile: watchlists and the settings of each symbol."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import profile as profile_mod
from ... import (
    profile_plain,
    registry,
)
from ..context import Context
from ..widgets import (
    chip,
    esc,
    source_options,
)


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    flash = ctx.flash
    read_form = ctx.read_form

    async def profile_view(request: Request, result: str = "", status: int = 200):
        try:
            prof = prov.profile()
        except ValueError as exc:
            return page("Profile", f"<h1>Profile</h1>{note(str(exc), 'err')}", "/profile", 400)
        where = str(prof.path) if prof.path else f"{profile_mod.default_path()} (no file yet)"
        c = prof.collect
        watched = list(
            dict.fromkeys(
                [s for members in prof.watchlists.values() for s in members] + list(prof.symbols)
            )
        )

        def rows_html(rows) -> str:
            out = ""
            for what, value, origin in rows:
                tail = f' <span class="meta">({esc(origin)})</span>' if origin else ""
                out += f"<li>{esc(what)} <span>{esc(value)}{tail}</span></li>"
            return f'<ul class="list kv">{out}</ul>'

        wl = "".join(
            f'<div class="src"><div class="head"><h4>{esc(n)}</h4>'
            f"<span class=count>{len(m)} symbol{'s' if len(m) != 1 else ''}</span></div>"
            f'<div class="chips">{" ".join(f"<a href=/s/{esc(s)}>{chip(s)}</a>" for s in m)}</div>'
            "</div>"
            for n, m in sorted(prof.watchlists.items())
        )
        sy = ""
        for sym in watched:
            r = profile_mod.resolve(prof, sym)
            mine = "has its own settings" if sym in prof.symbols else "uses your defaults"
            sy += (
                f'<div class="src"><div class="head"><h4><a href="/s/{esc(sym)}">{esc(sym)}</a>'
                f'</h4><span class="meta">{mine}</span></div>{rows_html(profile_plain.symbol_rows(r))}'
                f'<p class="meta"><a href="/peers?symbol={esc(sym)}">Similar companies</a></p></div>'
            )
        lead = "".join(
            f"<li>{esc(t)}</li>"
            for t in profile_plain.summary_sentences(
                len(watched),
                len(prof.watchlists),
                len(prof.symbols),
                prof.defaults.provider,
                c,
                bool(prof.store),
            )
        )
        sentences = profile_plain.defaults_sentences(prof.defaults)
        defaults = (
            "<h2>Your defaults</h2><p class=sub>Used for every symbol that does not say "
            "otherwise.</p><div class=src>"
            + ("".join(f"<p>{esc(t)}</p>" for t in sentences) or "<p class=sub>None set.</p>")
            + "</div>"
        )
        collect = (
            "<h2>What gets collected</h2>"
            + rows_html(
                (what, value, "")
                for what, value in profile_plain.collection_rows(c, prof.telegram.brief)
            )
            + '<p class="sub">To change these, edit the profile file (a plain text file). '
            "soberbull adds to it and changes only the line you edit here; the rest stays yours.</p>"
        )
        form = (
            f'<form method="post" action="/profile/add" class="formgrid">{csrf()}'
            f'<label>Symbol<input name="symbol" required maxlength="20" placeholder="MU"></label>'
            f'<label>Compare with (a benchmark)<input name="benchmark" maxlength="20" '
            f'placeholder="SMH"></label>'
            f'<label>Similar companies (comma, at most 4)<input name="peers" '
            f'placeholder="NVDA, AMD"></label>'
            f"<label>Prices from<select name=provider>"
            f"{source_options(registry.specs('prices'), blank='(your default)', names=True)}"
            f"</select></label>"
            f"<label>News from<select name=news>"
            f"{source_options(registry.specs('news'), blank='(your default)', names=True)}"
            f'<option value="none">no news</option></select></label>'
            f"<label>SEC filings and insider trades<select name=filings>"
            f"<option value=''>(your default)</option>"
            f"<option value=yes>on</option><option value=no>off</option></select></label>"
            f'<label>Name to look for in news<input name="query" maxlength="80" '
            f'placeholder="Micron"></label>'
            f'<label>Put it on this list (optional)<input name="watchlist" maxlength="40" '
            f'placeholder="portfolio"></label>'
            f"<button>Add symbol</button></form>"
        )
        body = (
            "<h1>Profile</h1><p class=sub>Your watchlists and what each symbol is read with. "
            "It is kept in a text file you can edit.</p>"
            f'<p class="meta">File: <span class=mono>{esc(where)}</span></p>'
            f'{flash(request)}{result}<div class="lead-card"><ul class="lead">{lead}</ul></div>'
            '<div class="split"><div><h2>Watchlists</h2>'
            + (f'<div class="src-grid">{wl}</div>' if wl else "<p class=sub>None yet.</p>")
            + "<h2>Symbols</h2>"
            + (f'<div class="src-grid">{sy}</div>' if sy else "<p class=sub>None yet.</p>")
            + f"</div><div>{defaults}{collect}</div></div>"
            + "<h2>Add a symbol</h2><p class=sub>Easiest: add a ticker on the Portfolio page, "
            "which also puts it on a list, takes your position and fetches its data. This form "
            "only writes the symbol's settings into your profile file (existing text and comments "
            "are kept).</p>"
            f'<div class="src">{form}</div>'
            "<p class=sub>No file yet? Adding a symbol creates one, or write the commented "
            "starter first with <code>soberbull config init</code>.</p>"
        )
        return page("Profile", body, "/profile", status)

    async def profile_get(request: Request):
        return await profile_view(request)

    async def profile_add(request: Request):
        data = await read_form(request)
        peers = [p.strip() for p in data.get("peers", "").split(",") if p.strip()]
        filings = {"yes": True, "no": False}.get(data.get("filings", ""))
        try:
            profile_mod.add_symbol(
                data.get("symbol", ""),
                provider=data.get("provider") or None,
                benchmark=(data.get("benchmark") or "").upper() or None,
                peers=peers or None,
                news=data.get("news") or None,
                filings=filings,
                query=data.get("query") or None,
            )
            if (data.get("watchlist") or "").strip():
                profile_mod.add_to_watchlist(data.get("symbol", ""), data["watchlist"].strip())
        except ValueError as exc:
            return await profile_view(request, note(str(exc), "err"), 400)
        return RedirectResponse("/profile?msg=added", status_code=303)

    return [
        Route("/profile", profile_get),
        Route("/profile/add", profile_add, methods=["POST"]),
    ]
