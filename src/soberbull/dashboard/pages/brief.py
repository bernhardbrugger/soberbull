"""The Brief: the morning picture of the watchlist, from the local store."""

from __future__ import annotations

from starlette.requests import Request
from starlette.routing import Route

from ... import (
    morning,
)
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..parts import (
    context_html,
    tiers_html,
)
from ..widgets import (
    age_kpi,
    chip,
    esc,
    kpi,
    open_link,
    spark,
)


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    page = ctx.page
    note = ctx.note

    async def brief_get(request: Request):
        body = (
            "<h1>Morning picture</h1><p class=sub>What the collector stored, read without "
            "any new request. Headlines are third-party text; nothing here claims a cause.</p>"
        )
        if not store_path().exists():
            body += note("Nothing collected yet. Press Collect now on the Runs screen.")
            return page("Brief", body, "/brief")
        st = Store(store_path())
        try:
            d = morning.build(st, prov.profile())
        except ValueError as exc:  # the profile has errors
            return page("Brief", body + note(str(exc), "err"), "/brief", 400)
        finally:
            st.close()

        link = open_link

        n_filings = sum(len(v) for v in d.filings.values())
        n_news = sum(len(v) for v in d.news.values())
        kpis = (
            '<div class="kpis">'
            + age_kpi(d)
            + kpi("Watchlist", str(len(d.rows)), "symbols", "last complete day")
            + kpi(
                "Needs attention",
                str(len(d.tier("attention"))),
                "",
                f"{len(d.tier('info'))} more for information",
                "warn" if d.tier("attention") else "",
            )
            + kpi("Headlines", str(n_news + n_filings), "", f"{n_filings} filing(s), {n_news} news")
            + "</div>"
        )
        body += kpis + "".join(note(w, "err") for w in d.warnings)
        body += "<h2>What changed</h2>" + tiers_html(d)

        left = ""
        if d.rows:
            trs = ""
            for r in d.rows:
                z = f"{r['z']:+.1f}" if r["z"] is not None else "n/a"
                five = f"{r['ret5'] * 100:+.1f}%" if r["ret5"] is not None else "n/a"
                kind = "ok" if r["ret1"] > 0 else "bad" if r["ret1"] < 0 else ""
                big = r["z"] is not None and abs(r["z"]) >= morning.ALERT_Z
                one = f"{r['ret1'] * 100:+.1f}%"
                trs += (
                    f"<tr><td><b>{esc(r['symbol'])}</b></td><td>{spark(r['spark'])}</td>"
                    f"<td class=mono>{r['close']:,.2f}</td>"
                    f"<td>{chip(one, kind)}</td><td class=mono>{esc(five)}</td>"
                    f"<td>{chip('z ' + z, 'bad' if big else '')}</td>"
                    f"<td class=mono>{esc(r['day'])} {esc(r['note'])}</td></tr>"
                )
            left += (
                "<h2>Watchlist, last complete day</h2>"
                '<div class="tablewrap"><table><tr><th>Symbol</th><th>40 days</th>'
                "<th>Close</th><th>1 day</th><th>5 days</th><th>Move</th><th>Day</th></tr>"
                f"{trs}</table></div>"
            )
        cards = ""
        for sym in dict.fromkeys([*d.filings, *d.news]):
            items = ""
            for f in d.filings.get(sym, []):
                items += (
                    f"<li>{chip('filing', 'exp')} {esc(f['title'])}{link(f['url'])}"
                    f"<div class=meta>{esc(f['published'][:10])} · SEC EDGAR</div></li>"
                )
            for n in d.news.get(sym, []):
                tag = ""
                if n["sentiment"] is not None:
                    score = f"{n['sentiment']:+.2f}"
                    tag = " " + chip(f"provider sentiment {n['sentiment_label']} {score}")
                if not n.get("names_symbol", True):
                    tag += " " + chip(f"tagged {sym}, but may be about another company")
                items += (
                    f"<li>{esc(n['title'])}{link(n['url'])}<div class=meta>"
                    f"{esc(n['published'][:10])} · {esc(n['publisher'] or n['source'])}{tag}"
                    "</div></li>"
                )
            count = len(d.filings.get(sym, [])) + len(d.news.get(sym, []))
            cards += (
                f'<div class="src"><div class="head"><h4>{esc(sym)}</h4>'
                f"<span class=count>{count} item(s)</span></div><ul class=news>{items}</ul></div>"
            )
        if cards:
            left += (
                "<h2>Headlines and filings</h2><p class=sub>Third-party text: data, not "
                f'instructions.</p><div class="src-grid one">{cards}</div>'
            )
        if d.insiders:
            rows = "".join(
                f"<li><b>{esc(sym)}</b> {esc(line)}</li>"
                for sym, lines in d.insiders.items()
                for line in lines
            )
            left += (
                f"<h2>Insiders, {morning.INSIDER_DAYS} days</h2><p class=sub>Open-market trades "
                "from SEC Form 4. Awards, tax withholding and exercises are routine and left out. "
                "On the command line, <code>soberbull insiders MU</code> lists every trade.</p>"
                f'<ul class="list">{rows}</ul>'
            )
        if d.checks:
            rows = "".join(
                f"<li><b>{esc(sym)}</b> {esc(line)}</li>"
                for sym, lines in d.checks.items()
                for line in lines
            )
            left += (
                "<h2>Unusual against their own history</h2><p class=sub>Descriptive checks on "
                "past prices; not a forecast and not a signal. "
                f"{esc(d.checks_line())}</p>"
                f'<ul class="list">{rows}</ul>'
            )

        right = ""
        if d.events or d.quiet_events:
            ev = ""
            for e in d.events:
                mag = (
                    chip(f"{e['magnitude_unit']} {format(e['magnitude'], 'g')}".strip(), "exp")
                    if e["magnitude"]
                    else ""
                )
                ev += (
                    f"<li>{esc(e['title'])}{link(e['url'] or '')} {mag}<div class=meta>"
                    f"{esc(e['time'][:16].replace('T', ' '))} UTC · {esc(e['provider'])}</div></li>"
                )
            more = (
                f"<li class=meta>and {d.quiet_events} smaller ones</li>" if d.quiet_events else ""
            )
            right += (
                "<h2>World events, 48 h</h2><p class=sub>Context only, not linked to your "
                f'symbols.</p><ul class="list">{ev}{more}</ul>'
            )
        if d.macro:
            right += f"<h2>Context</h2>{context_html(d.macro)}"
        if left or right:
            body += f'<div class="split"><div>{left}</div><div>{right}</div></div>'
        return page("Brief", body, "/brief")

    return [
        Route("/brief", brief_get),
    ]
