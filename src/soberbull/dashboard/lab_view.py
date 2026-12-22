"""The lab page parts: bullets, the trend picture, the weekday bars, the share bar, the table of
model tests and the range history shows for the next days. Inline SVG and HTML, no script."""

from __future__ import annotations

import pandas as pd

from ..analytics import backtest as bt
from ..analytics import timeseries as ts
from ..lab import DAYS, PLAIN, PLAIN_AHEAD, LabReport
from ..readable import signed
from .widgets import chip, esc

SHOWN = 500  # days of the history drawn
RECENT = 60  # days drawn before the fan


def _chart(w: int, h: int, css: str, label: str, body: str) -> str:
    """An SVG on a canvas of its own size (a phone gets a narrower canvas, so text stays legible).
    `body` is the finished drawing."""
    return f'<svg class="{css}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">{body}</svg>'


def _frame(
    lo: float, hi: float, w: int, h: int, left: int, right: int, font: int, avoid: tuple = ()
) -> str:
    top, bottom = 12, 24
    out = ""
    for k in range(4):
        v = lo + (hi - lo) * k / 3
        y = top + (h - top - bottom) * (1 - (v - lo) / (hi - lo))
        out += (
            f'<line x1="{left}" x2="{w - right}" y1="{y:.1f}" y2="{y:.1f}" '
            'style="stroke:var(--line)"/>'
        )
        if all(abs(y - other) > font + 9 for other in avoid):
            out += (
                f'<text x="{w - right + 6}" y="{y + 4:.1f}" style="fill:var(--muted)" '
                f'font-size="{font}">{v:,.2f}</text>'
            )
    return out


def _xy(n: int, lo: float, hi: float, w: int, h: int, left: int, right: int):
    top, bottom = 12, 24

    def x(i: float) -> float:
        return left + (w - left - right) * i / max(n - 1, 1)

    def y(v: float) -> float:
        return top + (h - top - bottom) * (1 - (v - lo) / (hi - lo))

    return x, y


def _poly(points: list[tuple[float, float]], style: str, width: float, extra: str = "") -> str:
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return (
        f'<polyline points="{pts}" fill="none" style="{style}" stroke-width="{width}" '
        f'stroke-linejoin="round" {extra}/>'
    )


def _dates(first: pd.Timestamp, last: pd.Timestamp, w: int, h: int, left: int, right: int, font):
    return (
        f'<text x="{left}" y="{h - 6}" style="fill:var(--muted)" font-size="{font}">'
        f"{first:%Y-%m-%d}</text>"
        f'<text x="{w - right}" y="{h - 6}" text-anchor="end" style="fill:var(--muted)" '
        f'font-size="{font}">{last:%Y-%m-%d}</text>'
    )


def _both(draw) -> str:
    wide, narrow = draw(820, 320, 12, 62, 11, "chart"), draw(400, 280, 8, 56, 11, "chart sm")
    return f'<div class="chartbox mv-chart">{wide}{narrow}</div>'


def trend_chart(rep: LabReport) -> str:
    d = rep.decomposition
    if d is None:
        return ""
    price = d.price.tail(SHOWN)
    trend = d.trend.reindex(price.index)
    both = pd.concat([price, trend.dropna()])
    lo, hi = float(both.min()), float(both.max())
    pad = ((hi - lo) or 1.0) * 0.05
    lo, hi = lo - pad, hi + pad
    label = f"{rep.symbol} closing prices with the slow trend, {price.index[0]:%Y-%m-%d} to {price.index[-1]:%Y-%m-%d}"

    def draw(w, h, left, right, font, css):
        x, y = _xy(len(price), lo, hi, w, h, left, right)
        line = _poly([(x(i), y(float(v))) for i, v in enumerate(price)], "stroke:var(--muted)", 1.4)
        pts = [(x(i), y(float(v))) for i, v in enumerate(trend) if pd.notna(v)]
        slow = _poly(pts, "stroke:var(--accent)", 2.4)
        body = _frame(lo, hi, w, h, left, right, font) + line + slow
        body += _dates(price.index[0], price.index[-1], w, h, left, right, font)
        return _chart(w, h, css, label, body)

    key = (
        '<p class="mv-key"><span><i style="background:var(--muted)"></i>closing price</span>'
        '<span><i style="background:var(--accent)"></i>slow trend (21-day centred average)'
        "</span></p>"
    )
    return (
        "<h2>Trend and the rest</h2>"
        '<p class="sub">The slow trend is the price smoothed over about a month, centred on each '
        "day, so the last ten days have none yet. What lies around the line is the rest.</p>"
        f"{_both(draw)}{key}"
    )


def shares_html(rep: LabReport) -> str:
    d = rep.decomposition
    if d is None or not d.shares:
        return ""
    parts = [
        ("Slow trend", d.shares["trend"], "mv-own"),
        ("Weekday pattern", d.shares["weekday"], "mv-mkt"),
        ("Noise", d.shares["noise"], "lab-noise"),
    ]
    cells = "".join(
        f'<div class="{css}" style="width:{v * 100:.1f}%" title="{esc(name)} {v * 100:.0f}%"></div>'
        for name, v, css in parts
    )
    legend = "".join(
        f'<span><i class="{css}"></i>{esc(name)} <b>{v * 100:.0f}%</b></span>'
        for name, v, css in parts
    )
    return (
        "<h2>What the daily movement is made of</h2>"
        '<p class="sub">How much of the day-to-day ups and downs each piece accounts for. A trend '
        f"share near {d.noise_trend_share * 100:.0f}% is what pure noise gives as well, so it "
        "would be no sign of a real trend.</p>"
        f'<div class="mv-split" role="img" aria-label="Shares of the daily movement">{cells}</div>'
        f'<p class="mv-key">{legend}</p>'
    )


def weekday_html(rep: LabReport) -> str:
    d = rep.decomposition
    if d is None or not d.weekday:
        return ""
    scale = max(abs(v) + d.weekday_ci[k] for k, v in d.weekday.items()) or 1.0
    rows = ""
    for k in sorted(d.weekday):
        v, ci = d.weekday[k], d.weekday_ci[k]
        width = abs(v) / scale * 50
        side = f"right:50%;width:{width:.1f}%" if v < 0 else f"left:50%;width:{width:.1f}%"
        strong = abs(v) > ci
        rows += (
            f'<li><span class="nm">{DAYS[k]}</span><span class="bar"><i class="'
            f'{"neg" if v < 0 else "pos"}{" big" if strong else ""}" style="{side}"></i></span>'
            f'<span class="val">{signed(v * 100, 2)}% <em>± {ci * 100:.2f}</em></span></li>'
        )
    verdict = (
        f"unlikely to be luck (p = {d.weekday_p:.3f})"
        if d.weekday_p < 0.05
        else f"not distinguishable from luck (p = {d.weekday_p:.2f})"
    )
    return (
        "<h2>Does the weekday matter?</h2>"
        f'<p class="sub">Average daily change by weekday against the overall day, with its 95% '
        f"range. As a whole the pattern is {verdict}. Strong bars lie beyond their own range; "
        "with seven bars, one of them doing so by luck is not unusual.</p>"
        f'<ul class="mv-movers">{rows}</ul>'
    )


def _model_rows(w: ts.WalkForward) -> str:
    out = ""
    plain = PLAIN if w.horizon == 1 else PLAIN_AHEAD
    for m in w.results:
        verdict = chip("beats it", "ok") if m.beats else chip("does not beat it")
        # a week's totals overlap from day to day, so a coin-toss p-value would be wrong there
        direction = chip(f"direction right {m.hit_rate * 100:.1f}%") if w.horizon == 1 else ""
        out += (
            f'<li class="hit"><div class="who"><b>{esc(m.name)}</b>'
            f'<span class="nm">{esc(plain[m.key])}</span>'
            f"{chip(f'better by {signed(m.skill * 100, 1)}%')}{direction}"
            f"{chip(f'shuffles as good {m.luck * 100:.1f}%')}</div>"
            f'<div class="acts">{verdict}</div></li>'
        )
    return out


def models_html(rep: LabReport) -> str:
    w = rep.walk
    if w is None:
        return ""
    week = rep.week
    tried = len(w.results) + (len(week.results) if week else 0)
    items = f'<ul class="hits">{_model_rows(w)}</ul>'
    if week:
        items = (
            f'<h3 class="mv-sub">Tomorrow</h3>{items}'
            f'<h3 class="mv-sub">The next {week.horizon} days together</h3>'
            f'<ul class="hits">{_model_rows(week)}</ul>'
        )
    ahead = f" and the sum of the next {week.horizon} days" if week else ""
    return (
        "<h2>Does any simple guess beat 'tomorrow is like today'?</h2>"
        f'<p class="sub">Each model guessed tomorrow{ahead} on every one of {w.days} days '
        f"({w.first:%Y-%m-%d} to {w.last:%Y-%m-%d}) from what came before only. It is scored "
        "against the baseline that nothing changes, and against the same test on "
        f"{w.shuffles} shuffled copies of this history, where nothing real is left to find.</p>"
        f"{items}"
        '<p class="meta">Better by: less squared error than the baseline, in per cent (negative: '
        "worse). Direction right: a coin gets 50%. Shuffles as good: how often luck alone "
        "reaches the score. A model beats the baseline only if that is under 5% after counting "
        f"all {tried} guesses tried, because the more you try, the more luck passes.</p>"
    )


def backtest_chart(rep, names: tuple[str, str] = ("a rule", "a rule that held up")) -> str:
    b = rep.backtest
    if b is None:
        return ""
    curves = [b.hold.equity] + [o.equity for o in b.rules]
    lo = min(float(c.min()) for c in curves)
    hi = max(float(c.max()) for c in curves)
    pad = ((hi - lo) or 1.0) * 0.05
    lo, hi = lo - pad, hi + pad
    label = (
        f"Growth of 100 for buying and holding and {len(b.rules)} rules, "
        f"{b.first:%Y-%m-%d} to {b.last:%Y-%m-%d}"
    )

    def draw(w, h, left, right, font, css):
        x, y = _xy(b.days, lo, hi, w, h, left, right)
        body = _frame(lo, hi, w, h, left, right, font)
        for o in b.rules:
            style = "stroke:var(--accent)" if o.holds else "stroke:var(--line)"
            pts = [(x(i), y(float(v))) for i, v in enumerate(o.equity)]
            body += _poly(pts, style, 2.2 if o.holds else 1.2)
        pts = [(x(i), y(float(v))) for i, v in enumerate(b.hold.equity)]
        body += _poly(pts, "stroke:var(--muted)", 2.2)
        body += _dates(b.first, b.last, w, h, left, right, font)
        return _chart(w, h, css, label, body)

    key = (
        '<p class="mv-key"><span><i style="background:var(--muted)"></i>buy and hold</span>'
        f'<span><i style="background:var(--line)"></i>{names[0]}</span>'
        f'<span><i style="background:var(--accent)"></i>{names[1]}</span></p>'
    )
    return _both(draw) + key


def backtest_html(rep: LabReport) -> str:
    b = rep.backtest
    if b is None:
        return ""
    h = b.hold
    items = (
        f'<li class="hit"><div class="who"><b>{esc(h.name)}</b>'
        f'<span class="nm">the baseline: {esc(h.plain)}</span>'
        f"{chip(f'total {signed(h.total * 100, 0)}%')}"
        f"{chip(f'worst fall {h.worst_fall * 100:.0f}%')}</div></li>"
    )
    for o in b.rules:
        verdict = chip("held up", "ok") if o.holds else chip("no edge shown")
        halves = "ahead in both halves" if all(o.halves) else "not ahead in both halves"
        items += (
            f'<li class="hit"><div class="who"><b>{esc(o.name)}</b>'
            f'<span class="nm">{esc(o.plain)}</span>'
            f"{chip(f'total {signed(o.total * 100, 0)}%')}"
            f"{chip(f'worst fall {o.worst_fall * 100:.0f}%')}"
            f"{chip(f'in the market {o.time_in * 100:.0f}% of days')}"
            f"{chip(f'{o.switches} switches')}"
            f"{chip(f'random timing as good {(o.luck or 1.0) * 100:.1f}%')}"
            f"{chip(halves)}</div>"
            f'<div class="acts">{verdict}</div></li>'
        )
    return (
        "<h2>Do simple rules beat buying and holding?</h2>"
        f'<p class="sub">{len(b.rules)} rules, fixed in advance and never tuned on this history, '
        f"each held or stayed out of {b.days} days ({b.first:%Y-%m-%d} to {b.last:%Y-%m-%d}). "
        "A position decided at one close earns the next day's change, and every switch costs "
        f"{b.cost * 100:.1f}%.</p>{backtest_chart(rep)}"
        f'<ul class="hits">{items}</ul>'
        '<p class="meta">Random timing as good: the share of 1,000 random placements of the same '
        "days in and out (same number of days held, same pattern of switches) that earned at "
        "least as much. A rule held up only if it earned more than buying and holding, was ahead "
        f"in both halves of the period, and that share is under 5% after counting all "
        f"{len(b.rules)} rules.</p>"
    )


def fan_html(rep: LabReport) -> str:
    fan = rep.fan
    if fan.empty:
        return ""
    recent = rep.close.tail(RECENT)
    n, steps = len(recent), len(fan)
    both = pd.concat([recent, fan["lo"], fan["hi"]])
    lo, hi = float(both.min()), float(both.max())
    pad = ((hi - lo) or 1.0) * 0.06
    lo, hi = lo - pad, hi + pad
    label = f"{rep.symbol}: last {n} days and the range of its own past changes for {steps} days"

    def draw(w, h, left, right, font, css):
        x, y = _xy(n + steps, lo, hi, w, h, left, right)
        line = _poly([(x(i), y(float(v))) for i, v in enumerate(recent)], "stroke:var(--text)", 2)
        up = [(x(n - 1 + k), y(float(r["hi"]))) for k, (_, r) in enumerate(fan.iterrows(), 1)]
        down = [(x(n - 1 + k), y(float(r["lo"]))) for k, (_, r) in enumerate(fan.iterrows(), 1)]
        start = (x(n - 1), y(float(recent.iloc[-1])))
        area = " ".join(f"{px:.1f},{py:.1f}" for px, py in [start, *up, *reversed(down)])
        centre = _poly(
            [start, (x(n - 1 + steps), start[1])],
            "stroke:var(--muted)",
            1.2,
            'stroke-dasharray="4 3"',
        )
        band = f'<polygon points="{area}" style="fill:var(--accent)" fill-opacity=".18"/>'
        ends = (
            f'<text x="{w - right + 6}" y="{up[-1][1] + 4:.1f}" font-size="{font}" '
            f'style="fill:var(--text)">{fan["hi"].iloc[-1]:,.2f}</text>'
            f'<text x="{w - right + 6}" y="{down[-1][1] + 4:.1f}" font-size="{font}" '
            f'style="fill:var(--text)">{fan["lo"].iloc[-1]:,.2f}</text>'
        )
        body = (
            _frame(lo, hi, w, h, left, right, font, (up[-1][1], down[-1][1]))
            + band
            + centre
            + line
            + ends
        )
        body += _dates(recent.index[0], recent.index[-1], w, h, left, right, font)
        return _chart(w, h, css, label, body)

    return (
        f"<h2>The spread of the next {steps} days, from its own past</h2>"
        '<p class="sub">The shaded range holds the middle 80% of how this stock actually changed '
        "over 1 to "
        f"{steps} days in its recent history, laid around today's price. It shows how far prices "
        "have wandered, not where this one will go: no model above beat the plain baseline "
        "unless the list above says so.</p>"
        f"{_both(draw)}"
    )


def short_html(rep: LabReport) -> str:
    items = "".join(f"<li>{esc(b)}</li>" for b in rep.bullets)
    return f'<div class="lead-card"><h2>In short</h2><ul class="mv-short">{items}</ul></div>'


def method_html(rep: LabReport, looks: int) -> str:
    w = rep.walk
    if w is None:
        return ""
    return (
        '<details class="src"><summary><b>How this was tested</b></summary><ul class="list">'
        "<li>Walk-forward: on each of the scored days a model sees only the days before it and "
        "guesses that day's change; nothing it has not yet seen leaks in.</li>"
        f"<li>Baseline: a change of zero (tomorrow's price is today's). Models are scored by "
        "squared error against it.</li>"
        f"<li>Luck: the same test on {w.shuffles} copies of this history with its daily changes "
        "put in random order. The share of copies that score as well is the luck figure. The "
        "shuffles use a fixed seed, so the same history always gives the same answer.</li>"
        f"{_tries_method(rep)}"
        f"<li>Models start after {ts.DRIFT_DAYS} days (the weekday habit after "
        f"{ts.HABIT_MIN} of the same weekday) and are scored on at most the last "
        f"{ts.MAX_TEST} days.</li>"
        f"{_rules_method(rep)}"
        f"<li>{looks} new look{'' if looks == 1 else 's'} went into your ledger of looks; "
        "asking again with the same data counts once.</li></ul></details>"
    )


def _tries_method(rep: LabReport) -> str:
    w = rep.walk
    if w is None:
        return ""
    week = rep.week
    guesses = len(w.results) + (len(week.results) if week else 0)
    out = (
        f"<li>Counting the tries: with {guesses} guesses ({len(w.results)} models for tomorrow"
        f"{', two of them again over the next days' if week else ''}), one of them passing at 5% by luck alone is "
        "likely, so the luck figure is multiplied by the number of guesses.</li>"
    )
    if week:
        out += (
            f"<li>The longer test guesses the sum of the next {week.horizon} daily changes. "
            "Those sums overlap from day to day, so the shuffles are the only luck measure there "
            "(no coin-toss figure). The weekday habit is left out there: any five days in a row hold "
            "each weekday once.</li>"
        )
    return out


def _rules_method(rep: LabReport) -> str:
    b = rep.backtest
    if b is None:
        return ""
    return (
        f"<li>Backtest: the rules use only closes up to each day, are fixed in advance, and are "
        f"scored after {b.cost * 100:.1f}% per switch, starting after {bt.WARMUP} days of "
        "start-up history. Luck uses circular shifts of the in/out pattern with a fixed seed. "
        "All of it is one history, once: a rule that held up here is a fact about the past.</li>"
    )


def gaps_html(rep: LabReport) -> str:
    if not rep.gaps:
        return ""
    items = "".join(f"<li>{esc(g)}</li>" for g in rep.gaps)
    return f'<div class="note"><b>What is missing</b><ul class="mv-gaps">{items}</ul></div>'


def lab_html(rep: LabReport, looks: int = 0) -> str:
    return (
        f"{short_html(rep)}{models_html(rep)}{backtest_html(rep)}{trend_chart(rep)}{shares_html(rep)}"
        f"{weekday_html(rep)}{fan_html(rep)}{method_html(rep, looks)}{gaps_html(rep)}"
    )
