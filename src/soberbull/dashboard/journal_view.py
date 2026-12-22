"""The journal in plain words: a thesis as a few readable parts, the ledger as a sentence and a table.

Every sentence describes what the stored data say. A tripped tripwire means "look again", never
"sell"; a ledger line that does not survive the correction is called what it is: an ordinary result.
The exact text (`journal.thesis_lines`, `journal.ledger_text`) stays available beneath.
"""

from __future__ import annotations

from .. import journal
from ..readable import signed
from .widgets import chip, esc, spark

STATE = {True: ("tripped", "bad"), False: ("quiet", "ok"), None: ("cannot tell yet", "exp")}

TRIPWIRE_HELP = (
    ("below:70", "a close at or below 70"),
    ("above:120", "a close at or above 120 (a target reached)"),
    ("loss:20", "a close 20% or more under your entry price (needs an entry price)"),
    ("insider-sales:2", "2 or more different insiders selling on the open market"),
    ("filing:8-K", "a filing with “8-K” in its title (a company report)"),
)


def _pct(x: float) -> str:
    return f"{signed(x * 100, 1)}%".replace("-", "−")


def since_sentence(v: journal.ThesisView) -> str:
    """How the stock did since the thesis was written, against its benchmark."""
    if v.change is None:
        if v.last_day and not v.fresh:
            return (
                "No close after the day you wrote it yet (the last stored close is "
                f"{v.last_day}). Collect again to see how it did."
            )
        return "No prices are stored for this period yet: collect, and the comparison appears."
    word = "up" if v.change >= 0 else "down"
    text = (
        f"{v.symbol} is {word} {_pct(abs(v.change)).lstrip('+')} since you wrote this "
        f"({v.start_price:,.2f} → {v.end_price:,.2f})"
        if v.status == "open"
        else f"{v.symbol} was {word} {_pct(abs(v.change)).lstrip('+')} over the life of this thesis "
        f"({v.start_price:,.2f} → {v.end_price:,.2f})"
    )
    if v.excess is not None:
        side = "ahead of" if v.excess >= 0 else "behind"
        text += (
            f", while {v.bench_name} moved {_pct(v.bench_change or 0.0)}: "
            f"{abs(v.excess) * 100:.1f} points {side} its benchmark"
        )
    return text + "."


def rule_row(r: journal.RuleState) -> str:
    word, kind = STATE[r.fired]
    detail = f'<div class="meta">{esc(r.detail)}</div>' if r.detail else ""
    return f"<li>{chip(word, kind)} {esc(r.label[:1].upper() + r.label[1:])}{detail}</li>"


def thesis_body(v: journal.ThesisView) -> str:
    """The inside of one open thesis card: your words, how it went, the tripwires, the notes."""
    head = f"Written {v.created[:10]}"
    if v.entry_price:
        head += f" at {v.entry_price:,.2f}"
    if v.review_by:
        head += f" · review by {v.review_by}" + (" (overdue)" if v.overdue else "")
    out = (
        f'<p class="meta">{esc(head)}</p>'
        f'<blockquote class="own">{esc(v.text)}</blockquote>'
        f'<p class="meta">Your words, as written. A thesis is never edited; add a note instead.</p>'
        f"<p>{esc(since_sentence(v))}</p>"
    )
    if v.rules:
        trip = len(v.tripped)
        intro = (
            f"{trip} of {len(v.rules)} tripwires tripped: that says look again, not sell."
            if trip
            else f"None of your {len(v.rules)} tripwires has tripped."
        )
        out += f'<h3>Tripwires</h3><p class="sub">{esc(intro)}</p><ul class="list">'
        out += "".join(rule_row(r) for r in v.rules) + "</ul>"
    if v.notes:
        out += "<h3>Notes since</h3><ul class=list>" + "".join(
            f"<li><span class=meta>{esc(n['at'][:10])}</span> {esc(n['text'])}</li>"
            for n in v.notes
        )
        out += "</ul>"
    return out


def closed_table(closed: list[journal.ThesisView]) -> str:
    """Closed theses: when, how it went against the benchmark, what you wrote you learned."""
    rows = ""
    for v in closed:
        rows += (
            f"<tr><td><b>{esc(v.symbol)}</b> #{v.id}"
            f'<div class="meta">{esc(v.created[:10])} → {esc((v.closed or "")[:10])}</div></td>'
            f"<td>{esc(v.text)}</td><td>{esc(since_sentence(v))}</td>"
            f"<td>{esc(v.outcome or '')}</td></tr>"
        )
    return (
        '<div class="tablewrap"><table><tr><th>Thesis</th><th>What you believed</th>'
        f"<th>How it went</th><th>What you wrote you learned</th></tr>{rows}</table></div>"
    )


def tripwire_help_html() -> str:
    rows = "".join(f"<li><code>{esc(c)}</code> {esc(t)}</li>" for c, t in TRIPWIRE_HELP)
    return (
        '<p class="sub">A tripwire is a condition that should make you look at the thesis again. '
        "soberbull checks it against your stored data; it never buys or sells anything. One per "
        f'line:</p><ul class="list">{rows}</ul>'
    )


def ledger_html(looks: list[journal.Look], days: int, variants: int = 0) -> str:
    """The ledger as a sentence, a table and one folded explanation."""
    m = len(looks)
    passing = [x for x in looks if x.passes]
    survivors = [x for x in looks if x.survives]
    chance = journal.NOMINAL * m
    sentence = (
        f"In the last {days} days you asked {m} question{'s' if m != 1 else ''} of the data. "
        f"By luck alone, about {chance:.1f} of them would look interesting; "
        f"{len(passing)} did. After correcting for how many you asked, "
        f"{len(survivors)} still stand out."
    )
    out = f'<div class="lead-card"><p>{esc(sentence)}</p></div>'
    for x in survivors:
        mean = f"{signed(x.mean * 100, 2)}%" if x.mean is not None else "n/a"
        out += (
            f'<p class="meta"><b>Stands out:</b> {esc(x.name)}: on average {esc(mean)} over '
            f"{x.n} events.</p>"
        )
    rows = ""
    for x in sorted(looks, key=lambda x: x.p):
        if not x.testable:
            verdict = chip("too few events to say anything", "exp")
        elif x.survives:
            verdict = chip("stands out even after correcting", "ok")
        elif x.passes:
            verdict = chip("looks odd alone, ordinary once you count your other looks")
        else:
            verdict = chip("ordinary")
        rows += (
            f"<tr><td>{esc(x.name)}</td><td class=num-r>{x.n}</td>"
            f'<td class="num-r" title="How often luck alone gives a result this strong">{x.p:.3f}</td>'
            f'<td class="num-r" title="The same after counting every look you took">{x.q:.3f}</td>'
            f"<td>{verdict}</td></tr>"
        )
    out += (
        '<div class="tablewrap"><table><tr><th>What you asked</th><th class="num-r">Events</th>'
        '<th class="num-r">Chance by luck</th><th class="num-r">Corrected</th><th>Reading</th>'
        f"</tr>{rows}</table></div>"
    )
    if variants:
        out += (
            f'<p class="meta">You also ran {variants} exploratory variant'
            f"{'s' if variants != 1 else ''} of insider-scan filters in this period. Each is "
            "another way to find something.</p>"
        )
    out += (
        "<details><summary>Why count the questions?</summary>"
        "<p>Ask enough questions and some answers look striking by pure luck: with 20 questions, "
        "one will usually look “significant” at the usual 5% level. The ledger counts every study "
        "you run (on the command line, on a symbol page or through an assistant) and corrects "
        "for it. A question asked again with the same data counts once; a new filter or new "
        "data counts again. Checks on the brief are not counted here: they carry their own "
        "chance rate. It describes the past; it is not a forecast and not a signal.</p></details>"
    )
    return out


# ── the page in the reading order: where you stand, what needs a look ──────────────────────


def summary_sentence(open_v: list[journal.ThesisView], closed_n: int) -> str:
    """The whole journal in a sentence."""
    n = len(open_v)
    tripped = sum(1 for v in open_v if v.tripped)
    due = sum(1 for v in open_v if v.overdue)
    if not n:
        return f"You have no open theses{f' and {closed_n} closed' if closed_n else ''}."
    head = f"You have {n} open {'thesis' if n == 1 else 'theses'}"
    head += f" and {closed_n} closed." if closed_n else "."
    bits = []
    if tripped:
        bits.append(f"{tripped} {'has' if tripped == 1 else 'have'} a tripped tripwire")
    if due:
        bits.append(f"{due} {'is' if due == 1 else 'are'} due for review")
    said = " and ".join(bits)
    tail = (
        f" {said[:1].upper()}{said[1:]}: look again, not sell."
        if bits
        else " No tripwire has tripped and no review is due."
    )
    return head + tail


def _move(v: journal.ThesisView) -> str:
    if v.change is None:
        return '<span class="muted">no close since yet</span>'
    kind = "pos" if round(v.change * 100, 1) > 0 else "neg" if round(v.change * 100, 1) < 0 else ""
    text = f'<span class="{kind}">{esc(_pct(v.change))}</span>'
    if v.excess is not None:
        side = "ahead of" if v.excess >= 0 else "behind"
        text += (
            f' <span class="meta">{abs(v.excess) * 100:.1f} pts {side} {esc(v.bench_name)}</span>'
        )
    return text


def _tripwires(v: journal.ThesisView) -> str:
    if not v.rules:
        return '<span class="muted">none set</span>'
    if v.tripped:
        return chip(f"{len(v.tripped)} of {len(v.rules)} tripped", "bad")
    if all(r.fired is None for r in v.rules):
        return chip("cannot tell yet", "exp")
    return chip("quiet", "ok")


def glance_table(open_v: list[journal.ThesisView]) -> str:
    """Every open thesis in one row: how long, a small line since it was written, how far, the
    tripwires and whether a review is due. A symbol links to its card further down."""
    rows = ""
    for v in sorted(open_v, key=lambda v: (not v.tripped, not v.overdue, v.symbol)):
        line = spark(v.trail, f"{v.symbol} since you wrote the thesis") if len(v.trail) > 1 else ""
        due = chip("review due", "bad") if v.overdue else ""
        rows += (
            f'<tr><td><b><a href="#t-{v.id}">{esc(v.symbol)}</a></b> '
            f'<span class="meta">#{v.id}</span></td><td class="num-r">{v.age_days} d</td>'
            f'<td class="spark-cell">{line}</td><td>{_move(v)}</td><td>{_tripwires(v)} {due}</td></tr>'
        )
    return (
        '<div class="tablewrap"><table><tr><th>Thesis</th><th class="num-r">Age</th>'
        "<th>Since written</th><th>How it went</th><th>Tripwires</th></tr>"
        f"{rows}</table></div>"
    )


def attention_list(open_v: list[journal.ThesisView]) -> str:
    """The theses that want a second look (a tripwire tripped or a review due), each with why and
    a link to its card; or a plain sentence saying none does."""
    items = ""
    for v in open_v:
        why = [f"tripwire tripped: {r.label}" for r in v.tripped]
        if v.overdue:
            why.append(f"review was due on {v.review_by}")
        if not why:
            continue
        reasons = "".join(f"<li>{esc(w)}</li>" for w in why)
        items += (
            f'<div class="src"><div class="head"><h4><a href="/s/{esc(v.symbol)}">{esc(v.symbol)}'
            f'</a> <span class="meta">#{v.id}</span></h4></div><ul class="list">{reasons}</ul>'
            f'<p class="meta"><a href="#t-{v.id}">Open the thesis below</a> · {esc(since_sentence(v))}'
            "</p></div>"
        )
    if not items:
        return '<p class="sub">Nothing needs a second look: no tripwire has tripped and no review is due.</p>'
    return f'<div class="src-grid">{items}</div>'
