"""The first screen: what to do when nothing is collected yet.

An empty page that says "Nothing to show" leaves a newcomer guessing. This one says what works
right now without any key, offers the first step as a button (Bitcoin and Ether come from a public
source), and, when tickers exist but no prices arrived, says why in words. Everything is a
choice the person makes: nothing is added or fetched until a button is pressed.
"""

from __future__ import annotations

from .. import setup_plain
from .parts import SETTING_HELP
from .widgets import chip, esc


def _label(name: str) -> str:
    return SETTING_HELP.get(name, (name, ""))[0]


def works_now() -> str:
    """What can be used right now and what needs a key, from the same list Setup shows."""
    items = ""
    for c in setup_plain.capabilities(_label):
        kind = {"ready": "ok", "partly": "exp", "needs": "bad"}[c.state]
        word = {"ready": "works now", "partly": "partly", "needs": "needs a key"}[c.state]
        go = (
            f' <a href="/setup#key-{esc(c.settings[0])}">set it up</a>'
            if c.settings and c.state != "ready"
            else ""
        )
        items += f"<li>{chip(word, kind)} <b>{esc(c.title)}</b>{go}</li>"
    return (
        '<h3>What works right now</h3><ul class="list">' + items + "</ul>"
        '<p class="meta">Everything marked “works now” needs no key. The rest are free keys; '
        "nothing costs money.</p>"
    )


def start_html(csrf: str, symbols: list[str], problems: list[str]) -> str:
    """`symbols`: tickers already in the profile. `problems`: why the last collection failed."""
    if symbols and problems:
        listed = "".join(f"<li>{esc(p)}</li>" for p in problems[:6])
        return (
            "<h2>Your tickers are set up, but no prices have arrived yet</h2>"
            f'<div class="lead-card"><p>{esc(", ".join(symbols[:6]))}: the last collection '
            f'could not fetch them.</p><ul class="list">{listed}</ul>'
            '<p><a href="/runs">Collect again on Runs</a> · <a href="/setup">Setup</a></p></div>'
            + works_now()
        )
    if symbols:
        return (
            "<h2>Your tickers are set up</h2>"
            f'<div class="lead-card"><p>{esc(", ".join(symbols[:6]))}: nothing has been fetched '
            'yet. <a href="/runs">Collect now on Runs</a> and the overview fills in.</p></div>'
            + works_now()
        )
    quick = (
        f'<form method="post" action="/portfolio/add">{csrf}'
        '<input type="hidden" name="symbol" value="BTCUSDT, ETHUSDT">'
        '<input type="hidden" name="fetch" value="1">'
        '<input type="hidden" name="watchlist" value="portfolio">'
        "<button>Add Bitcoin and Ether</button></form>"
    )
    own = (
        f'<form method="post" action="/portfolio/add" class="askform">{csrf}'
        '<input type="hidden" name="fetch" value="1">'
        '<input type="hidden" name="watchlist" value="portfolio">'
        '<label>Symbols, comma separated<input name="symbol" required maxlength="80" '
        'placeholder="BTCUSDT, MU, NVDA"></label><button>Add and fetch</button></form>'
    )
    cards = (
        '<div class="src-grid">'
        '<div class="src"><div class="head"><h4>1. Start with real data, no key</h4></div>'
        "<p>Bitcoin and Ether prices come from Binance's public market data. One click sets "
        f"both up and fetches them.</p>{quick}</div>"
        '<div class="src"><div class="head"><h4>2. Or watch your own</h4></div>'
        "<p>Crypto pairs work right away. US stocks need a free price key "
        '(<a href="/setup#key-ALPHAVANTAGE_API_KEY">Setup</a>); filings and insider trades '
        "need only your contact for the SEC.</p>" + own + "</div>"
        '<div class="src"><div class="head"><h4>3. Or look around first</h4></div>'
        "<p>In a terminal, <code>soberbull demo</code> opens every page with invented data: "
        "nothing real, no key, nothing stored in your profile.</p></div></div>"
    )
    return (
        "<h2>Start here</h2><p class=sub>Nothing is collected yet. Pick one:</p>"
        + cards
        + works_now()
    )
