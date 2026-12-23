"""The first row of the Overview and of Today: what matters now, and the scale of usual days.

The scale is the one picture that compares unlike things: a calm utility and a wild coin each sit
at their own move divided by their own usual day, so "who left the ordinary?" is read by position.
Plain HTML and CSS; positions are numbers worked out here."""

from __future__ import annotations

from ..pulse import Fact, Pulse, Swing
from ..readable import signed
from .widgets import avatar, esc

EDGE = 4.0  # usual days at either end of the scale; anything larger sits on the edge
GAP = 15.0  # percent of the width two labels need to stand side by side


def _tone(ret: float | None) -> str:
    rounded = round((ret or 0) * 100, 1)
    return "pos" if rounded > 0 else "neg" if rounded < 0 else ""


def _pct(ret: float) -> str:
    return f"{signed(ret * 100, 1)}%".replace("-", "−")


def fact_html(f: Fact) -> str:
    head = ""
    if f.symbol:
        move = f'<b class="{_tone(f.ret)}">{_pct(f.ret)}</b>' if f.ret is not None else ""
        head = (
            f'<p class="pfhead"><a class="tdmsym" href="/s/{esc(f.symbol)}">{avatar(f.symbol)}'
            f"<b>{esc(f.symbol)}</b></a>{move}</p>"
        )
    detail = f'<p class="pfdetail">{esc(f.detail)}</p>' if f.detail else ""
    link = f'<a class="pfgo" href="{esc(f.link)}">{esc(f.action)}</a>' if f.link else ""
    return (
        f'<li class="pf{" hot" if f.urgent else ""}">{head}<p class="pftitle">{esc(f.title)}</p>'
        f"{detail}{link}</li>"
    )


def _place(times: float) -> float:
    return 50 + max(-EDGE, min(EDGE, times)) / EDGE * 44


def _lanes(swings: list[Swing]) -> list[int]:
    """The row of each dot: the first one whose last label is far enough to the left."""
    ends: list[float] = []
    out = []
    for s in swings:
        x = _place(s.times)
        for i, end in enumerate(ends):
            if x - end >= GAP:
                ends[i] = x
                out.append(i)
                break
        else:
            ends.append(x)
            out.append(len(ends) - 1)
    return out


def swing_html(
    swings: list[Swing], label: str = "The last day in usual days", names: bool = True
) -> str:
    """Dots on a scale from an unusual fall to an unusual rise; the middle is an ordinary day."""
    if not swings:
        return ""
    lanes = _lanes(swings)
    dots = ""
    for s, lane in zip(swings, lanes, strict=True):
        kind = _tone(s.ret) if abs(s.times) >= 2 else "calm"
        dots += (
            f'<a class="sw {kind}" href="/s/{esc(s.symbol)}" title="{esc(s.words)}" '
            f'aria-label="{esc(s.words)}" style="left:{_place(s.times):.1f}%;--lane:{lane}">'
            f"<i></i>{f'<span>{esc(s.symbol)}</span>' if names else ''}</a>"
        )
    return (
        f'<div class="swing" role="group" aria-label="{esc(label)}" '
        f'style="--lanes:{max(lanes) + 1}"><div class="swfield">{dots}</div>'
        '<div class="swaxis" aria-hidden="true"><span>unusual fall</span>'
        "<span>ordinary day</span><span>unusual rise</span></div></div>"
    )


def pulse_html(p: Pulse) -> str:
    """The row, or nothing when nothing is stored yet."""
    if not p.followed:
        return ""
    if p.facts:
        more = f'<p class="meta">{p.more} more further down the page.</p>' if p.more > 0 else ""
        facts = f'<ul class="pfs">{"".join(fact_html(f) for f in p.facts)}</ul>{more}'
    else:
        n = p.followed
        facts = (
            f'<p class="pfquiet"><b>A quiet day.</b> Nothing about your {n} '
            f"stock{'' if n == 1 else 's'} needs a look, and no date is due this week.</p>"
        )
    scale = swing_html(p.swings)
    if scale:
        calmer = f" {p.calmer} calmer ones are left out." if p.calmer else ""
        scale = (
            '<div class="pscale"><h3>Who left the ordinary?</h3>'
            f"{scale}"
            '<p class="meta">Each stock\'s last day against its own usual day of the last 60. '
            f"The shaded middle is ordinary.{calmer} The past, not a signal.</p></div>"
        )
    return (
        '<section class="pulse" id="now" aria-labelledby="now-h"><div class="pnow">'
        f'<h2 id="now-h">What matters now</h2>{facts}</div>{scale}</section>'
    )
