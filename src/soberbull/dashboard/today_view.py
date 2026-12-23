"""The Today page: a desk of cards, in the order a person asks the questions over breakfast.

How much, and who moved it? What is going on in the world? What is coming up? What deserves
attention? Is there anything new to read about? Each card says what is missing and gives one next
step when it is empty. On a wide screen the cards sit in a grid; on a phone they stack. Third-party
text (headlines, company names) always goes through `esc`. Every chart is inline SVG or CSS: no
script, nothing fetched from outside.
"""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import quote_plus

from .. import ask, glance, readable, reasons, today
from ..readable import signed
from .hero import RANGES, range_days, ranges_html
from .ideas_view import today_html as ideas_html
from .industries_view import today_html as industries_html
from .outlook_view import line_html
from .pulse_view import pulse_html
from .voices_view import today_html as voices_html
from .widgets import avatar, chip, esc, kpi, open_link, price_chart, spark

QUESTIONS = (
    "What changed since yesterday?",
    "What is coming up?",
    "Did insiders buy anything in the last 30 days?",
)
TODAY_RANGE = "3M"


def _pct(value: float) -> str:
    return f"{signed(value * 100, 1)}%".replace("-", "−")


def _tone(value: float) -> str:
    rounded = round(value * 100, 1)
    return "pos" if rounded > 0 else "neg" if rounded < 0 else ""


def _kind(value: float) -> str:
    return "bad" if round(value * 100, 1) < 0 else ""


def ask_html() -> str:
    chips = "".join(
        f'<a class="chip" href="/ask?q={quote_plus(q)}">{esc(q)}</a>' for q in QUESTIONS
    )
    return (
        '<form method="get" action="/ask" class="f askbox tdask" role="search">'
        '<label class="grow">Ask your desk<input type="search" name="q" '
        f'maxlength="{ask.MAX_QUESTION}" autocomplete="off" '
        'placeholder="How is my portfolio doing this week?"></label><button>Ask</button></form>'
        f'<p class="chips tdchips">{chips}</p>'
    )


def hero_html(t: today.Today, note, active: str = TODAY_RANGE) -> str:
    h = t.headline
    if h.kind == "none":
        return f'<section class="tdcell tdmain">{note(t.gaps.get("headline", ""))}</section>'
    big = ""
    if h.ret is not None:
        arrow = "▲" if round(h.ret * 100, 1) > 0 else "▼" if round(h.ret * 100, 1) < 0 else "•"
        money = f"<small>{esc(h.money)}</small>" if h.money else ""
        big = f'<p class="tdnum {_tone(h.ret)}"><i>{arrow}</i> {_pct(h.ret)} {money}</p>'
    story = f" {esc(h.story)}" if h.story else ""
    stale = f'<p class="meta tdstale">{esc(h.note)}</p>' if h.note else ""
    chart = ""
    if t.history is not None and len(t.history) >= 2:
        line = price_chart(
            t.history, None, "", (), range_days(active), "value of your holdings", 230
        )
        chart = (
            f'{ranges_html("/today", active)}<div class="chartbox herochart">{line}</div>'
            '<p class="meta">The line is your <b>current</b> holdings priced with the stored '
            "history (cash not included), not what your account held on those days.</p>"
        )
    return (
        '<section class="tdcell tdmain" aria-label="Where you stand">'
        f'{big}<p class="tdline">{esc(h.text)}{story}</p>{stale}{chart}</section>'
    )


def figures_html(t: today.Today) -> str:
    """Key figures beside the line: the value, five days, against cost, the usual swing."""
    if t.value is None:
        return ""
    tiles = kpi(
        "Value",
        f"{t.value:,.0f}",
        f" {t.currency}",
        f"{t.invested:,.0f} invested + {t.cash:,.0f} cash",
    )
    if t.ret5 is not None:
        tiles += kpi("5 days", signed(t.ret5 * 100, 1), "%", "with today's holdings", _kind(t.ret5))
    if t.pnl_pct is not None:
        tiles += kpi(
            "Against cost", signed(t.pnl_pct * 100, 1), "%", "what you paid", _kind(t.pnl_pct)
        )
    if t.vol is not None:
        tiles += kpi("Typical swing", f"{t.vol * 100:.0f}", "% a year", "how much it moves", "")
    return (
        '<section class="tdcell tdfig" aria-label="Key figures">'
        f'<div class="kpis">{tiles}</div></section>'
    )


def _basis(d: today.Driver) -> float:
    """What the bar shows: the part of the portfolio's move, else the holding's own move."""
    return d.points if d.points is not None else d.ret * 100


def _move_bar(basis: float, top: float) -> str:
    """A bar that grows to the right for a plus and to the left for a minus, on the scale of its
    neighbours (the biggest one fills half the track)."""
    if not basis or not top:
        return '<span class="dv" aria-hidden="true"></span>'
    kind = "pos" if basis > 0 else "neg"
    return (
        f'<span class="dv" aria-hidden="true"><i class="{kind}" '
        f'style="width:{abs(basis) / top * 50:.1f}%"></i></span>'
    )


def _ask_sources(symbol: str, more: str = "") -> str:
    return (
        f'<a class="tdwhy" href="/explore?symbol={esc(symbol)}&amp;run=1#result">'
        f"Why did it move?{more}</a>"
    )


def drivers_html(t: today.Today, note) -> str:
    title = "<h2>What moved it</h2>"
    if not t.drivers:
        return title + note(t.gaps.get("drivers", "Nothing to split up yet."))
    top = max(abs(_basis(d)) for d in t.drivers)
    explained = {r.symbol for r in t.reasons}
    rows = []
    for d in t.drivers:
        parts = []
        if d.money:
            share = f", {signed(d.points, 1)} points of the day's move" if d.points else ""
            parts.append(f"{d.money}{share}")
        if d.market:
            parts.append(d.market)
        if d.weight is not None:
            parts.append(f"{d.weight * 100:.0f}% of the value")
        facts = " · ".join(esc(p) for p in parts)
        flags = "".join(chip(f) for f in d.flags)
        why = (
            f'<a class="tdwhy" href="#why-{esc(d.symbol)}">What fits this move</a>'
            if d.symbol in explained
            else _ask_sources(d.symbol)
            if d.why
            else ""
        )
        rows.append(
            f'<li class="tdm"><a class="tdmsym" href="/s/{esc(d.symbol)}">{avatar(d.symbol)}'
            f"<b>{esc(d.symbol)}</b></a>"
            f'<span class="tdchg {_tone(d.ret)}">{_pct(d.ret)}</span>{_move_bar(_basis(d), top)}'
            f"{spark(d.spark, d.symbol)}"
            f'<span class="tdfacts">{facts}</span><span class="tdflags">{flags}{why}</span></li>'
        )
    return (
        f'{title}<ul class="tdlist2" aria-label="What moved it">{"".join(rows)}</ul>'
        "<p class=\"meta\">Bars show each holding's part of the day's move, all on one scale. "
        "It says what moved, not why; a flag is something stored that deserves a look.</p>"
    )


def _split_html(r: reasons.Reason) -> str:
    """The move as two bars on one scale: the part its benchmark accounts for, and the rest."""
    if r.market is None or r.own is None or r.market_ret is None:
        return ""
    top = max(abs(r.market), abs(r.own))
    rows = (
        ("Market", r.market, f"{r.market_name} {_pct(r.market_ret)}, beta {reasons.beta_words(r)}"),
        ("Its own", r.own, "what the market leaves over"),
    )
    cells = "".join(
        f'<li><b>{name}</b><span class="tdchg {_tone(value)}">{_pct(value)}</span>'
        f'{_move_bar(value, top)}<span class="tdfacts">{esc(note)}</span></li>'
        for name, value, note in rows
    )
    return f'<ul class="rsplit" aria-label="Market and its own part">{cells}</ul>'


def evidence_html(r: reasons.Reason) -> str:
    """What was published around the move, each with its time against the closing bell."""
    rows = "".join(
        f'<li><span class="rwhen">{esc(e.when)}{chip(e.timing)}</span>'
        f'<span class="tdnt">{esc(e.text)}<small class="meta"> {esc(e.source)}</small></span>'
        f"{open_link(e.url)}</li>"
        for e in r.evidence
    )
    label = f"Published around the move of {esc(r.symbol)}"
    return f'<ul class="rlist" aria-label="{label}">{rows}</ul>' if rows else ""


def reasons_html(t: today.Today) -> str:
    """One block per large move (on a quiet day for the biggest one): verdict, split, evidence."""
    if not t.reasons:
        return ""
    following = {o.symbol: line_html(o) for o in t.outlooks}
    blocks = []
    for r in t.reasons:
        facts = [f"Peers: {reasons.peers_line(r)}"] if r.peers else []
        if r.volume is not None:
            facts.append(f"Volume: {r.volume:.1f} times the usual")
        seen = f'<p class="tdfacts">{esc(" · ".join(facts))}</p>' if facts else ""
        find = (
            f' <a href="/peers?symbol={esc(r.symbol)}">Find similar companies</a>'
            if not r.peers
            else ""
        )
        gaps = f'<p class="meta">{esc(" ".join(r.gaps))}{find}</p>' if r.gaps else ""
        blocks.append(
            f'<article class="reason" id="why-{esc(r.symbol)}">'
            f'<h3><a class="tdmsym" href="/s/{esc(r.symbol)}">{avatar(r.symbol)}'
            f'<b>{esc(r.symbol)}</b></a><span class="tdchg {_tone(r.ret)}">{_pct(r.ret)}</span></h3>'
            f'<p class="rverdict">{esc(r.verdict)}</p>{_split_html(r)}{seen}{evidence_html(r)}'
            f"{gaps}{following.get(r.symbol, '')}<p>{_ask_sources(r.symbol, ' Full report with chart')}</p></article>"
        )
    return (
        f"<h2>What fits the move</h2>{''.join(blocks)}"
        '<p class="meta">From stored data only. Moving together or being published in time fits a '
        "move; it does not prove the cause.</p>"
    )


def markets_html(t: today.Today, note) -> str:
    title = "<h2>Markets and rates</h2>"
    if not t.markets:
        return title + note(t.gaps.get("backdrop", ""))
    tiles = "".join(
        f'<li class="mtile"><span class="mlabel">{esc(m["label"])}</span>'
        f'<b class="mval">{esc(m["display"])}</b><span class="mchg">{esc(m["change"])}</span>'
        f"{spark(m['spark'], m['label'], neutral=True)}</li>"
        for m in t.markets
    )
    return (
        f'{title}<ul class="mtiles" aria-label="Markets and rates">{tiles}</ul>'
        '<p class="meta">What moved since the last reading, with the last values stored.</p>'
    )


def world_html(t: today.Today, note, now: datetime) -> str:
    title = "<h2>In the world</h2>"
    if not t.headlines:
        return title + note(t.gaps.get("world", ""))
    rows = []
    for n in t.headlines:
        age = readable.ago(n["published"], now) if n.get("published") else ""
        who = " · ".join(x for x in (n.get("publisher") or n.get("source") or "", age) if x)
        rows.append(
            f'<li class="tdnews">{avatar(n["symbol"])}<span class="tdnt"><b>{esc(n["symbol"])}</b> '
            f'{esc(n["title"])}<small class="meta"> {esc(who)}</small></span>'
            f"{open_link(n.get('url') or '')}</li>"
        )
    return (
        f'{title}<ul class="list tdlist" aria-label="Headlines">{"".join(rows)}</ul>'
        '<p class="meta">Third-party text. A headline near a move in time is not its cause.</p>'
    )


def _name(a: glance.Ahead) -> str:
    return f'<a href="{esc(a.link)}">{esc(a.text)}</a>' if a.link else esc(a.text)


def ahead_html(t: today.Today, note) -> str:
    out = ["<h2>Coming up</h2>"]
    today_date = today.date_of(t.today)
    for name, items in today.days_group(t):
        rows = "".join(
            f'<li class="tdahead"><span class="tdwhen">{esc(glance.when_words(a.when, today_date))}'
            f"<small>{a.when:%a} {a.when.day} {a.when:%b}</small></span>"
            f"{_name(a)}"
            f"{chip('estimate') if a.estimated else ''}</li>"
            for a in items
        )
        out.append(f'<p class="mv-sub">{esc(name)}</p><ul class="list tdlist">{rows}</ul>')
    if not t.ahead:
        out.append(note(t.gaps.get("ahead", "")))
    if "calendar" in t.gaps:
        out.append(f'<p class="meta">{esc(t.gaps["calendar"])}</p>')
    return "".join(out)


def watch_html(t: today.Today) -> str:
    items = "".join(f"<li>{esc(w)}</li>" for w in t.watch)
    body = (
        f'<ul class="list tdlist" aria-label="Keep an eye on">{items}</ul>'
        if items
        else '<p class="sub">Nothing stands out: no tripwire is close and no holding carries '
        "more than its share of the risk.</p>"
    )
    return f"<h2>Keep an eye on</h2>{body}"


def _cell(name: str, body: str) -> str:
    anchor = (
        ' id="w-coming_up"' if name == "ahead" else ""
    )  # where "All dates" goes, as on the desk
    return f'<section class="tdcell td-{name}"{anchor}>{body}</section>'


def page_body(t: today.Today, note, now: datetime | None = None, active: str = TODAY_RANGE) -> str:
    now = now or datetime.now(UTC)
    active = active if active in dict(RANGES) else TODAY_RANGE
    day = datetime.fromisoformat(t.today)
    head = f'<h1>Today</h1><p class="sub">{day:%A} {day.day} {day:%B}</p>'
    grid = "".join(
        [
            hero_html(t, note, active),
            figures_html(t),
            '<div class="tdcol tdleft">',
            _cell("moved", drivers_html(t, note)),
            _cell("reasons", reasons_html(t)) if t.reasons else "",
            _cell("world", world_html(t, note, now)),
            _cell("industries", industries_html(t.industries, now)),
            '</div><div class="tdcol tdright">',
            _cell("markets", markets_html(t, note)),
            _cell("ahead", ahead_html(t, note) + watch_html(t)),
            _cell("voices", voices_html(t.voices)) if t.voices.stocks else "",
            "</div>",
            _cell("ideas", ideas_html(t.ideas, t.chatter)),
        ]
    )
    return (
        f'{head}{pulse_html(t.pulse)}{ask_html()}<div class="tdgrid">{grid}</div>'
        '<p class="updaterow"><a class="button ghost" href="/portfolio">Full portfolio</a>'
        '<a class="button ghost" href="/brief">Morning brief</a>'
        '<a class="button ghost" href="/">Your desk</a></p>'
    )
