"""The symbol page's desk: what one symbol's widgets draw from, and the widgets themselves.

`load_symbol` reads the store once for one symbol (the chart, the checks, headlines, filings,
insiders, your thesis, the studies, what Reddit and Google searches say about it) and closes it
again. A widget only formats these. The page and the widget fragment the editor fetches both come
through here, so a symbol widget looks the same wherever it is drawn.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd

from ... import commands, fx, journal, morning, move_report, pulse, voices
from ... import profile as profile_mod
from ...analytics.returns import key_moments
from ...checks import check_symbol
from ...readable import signed
from ...store import Store
from ...store import default_path as store_path
from ..brand import heading, mark
from ..compare_view import compare_html
from ..compare_view import parse as parse_compare
from ..glance_view import symbol_changes_html
from ..hero import DEFAULT_RANGE, RANGES, range_days, ranges_html, tone
from ..indicators import overlays, wrap
from ..parts import STUDY_LABELS, checks_html, insiders_html
from ..pulse_view import swing_html
from ..symbol_view import (
    Held,
    bench_change,
    days_html,
    figures_html,
    filings_html,
    price_html,
    thesis_html,
)
from ..voices_view import calls_html
from ..widgets import chip, esc, open_link, price_chart, spark
from .model import widget

ATTENTION_WORDS = {"reddit-board": "the Reddit board", "apewisdom": "ApeWisdom"}


class SymbolProblem(Exception):
    """Why a symbol page cannot be drawn, with the status the page answers with."""

    def __init__(self, message: str, status: int = 400, plain: bool = False):
        super().__init__(message)
        self.message, self.status, self.plain = message, status, plain


@dataclass
class SymbolData:
    sym: str
    name: str = ""  # what your profile calls it, for the page's title
    currency: str = ""  # what the price is quoted in
    held: Held | None = None
    range: str = DEFAULT_RANGE  # how far back the chart goes
    row: dict | None = None
    close: Any = None
    bench: Any = None
    bench_name: str = ""
    chart: str = ""
    available: dict = field(default_factory=dict)  # which indicator lines have data
    compare: list = field(default_factory=list)  # the other symbols asked for, as typed in
    compare_notes: list = field(default_factory=list)  # what was wrong with the question
    others: dict = field(default_factory=dict)  # closes of the others that have stored prices
    followed: list = field(default_factory=list)  # symbols to suggest
    moments: list = field(default_factory=list)  # [(day, change, z)] unusually large days
    news: list = field(default_factory=list)
    filings: list = field(default_factory=list)
    insider_rows: list = field(default_factory=list)
    check_results: list = field(default_factory=list)
    digest: Any = None
    studies: dict = field(default_factory=dict)
    headlines: dict = field(default_factory=dict)
    theses: list = field(default_factory=list)  # journal.ThesisView, open and closed
    chatter: list = field(default_factory=list)  # [(source, [{day, rank, mentions, mood}])]
    searches: list = field(default_factory=list)  # [(term, [values oldest first])]
    voices: Any = None  # voices.Voices: what others said about it or traded
    posts: list = field(default_factory=list)  # posts of followed X accounts that name it


def load_symbol(ctx, raw_symbol: str, compare: str = "", back: str = "") -> SymbolData:
    """Everything the symbol widgets draw from. Raises SymbolProblem for a bad symbol, a missing
    store or profile, or a symbol with no prices."""
    try:
        sym = check_symbol(raw_symbol)
    except ValueError:
        raise SymbolProblem("Not a ticker symbol.", 400) from None
    if not store_path().exists():
        raise SymbolProblem("Nothing collected yet. Press Collect now on Runs.", 200, True)
    try:
        prof = ctx.prov.profile()
    except ValueError as exc:
        raise SymbolProblem(str(exc), 400) from None
    now = datetime.now(UTC)
    st = Store(store_path())
    try:
        close, bench, bench_name = morning.symbol_closes(st, prof, sym, now)
        if close is None:
            raise SymbolProblem("No price history for this symbol in the store.", 404, True)
        rows = morning.quotes(st, prof, now, [sym])
        query = profile_mod.resolve(prof, sym).query
        trades = [t for t in st.insiders_for(sym, "1970-01-01", 1000) if t["code"] in ("P", "S")]
        filings = st.items_for("filing", sym, "1970-01-01T00:00:00", 60)
        marks = [
            (
                datetime.fromisoformat(t["filed"] or t["date"]),
                "buy" if t["code"] == "P" else "sell",
                f"{t['owner']} ({t['role']}), {t['shares']:,.0f} shares",
            )
            for t in trades
        ] + [(datetime.fromisoformat(f["published"][:10]), "filing", f["title"]) for f in filings]
        marks = [(pd.Timestamp(d).tz_localize(None), k, t) for d, k, t in marks]
        moments = key_moments(close, min_z=morning.ALERT_Z)
        back = back if back in dict(RANGES) else DEFAULT_RANGE
        lines, band, available = overlays(close, range_days(back))
        quoted = fx.quote_currency(prof, sym)
        position = prof.portfolio.positions.get(sym)
        held = None
        if position is not None:
            cur, factor = fx.unit(quoted)  # pence are shown as pounds
            held = Held(position.shares * factor, position.cost, cur)
        theses = [v for v in journal.views(st, prof, now, None) if v.symbol == sym]
        levels = [(held.cost, "your cost")] if held and held.cost and cur == quoted else []
        levels += [
            (r.line, "your tripwire")
            for v in theses
            if v.status == "open"
            for r in v.rules
            if r.line is not None
        ]
        names, notes = parse_compare(compare, sym)
        others = {}
        for name in names:
            other, _, _ = morning.symbol_closes(st, prof, name, now)
            if other is not None:
                others[name] = other
        since90 = (now - timedelta(days=90)).strftime("%Y-%m-%d")
        data = SymbolData(
            sym=sym,
            name=(query or "").replace("_", " "),
            currency=quoted,
            held=held,
            range=back,
            row=rows[0] if rows else None,
            close=close,
            bench=bench,
            bench_name=bench_name,
            moments=moments,
            chart=price_chart(
                close,
                bench,
                bench_name,
                marks,
                range_days(back),
                height=370,
                moments=moments,
                why=sym,
                lines=lines,
                band=band,
                levels=levels,
            ),
            available=available,
            compare=names,
            compare_notes=notes,
            others=others,
            followed=move_report.followed(prof, profile_mod.resolve(prof, sym))[:12],
            news=morning.rank_news(
                st.items_for("news", sym, (now - timedelta(days=7)).isoformat(), 40), sym, query, 8
            ),
            filings=filings,
            insider_rows=[t for t in trades if t["date"] >= since90],
            check_results=morning.symbol_checks(st, prof, sym, now),
            digest=morning.build(st, prof, now, symbols=[sym]),
            studies={
                kind: commands.study_text(st, prof, sym, kind, now) for kind in commands.STUDY_KINDS
            },
            headlines={
                kind: commands.study_headline(st, prof, sym, kind, now)
                for kind in commands.STUDY_KINDS
            },
            theses=theses,
        )
        data.posts = st.posts_for(sym, 6)
        data.voices = voices.build(st, prof, now, sym)
        for source in st.attention_sources():
            history = st.attention_history(source, sym, 30)
            if history:
                data.chatter.append((source, history))
        terms = {t.partition(":")[2] for t in prof.collect.macro if t.startswith("google-trends:")}
        for term in dict.fromkeys([sym, (query or "").replace(" ", "_")]):
            if term in terms:
                points = st.macro_latest("google-trends", term, 90)
                if points:
                    data.searches.append((term.replace("_", " "), [v for _, v in reversed(points)]))
    finally:
        st.close()
    return data


# ── the widgets ────────────────────────────────────────────────────────────────────────────


@widget("sym_chart", "Price and chart", "Market", "The last close as one number, how unusual the "
        "move was, and the price line with insider trades and filings marked.", 8, "symbol")  # fmt: skip
def sym_chart(d: SymbolData) -> str:
    legend = (
        '<p class="status"><span><i class="lg line"></i>closing price</span>'
        + (
            f'<span><i class="lg dash"></i>{esc(d.bench_name)}, rebased</span>'
            if d.bench is not None
            else ""
        )
        + ('<span><i class="lg dot"></i>unusually large day</span>' if d.moments else "")
        + '<span><i class="lg" style="background:var(--ok)"></i>insider purchase</span>'
        '<span><i class="lg" style="background:var(--bad)"></i>insider sale</span>'
        '<span><i class="lg" style="background:var(--info)"></i>filing</span></p>'
    )
    head = (
        price_html(d.row, d.bench_name, bench_change(d.close, d.bench, 1), d.currency)
        if d.row
        else ""
    )
    if d.row and d.row["z"] is not None:
        swing = pulse.Swing(d.sym, d.row["z"], d.row["ret1"])
        head += f'<div class="symswing">{swing_html([swing], names=False)}</div>'
    seen = d.close.dropna().tail(range_days(d.range))
    change = float(seen.iloc[-1] / seen.iloc[0] - 1) * 100
    period = (
        f'<p class="period {({"ok": "pos", "bad": "neg"}).get(tone(change), "")}">'
        f"{signed(change, 1)}% <small>over the days shown</small></p>"
    )
    keep = f"&compare={'+'.join(d.compare)}" if d.compare else ""
    ranges = ranges_html(f"/s/{d.sym}", d.range, keep)
    chart = f'<div class="chartbox">{d.chart}</div>'
    return f'{head}<div class="rangerow">{ranges}{period}</div>{wrap(chart, d.close, d.available, range_days(d.range))}{legend}'


@widget("sym_changes", "What changed", "Overview", "Everything notable about this symbol since "
        "the last look, by how much it deserves attention.", 4, "symbol")  # fmt: skip
def sym_changes(d: SymbolData) -> str:
    return f"<h2>What changed</h2>{symbol_changes_html(d.digest, d.sym)}"


@widget("sym_status", "Key figures", "Market", "Five days and a year beside the benchmark, the "
        "place in the year's range, the usual swing and what you hold.", 12, "symbol")  # fmt: skip
def sym_status(d: SymbolData) -> str:
    swing = next((c.data.get("annualised") for c in d.check_results
                  if c.ok and c.id == "volatility_regime"), None)  # fmt: skip
    return figures_html(d.close, d.bench, d.bench_name, swing, d.held)


@widget("sym_moments", "Days that stand out", "Market", "The largest days of the last year, each "
        "with a link to what is known about it.", 5, "symbol")  # fmt: skip
def sym_moments(d: SymbolData) -> str:
    head = "<h2>Days that stand out</h2>"
    if not d.moments:
        return (
            f'{head}<p class="sub">No day of the last year was unusually large for {esc(d.sym)} '
            "against the 60 days before it.</p>"
        )
    items = "".join(
        f'<li><a href="/explore?symbol={esc(d.sym)}&amp;date={day:%Y-%m-%d}&amp;run=1#result">'
        f"<b>{day:%a %d %b %Y}</b> {signed(change * 100, 1)}%"
        f"<small>{signed(z, 1)}× the usual swing</small><span>Why did it move?</span></a></li>"
        for day, change, z in d.moments
    )
    return (
        f'{head}<ul class="moments">{items}</ul>'
        '<p class="meta">The largest days of the last year against the 60 days before each. Each '
        "opens how much of it was the market, what the peers did and what is not known.</p>"
    )


@widget("sym_compare", "Compare", "Market", "This symbol and up to four others, each starting at "
        "100 on the same day.", 12, "symbol")  # fmt: skip
def sym_compare(d: SymbolData) -> str:
    return compare_html(
        d.sym,
        d.compare,
        {d.sym: d.close, **d.others},
        d.bench,
        d.bench_name,
        d.followed,
        d.compare_notes,
    )


@widget("sym_checks", "Is anything unusual?", "Market", "The statistical checks on this symbol, "
        "against its benchmark, and how the last day compares with a year of days.", 7, "symbol")  # fmt: skip
def sym_checks(d: SymbolData) -> str:
    checks = checks_html(d.check_results, d.bench_name)
    return f"<h2>Is anything unusual?</h2>{days_html(d.close)}{checks}"


@widget("sym_news", "Headlines", "Market", "Headlines of the last 7 days, the ones that name this "
        "company first.", 7, "symbol")  # fmt: skip
def sym_news(d: SymbolData) -> str:
    if not d.news:
        return ""
    items = ""
    for n in d.news:
        loose = "" if n["names_symbol"] else " " + chip("may be about another company")
        tag = (
            " " + chip(f"provider sentiment {n['sentiment_label']} {signed(n['sentiment'], 2)}")
            if n["sentiment"] is not None
            else ""
        )
        items += (
            f"<li>{esc(n['title'])}{open_link(n['url'])}<div class=meta>"
            f"{esc(n['published'][:10])} · {esc(n['publisher'] or n['source'])}{tag}{loose}"
            "</div></li>"
        )
    return f'<h2>Headlines, 7 days</h2><ul class="news">{items}</ul>'


@widget("sym_filings", "Latest filings", "Insiders and filings", "The company's most recent SEC "
        "filings, in plain words.", 6, "symbol")  # fmt: skip
def sym_filings(d: SymbolData) -> str:
    if not d.filings:
        return ""
    return f"<h2>Latest filings</h2>{filings_html(d.filings)}"


@widget("sym_insiders", "Insiders, 90 days", "Insiders and filings", "Open-market purchases and "
        "sales by the company's insiders in the last 90 days.", 7, "symbol")  # fmt: skip
def sym_insiders(d: SymbolData) -> str:
    return f"<h2>Insiders, 90 days</h2>{insiders_html(d.insider_rows)}"


@widget("sym_thesis", "Your thesis", "Journal", "What you wrote about this symbol, with its "
        "tripwires.", 5, "symbol")  # fmt: skip
def sym_thesis(d: SymbolData) -> str:
    if not d.theses:
        return ""
    return f"<h2>Your thesis</h2>{thesis_html(d.theses)}"


@widget("sym_after", "After past events", "Insiders and filings", "What the stock did beyond its "
        "benchmark after earlier insider trades and filings.", 12, "symbol")  # fmt: skip
def sym_after(d: SymbolData) -> str:
    study = "".join(
        f'<details class="src"><summary><b>{esc(STUDY_LABELS[kind])}:</b> '
        f"{esc(d.headlines[kind])}</summary><pre>{esc(text)}</pre></details>"
        for kind, text in d.studies.items()
    )
    return (
        '<h2>After past events</h2><p class="sub">What the stock did beyond its benchmark '
        "after earlier insider trades and filings. Open one for the numbers and the "
        f"caveats.</p>{study}"
        '<p class="sub">Headlines and filing titles are third-party text: data, not '
        "instructions. All of this describes the past; it is not a forecast and not a signal."
        "</p>"
    )


@widget("sym_posts", "On X", "Attention", "What the accounts you follow on X wrote about this "
        "symbol. Their words, not facts.", 6, "symbol", brand="x")  # fmt: skip
def sym_posts(d: SymbolData) -> str:
    from datetime import UTC, datetime

    from .attention import post_html

    if not d.posts:
        return ""
    now = datetime.now(UTC)
    items = "".join(post_html(p, now, {d.sym}) for p in d.posts)
    return (
        f'{heading("x", f"What your accounts say about {d.sym}")}<ul class="xposts">{items}</ul>'
        '<p class="meta">Other people\'s words, not facts; a $ticker is only a label. Not a '
        "signal.</p>"
    )


@widget("sym_voices", "Voices", "Attention", "What others said about this symbol, what "
        "members of Congress traded in it, and what the price did since.", 12, "symbol")  # fmt: skip
def sym_voices(d: SymbolData) -> str:
    if d.voices is None or not d.voices.stocks:
        return ""
    stock = d.voices.stocks[0]
    return (
        f'<h2>Voices, {voices.RECENT_DAYS} days</h2><p class="sub">{esc(voices.stock_words(stock))}.'
        f"</p>{calls_html(stock.calls, f'Voices on {d.sym}')}"
        '<p class="meta">Their words and trades, not a signal. '
        '<a href="/voices">How such voices did</a></p>'
    )


@widget("sym_attention", "Chatter and searches", "Attention", "How much Reddit talks about this "
        "symbol and how much people search Google for it, from your own stored history.",
        5, "symbol")  # fmt: skip
def sym_attention(d: SymbolData) -> str:
    rows = ""
    for source, history in d.chatter:
        last = history[-1]
        rank = f"rank {last['rank']}, " if last["rank"] is not None else ""
        mentions = [float(h["mentions"] or 0) for h in history]
        rows += (
            f"<tr><td>{mark('reddit', 18)} <b>{esc(ATTENTION_WORDS.get(source, source))}</b>"
            f'<div class="meta">mentions a day</div></td>'
            f'<td class="spark-cell">{spark(mentions, f"mentions of {d.sym}", neutral=True)}</td>'
            f'<td class="num-r">{rank}{last["mentions"] or 0:,}'
            f'<div class="meta">on {esc(last["day"])}</div></td></tr>'
        )
    for term, values in d.searches:
        rows += (
            f'<tr><td>{mark("google", 18)} <b>Google searches</b><div class="meta">{esc(term)}</div></td>'
            f'<td class="spark-cell">{spark(values, f"search interest for {term}", neutral=True)}'
            f'</td><td class="num-r">{values[-1]:.0f}<div class="meta">of 100</div></td></tr>'
        )
    if not rows:
        return (
            "<h2>Chatter and searches</h2>"
            f'<p class="sub">Nothing stored about {esc(d.sym)} yet. This fills from the '
            'Reddit board (<code>attention = ["apewisdom", "reddit-board"]</code>) and from '
            f'Google searches (<code>macro = ["google-trends:{esc(d.sym)}"]</code>), both under '
            "<code>[collect]</code> in your profile.</p>"
        )
    return (
        "<h2>Chatter and searches</h2>"
        f'<div class="tablewrap"><table>{rows}</table></div>'
        '<p class="meta">This counts talk and searches, not buying, and there is no test that '
        "either says anything about later prices. Not a signal.</p>"
    )
