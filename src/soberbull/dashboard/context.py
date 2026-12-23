"""The frame every page shares: the form token, the page layout with menu, ticker and banner,
form reading, notes and flash messages."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from starlette.requests import Request
from starlette.responses import HTMLResponse

from .. import (
    DISCLAIMER,
    __version__,
    envvars,
    glossary,
    morning,
    ui_prefs,
)
from .. import demo as demo_mod
from ..providers import Providers
from ..store import Store
from ..store import default_path as store_path
from . import brand, freshness
from .desk_css import DESK_CSS
from .guard import CURRENT, PREFS
from .parts import (
    known_settings,
)
from .style import APPLE_CSS, CSS, LAYOUT_CSS
from .widgets import (
    chip,
    esc,
)

NAV = (  # the few places a person goes every day; the rest sit behind "More"
    ("/today", "Today"),
    ("/portfolio", "Portfolio"),
    ("/ask", "Ask"),
    ("/setup", "Setup"),
    ("/more", "More"),
)
MORE = (  # (address, name, what it is for); the pages behind "More"
    ("/", "Your desk", "The board of widgets you arrange yourself: move, resize, save views."),
    ("/brief", "Morning brief", "The long version of Today: every stock, filings, context."),
    (
        "/ideas",
        "Ideas",
        "New names where insiders bought, by seven fixed checks, and how past ideas did.",
    ),
    (
        "/hypotheses",
        "Hypotheses",
        "Write down a guess (or let an AI word one) and see it tested, before and after today.",
    ),
    (
        "/next",
        "What could come next",
        "What followed days like the last one, an AI's reading of the news, and its score.",
    ),
    (
        "/voices",
        "Voices",
        "What others say and trade in your stocks, Congress included, and if they were right.",
    ),
    (
        "/industries",
        "Your industries",
        "News that concern a whole industry, which themes last, and how much you hold of it.",
    ),
    ("/assistant", "Assistant", "Ask an AI about your own desk. Needs a provider and a key."),
    (
        "/journal",
        "Journal",
        "Why you hold a stock, with tripwires that say when the reason breaks.",
    ),
    ("/scan", "Scan", "Insider purchases across the US market, and how much of it was read."),
    ("/explore", "Explore", "Pick a stock and a day and see what happened around it."),
    ("/daily", "Daily questions", "A yes or no guess per stock and day, scored against chance."),
    ("/profile", "Profile", "Your symbols, watchlists and settings, as the file on disk."),
    ("/runs", "Runs", "What was fetched and when, and what failed."),
    ("/glossary", "Glossary", "The words this desk uses, in plain language."),
)
MORE_PATHS = {href for href, _, _ in MORE}
PAGES = {href for href, _ in NAV} | {href for href, _, _ in MORE}
FLASH = {
    "stored": "Stored in the vault. The value is not shown anywhere.",
    "stored-shadowed": "Stored in the vault, but a variable of the same name in your environment still comes first and is the one used. Remove that variable (the steps are on its card) and start soberbull again.",
    "removed": "Removed from the vault.",
    "added": "Symbol added to your profile.",
    "peers-set": "Similar companies saved. Prices that are still missing arrive with the next collection.",
    "ideas-reading": "Reading insider reports from the SEC. This takes a few minutes; the page shows what has arrived.",
    "guess-new": "Written down and tested. From now on every new case is counted apart.",
    "guess-known": "You wrote down this guess before, so it keeps its first date.",
    "guess-away": "Put away. It still counts as a try.",
    "next-new": "The AI answered. Its reading stays as it is and is scored when its days are over.",
    "next-known": "The AI already answered for this day. The first answer stands.",
    "voice-on": "Switched on. It is being read now and is part of every collection from here on.",
    "voice-later": "Switched on. It arrives with the next collection, because one is running now.",
    "voice-off": "Switched off. What is stored already is kept.",
    "industry-saved": "Industry saved. Its news arrive with the next collection (Refresh data).",
    "industry-removed": "You no longer follow this industry. News already stored are kept.",
    "held": "Position added to your portfolio.",
    "ticker": "Ticker set up: profile, watchlist and (below) its first collection.",
    "position-updated": "Position updated.",
    "currency-set": "Currency changed. The ECB's rates are being fetched; the page reloads itself while that runs.",
    "position-removed": "Position removed. The ticker stays on its watchlists.",
    "thesis-added": "Thesis written. It stays as written; add notes below it.",
    "thesis-noted": "Note added.",
    "basket-noted": "Note saved in the basket.",
    "daily-kept": "Answer kept. It is settled by the next stored close and cannot be changed.",
    "thesis-closed": "Thesis closed and scored against its benchmark.",
    "assistant-saved": "Provider and model saved. Keys go into the vault on the Setup page.",
    "attention-failed": "Could not fetch what Reddit is talking about: the reason is on the widget.",
    "view-bad": "That view name cannot be used: it needs letters or digits (spaces, dots and dashes are fine, up to 24), it must be new, and a page keeps at most 8 views.",
    "imported": "Positions imported. Their prices are not fetched yet: press the fetch button.",
    "import-partly": "Some positions could not be imported: the reason is on each card below.",
    "fundamentals-saved": "Company data fetched and stored. The dossier below now holds it.",
    "x-failed": "X: not everything was fetched; the reason is on the widget.",
    "trends-failed": "Google Trends: not everything was fetched; the reason is on the widget.",
    "started": "Collection started in the background. The line at the top shows when it is done.",
    "busy": "A collection is already running.",
    "demo-off": "Demo: live collection is switched off, the data here is invented.",
    "empty": "Nothing to collect yet: add symbols or watchlists to your profile first.",
}


@dataclass
class Context:
    """What every page needs: the data sources, the form token, the page frame and a few helpers.
    `app` is set once the application exists (some pages keep small state on `app.state`)."""

    prov: Any
    csrf: Callable[[], str]
    csrf_token: Callable[[], str]
    page: Callable[..., HTMLResponse]
    read_form: Callable[[Request], Any]
    note: Callable[..., str]
    flash: Callable[[Request], str]
    source_state: Callable[[str], str]
    options: Callable[..., str]
    block: Callable[[str, str], str]
    app: Any = None


LIVE = "live"  # added to the address of a page that reloads itself: no entrance animations


def refresh_target(current: tuple | None, active: str) -> str:
    """The address a self-reloading page asks for next: the same page and query with `live=1`
    added (so it loads without replaying its animations) and a flash message left out. A page
    that is the answer to a POST has no address of its own to reload and goes to its tab."""
    if not current or current[0] != "GET":
        return active
    keep = [(k, v) for k, v in current[2] if k not in (LIVE, "msg", "name")]
    return f"{current[1]}?{urlencode([*keep, (LIVE, '1')])}"


def is_working(app: Any) -> bool:
    """True while a collection or the first fetch of a new ticker is running, so a page can
    reload itself until the data have arrived."""
    from .. import collector

    jobs = getattr(getattr(app, "state", None), "ticker_jobs", []) or []
    return collector.is_running() or any(j.get("state") == "fetching" for j in jobs)


def make_context(token: str, providers: Providers | None = None) -> Context:
    prov = providers or Providers()
    csrf_value = hmac.new(token.encode(), b"csrf", hashlib.sha256).hexdigest()

    def csrf() -> str:
        return f'<input type="hidden" name="csrf" value="{csrf_value}">'

    def tape() -> str:
        """A slow ticker of the watchlist under the menu, from the local store (no request).
        Moving, still (one fixed line) or off, as chosen in the layout menu."""
        mode = PREFS.get()["ticker"]
        if mode == "off":
            return ""
        try:
            if not store_path().exists():
                return ""
            st = Store(store_path())
            try:
                rows = morning.quotes(st, prov.profile())
            finally:
                st.close()
        except Exception:  # the band is decoration; a page must never fail because of it
            return ""
        if not rows:
            return ""
        items = []
        for r in rows:
            up = r["ret1"] >= 0
            items.append(
                f'<span class="q"><b>{esc(r["symbol"])}</b>{r["close"]:,.2f} '
                f'<i class="{"up" if up else "down"}">{"▲" if up else "▼"} '
                f"{abs(r['ret1']) * 100:.1f}%</i></span>"
            )
        label = 'role="group" aria-label="Watchlist, last complete day"'
        if mode == "still":
            one = "".join(items)
            return f'<div class="tape still" {label}><div class="tape-track"><span class="tape-set">{one}</span></div></div>'
        items = items * max(1, -(-12 // len(items)))  # enough to fill a wide screen
        one = "".join(items)
        return (
            f'<div class="tape" {label}><div class="tape-track">'
            f'<span class="tape-set">{one}</span><span class="tape-set" aria-hidden="true">{one}</span>'
            "</div></div>"
        )

    def layout_menu(active: str) -> str:
        """The layout options as a small form (no script): look, density, ticker, overview."""
        prefs = PREFS.get()
        fields = ""
        for key, choices in ui_prefs.OPTIONS.items():
            opts = "".join(
                f'<option value="{v}"{" selected" if prefs[key] == v else ""}>{esc(label)}</option>'
                for v, label in choices
            )
            fields += f'<label for="lay-{key}">{ui_prefs.LABELS[key]}</label><select id="lay-{key}" name="{key}">{opts}</select>'
        return (
            f'<details class="layout"><summary>Layout</summary>'
            f'<form method="post" action="/layout">{csrf()}'
            f'<input type="hidden" name="next" value="{esc(active)}">{fields}'
            "<button>Apply</button></form></details>"
        )

    def freshness_line(current: tuple | None, active: str, busy: bool) -> str:
        """How old the data are, with the button to refresh them (from the local store)."""
        try:
            started = None
            if store_path().exists():
                st = Store(store_path())
                try:
                    runs = st.recent_runs(1)
                finally:
                    st.close()
                started = runs[0]["started"] if runs else None
            msg = dict(current[2]).get("msg", "") if current else ""
            return freshness.strip(
                csrf(),
                freshness.back_target(current, active),
                started,
                busy,
                demo_mod.is_demo(),
                datetime.now(UTC),
                msg,
            )
        except Exception:  # the line is a help; a page must never fail because of it
            return ""

    def demo_banner() -> str:
        return (
            f'<div class="note demo" role="note">{esc(demo_mod.BANNER)}</div>'
            if demo_mod.is_demo()
            else ""
        )

    def page(
        title: str,
        body: str,
        active: str,
        status: int = 200,
        refresh: int = 0,
        scripts: bool = False,
        wide: bool = False,
    ) -> HTMLResponse:
        prefs = PREFS.get()
        current = CURRENT.get()
        live = bool(current and any(k == LIVE for k, _ in current[2]))
        busy = is_working(ctx.app)
        # a page that waits reloads itself; any other page only keeps its freshness line current
        stay = busy and not refresh and not scripts
        poll = bool(refresh) or stay
        scripts_on = scripts or poll
        refresh_to = refresh_target(current, active) if poll else ""
        working = (
            f' data-working data-live-url="{esc(refresh_to)}"{" data-live-stay" if stay else ""}'
            if poll
            else ""
        )
        fresh = "" if scripts else freshness_line(current, active, busy)
        tabs = "".join(
            f'<a href="{href}" class="{"on" if on else ""}"'
            + (' aria-current="page"' if on else "")
            + f">{label}</a>"
            for href, label in NAV
            for on in [href == active or (href == "/more" and active in MORE_PATHS)]
        )
        doc = (
            "<!doctype html><html lang=en><head><meta charset=utf-8>"
            + (  # without the script the page reloads itself, as before
                f'<noscript><meta http-equiv="refresh" content="{int(refresh)};url='
                f'{esc(refresh_to)}"></noscript>'
                if refresh
                else ""
            )
            + f"<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)} · soberbull</title>"
            f"<style>{CSS}{APPLE_CSS}{LAYOUT_CSS}{DESK_CSS}</style></head>"
            f'<body class="d-{prefs["density"]}{" live" if live else ""}{" wide" if wide else ""}"'
            f"{working}>"
            '<a class="skip" href="#main">Skip to content</a>'
            f'<header><div class="bar"><a class="brand" href="/" title="Your desk">{brand.LOGO}SOBER<span>BULL</span></a>'
            f'<nav aria-label="Primary">{tabs}</nav>'
            '<form class="hsearch" method="get" action="/search" role="search">'
            '<input type="search" name="q" maxlength="200" placeholder="Find a stock or ask" '
            'aria-label="Find a stock by name or ticker, or ask a question" '
            'autocomplete="off"></form>'
            f"{layout_menu(active)}</div>"
            f"{tape()}</header>"
            f"{demo_banner()}"
            f'<main id="main">{fresh}'
            f"{body if active == '/glossary' else glossary.decorate(body)}</main>"
            '<footer><div class="local">127.0.0.1 only · read-only</div>'
            f'{esc(DISCLAIMER)} · <a href="/glossary">Glossary</a> · v{esc(__version__)}'
            "</footer>"
            + ('<script src="/static/desk.js" defer></script>' if scripts else "")
            + ('<script src="/static/live.js" defer></script>' if poll else "")
            + "</body></html>"
        )
        return HTMLResponse(
            doc, status_code=status, headers={"x-qd-scripts": "1"} if scripts_on else None
        )

    async def read_form(request: Request) -> dict[str, str]:
        form = await request.form()
        data = {k: str(v) for k, v in form.items()}
        if not hmac.compare_digest(data.get("csrf", ""), csrf_value):
            raise PermissionError("bad form token")
        return data

    def note(text: str, kind: str = "") -> str:
        return f'<div class="note {kind}" role="status">{esc(text)}</div>'

    def flash(request: Request) -> str:
        code = request.query_params.get("msg", "")
        name = request.query_params.get("name", "")
        if code in FLASH:
            suffix = f" ({esc(name)})" if name in known_settings() else ""
            kind = "err" if code.endswith(("-failed", "-bad")) else "good"
            return f'<div class="note {kind}" role="status">{esc(FLASH[code])}{suffix}</div>'
        return ""

    def source_state(name: str) -> str:
        source = envvars.source_of(name)
        if source == "vault":
            return chip("in the vault", "ok")
        if source and envvars.in_vault(name):
            return chip(f"vault copy not used: the {source} comes first", "exp")
        if source:
            return chip(f"{source}: plain text, move it into the vault", "exp")
        return chip("not set", "bad")

    def options(items: list[str], blank: str = "(use default)") -> str:
        return f'<option value="">{esc(blank)}</option>' + "".join(
            f'<option value="{esc(i)}">{esc(i)}</option>' for i in items
        )

    def block(title: str, text: str) -> str:
        return f"<h2>{esc(title)}</h2><pre>{esc(text)}</pre>"

    ctx = Context(
        prov=prov,
        csrf=csrf,
        csrf_token=lambda: csrf_value,
        page=page,
        read_form=read_form,
        note=note,
        flash=flash,
        source_state=source_state,
        options=options,
        block=block,
    )
    return ctx
