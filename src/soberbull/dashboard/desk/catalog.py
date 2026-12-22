"""The widgets of the desk: each one formats a part of what `DeskData` holds.

Adding one is a function and a decorator. It returns HTML (everything third parties wrote goes
through `esc`) or an empty string when it has nothing to show.
"""

from __future__ import annotations

from ... import morning, readable
from ...readable import signed
from ..compare_view import side_by_side
from ..context import is_working
from ..freshness import OLD_HOURS
from ..glance_view import changes_html, coming_up_html, glance_html
from ..hero import hero_html
from ..parts import context_html, setup_html
from ..widgets import age_text, avatar, chip, esc, heat_tiles, spark
from .data import DeskData
from .model import widget


@widget(
    "portfolio_line",
    "Portfolio at a glance",
    "Portfolio",
    "Your total, today's move and your biggest holding in one line.",
)
def portfolio_line(d: DeskData) -> str:
    pview = d.pview
    if pview is None or not pview.holdings:
        return ""
    kind = "pos" if pview.day_ret > 0 else "neg" if pview.day_ret < 0 else ""
    lead = pview.holdings[0]
    risk = f", {lead.risk_share * 100:.0f}% of the risk" if lead.risk_share else ""
    cur = d.prof.portfolio.currency
    return (
        '<p class="status"><span><b><a href="/portfolio">Your portfolio</a></b> '
        f"{pview.total:,.0f} {esc(cur)}</span>"
        f'<span class="{kind}">today {signed(pview.day_ret * 100, 1)}% '
        f"({pview.day_pnl:+,.0f} {esc(cur)})</span>"
        f"<span>{esc(lead.symbol)} is {lead.weight * 100:.0f}% of the value{risk}</span></p>"
    )


@widget(
    "portfolio_chart",
    "Portfolio value",
    "Portfolio",
    "Where you stand: the value of your holdings as one number and one line.",
)
def portfolio_chart(d: DeskData) -> str:
    pview = d.pview
    if pview is None or not pview.holdings or d.prof is None:
        return ""
    return hero_html(pview, d.prof.portfolio.currency, height=300, link="/portfolio")


@widget(
    "status",
    "Data freshness and update",
    "System",
    "How old the data are, what the last collection did, and the Update button.",
)
def status(d: DeskData) -> str:
    digest, sched = d.digest, d.schedule
    line = (
        '<p class="status"><span>'
        + (
            f"Data from the collection <b>{esc(age_text(digest))} ago</b>"
            if digest and digest.last_run
            else "No collection yet"
        )
        + "</span>"
        + (
            f"<span>{esc(digest.run_summary.split(': ', 1)[-1])}</span>"
            if digest and digest.run_summary and ": " in digest.run_summary
            else ""
        )
        + f"<span><b>{len(d.ready)}/{len(d.specs)}</b> sources ready</span>"
        + (
            f"<span>Schedule: {esc(sched.describe())}</span>"
            if sched
            else "<span>No schedule in this process (soberbull serve)</span>"
        )
        + "</p>"
    )
    if is_working(d.ctx.app):
        update = (
            f"{chip('updating…')} <span class=sub>Fetching new data. This page reloads itself "
            "until it is done.</span>"
        )
    else:
        old = d.hours_old
        stale = chip(f"{old:.0f} h old", "bad") if old is not None and old >= OLD_HOURS else ""
        label = "Update data now" if digest and digest.last_run else "Collect now"
        update = (
            f'<form method="post" action="/runs/start" class="inline">{d.ctx.csrf()}'
            '<input type="hidden" name="next" value="/">'
            f'<button class="ghost">{label}</button></form> {stale}'
        )
    return f'<h2>Your data</h2>{line}<div class="updaterow">{update}</div>'


@widget(
    "glance",
    "Your stocks",
    "Overview",
    "One card per symbol: its line, today's move, and look, glance or fine with the reasons.",
)
def glance_widget(d: DeskData) -> str:
    return glance_html(d.glances) if d.digest else ""


@widget(
    "coming_up",
    "Coming up",
    "Overview",
    "Review dates, estimated results dates, the next collection and the closest tripwires.",
)
def coming_up(d: DeskData) -> str:
    return coming_up_html(d.ahead, d.now.date(), d.near) if d.digest else ""


@widget(
    "side_by_side",
    "Side by side",
    "Market",
    "Up to five of your stocks and the benchmark in one chart, each starting at 100.",
)
def side_by_side_widget(d: DeskData) -> str:
    if d.side is None or len(d.side.lines) < 2:
        return ""
    bench = d.side_bench if d.side_bench in d.side.lines else ""
    more = len(d.rows) - (len(d.side.lines) - bool(bench))
    rest = f" {more} more of your symbols are not in the picture." if more > 0 else ""
    return (
        f"<h2>Side by side</h2>{side_by_side(d.side, bench)}"
        f'<p class="meta">Each line starts at 100 on {d.side.start:%Y-%m-%d}. Another start day '
        f"tells another story.{rest}</p>"
    )


def _vol_cell(c: dict) -> str:
    v = c.get("vol")
    if not v:
        return '<span class="muted">n/a</span>'
    pct = v["percentile"]
    tag = ""
    if pct >= 0.99:
        tag = " " + chip("high", "bad")
    elif pct <= 0.01:
        tag = " " + chip("low")
    tip = f"higher than {pct * 100:.0f}% of its earlier 20-day windows"
    return f'<span title="{esc(tip)}">{v["annualised"]:.0f}%</span>{tag}'


def _insider_cell(c: dict) -> str:
    if not (c.get("buys") or c.get("sells")):
        return '<span class="muted">none</span>'
    text = f"{c['buys']} buy · {c['sells']} sell"
    if c.get("planned_sells"):
        text += f' <span class="muted">({c["planned_sells"]} planned)</span>'
    return text


def _filing_cell(c: dict) -> str:
    f = c.get("filing")
    if not f:
        return '<span class="muted">none stored</span>'
    note = readable.classify_filing(f["title"])
    form = esc(note.form or f["title"].split(" ")[0])
    return f'{esc(f["published"][5:10])} <span class="muted">{form}</span>'


def _news_cell(c: dict) -> str:
    if not c.get("news"):
        return '<span class="muted">none</span>'
    text = f"{c['news_named']} of {c['news']} name it"
    score = c.get("sentiment")
    if score is not None:
        kind = "ok" if score > 0.15 else "bad" if score < -0.15 else ""
        text += " " + chip(f"{signed(score, 2)}", kind)
    return text


@widget(
    "watchlist",
    "Watchlist",
    "Market",
    "Your symbols in a table (or as tiles, in the Layout menu): moves, volatility, insiders, filings.",
)
def watchlist(d: DeskData) -> str:
    if not d.rows:
        return ""
    ctxs = d.digest.context
    if d.prefs["overview"] == "tiles":
        return (
            "<h2>Watchlist</h2>"
            f"{heat_tiles(d.rows)}"
            '<p class="sub">Size: traded value of the last complete day. Colour: the move '
            "against the symbol's own volatility. Click a tile for its details.</p>"
        )
    trs = ""
    for r in d.rows:
        c = ctxs.get(r["symbol"], {})
        kind = "ok" if r["ret1"] > 0 else "bad" if r["ret1"] < 0 else ""
        one = f"{signed(r['ret1'] * 100, 1)}%"
        big = r["z"] is not None and abs(r["z"]) >= morning.ALERT_Z
        words, tip = readable.move_words(r["z"])
        unusual = (
            f'<small class="unusual">{abs(r["z"]):.1f} times its usual day</small>' if big else ""
        )
        five = f"{signed(r['ret5'] * 100, 1)}%" if r["ret5"] is not None else "n/a"
        trs += (
            f'<tr><td><a class="tdmsym" href="/s/{esc(r["symbol"])}">{avatar(r["symbol"])}'
            f"<b>{esc(r['symbol'])}</b></a></td>"
            f"<td>{spark(r['spark'])}</td>"
            f'<td class="num-r">{r["close"]:,.2f}</td>'
            f'<td title="{esc(f"{words}. {tip}")}">{chip(one, kind)}{unusual}</td>'
            f'<td class="num-r">{five}</td><td>{_vol_cell(c)}</td>'
            f'<td class="wrap">{_insider_cell(c)}</td>'
            f'<td>{_filing_cell(c)}</td><td class="wrap">{_news_cell(c)}</td></tr>'
        )
    return (
        '<h2>Watchlist</h2><div class="tablewrap"><table class="wl"><tr><th>Symbol</th>'
        '<th>Last 40 days</th><th class="num-r">Close</th><th>1 day</th>'
        '<th class="num-r">5 days</th><th>Volatility, 20 days a year</th>'
        '<th class="wrap">Insiders, 90 days</th><th>Latest filing</th>'
        '<th class="wrap">Headlines naming it</th></tr>'
        f"{trs}</table></div>"
        '<p class="sub">From the local store only. Volatility is flagged when the last 20 '
        "days are wilder or calmer than 99% of earlier windows; insider counts are "
        "open-market trades; headline sentiment is the provider's score for the headlines "
        "that name the symbol.</p>"
    )


@widget(
    "changes",
    "What changed",
    "Overview",
    "A card per symbol with a row for each thing: tripwires, insiders, moves, filings.",
)
def changes(d: DeskData) -> str:
    if not (d.digest and d.rows):
        return ""
    out = "<h2>What changed</h2>" + changes_html(d.digest, d.glances)
    out += "".join(f"<p>{chip('check', 'bad')} {esc(w)}</p>" for w in d.digest.warnings)
    if d.digest.checks_run:
        out += (
            f'<p class="sub">{esc(d.digest.checks_line())}</p>'
            "<details><summary>How is this meant?</summary>"
            f'<p class="sub">{esc(d.digest.checks_note())} They describe the past and are '
            "not a signal.</p></details>"
        )
    return out


@widget(
    "setup_hint",
    "Not set up yet",
    "System",
    "Which optional settings are missing and what each one would unlock.",
    6,
)
def setup_hint(d: DeskData) -> str:
    return setup_html(d.specs, essential=False) if d.rows else ""


@widget(
    "context",
    "Rates, mood and odds",
    "Macro and mood",
    "Interest rates, positioning, fear and greed and prediction markets as small cards.",
    6,
)
def context(d: DeskData) -> str:
    if not d.digest:
        return ""
    out = ""
    cards = context_html(d.digest.macro, d.macro_lines, grouped=False)
    if cards:
        out += (
            f"<h2>Markets, mood and odds</h2>{cards}"
            '<p class="meta"><a href="/explore#macro">All series</a></p>'
        )
    n_events = len(d.digest.events) + d.digest.quiet_events
    if n_events:
        out += (
            f'<p class="sub">{n_events} world events in the last 48 hours. '
            '<a href="/brief">Morning picture</a></p>'
        )
    return out


@widget(
    "store_info",
    "What is in the store",
    "System",
    "How much your local store holds: prices, news, filings, insider trades, runs.",
)
def store_info(d: DeskData) -> str:
    return f"<p class=sub>In the store: {esc(d.info)}</p>" if d.info else ""


# ── attention: what retail is talking about ────────────────────────────────────────────────
