"""The first thing on a page about your money: where you stand, as one number and one line.

Every page that shows the portfolio starts here, then gets finer (what needs a look, the
positions, the detail). The line is your *current* holdings priced with the stored history (cash
is not in it), which the note under it says.
"""

from __future__ import annotations

from ..readable import signed
from .widgets import esc, price_chart

RANGES = (("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 250), ("All", 100000))
DEFAULT_RANGE = "1Y"


def tone(value: float, digits: int = 1) -> str:
    """ "ok", "bad" or "" for a figure in percent: none when it rounds to zero (no direction)."""
    rounded = round(value, digits)
    return "ok" if rounded > 0 else "bad" if rounded < 0 else ""


def range_days(name: str) -> int:
    return dict(RANGES).get(name, dict(RANGES)[DEFAULT_RANGE])


def ranges_html(base: str, active: str, keep: str = "") -> str:
    """Links that change how far back a line goes; `keep` is more of the address to carry along
    (already encoded, starting with "&")."""
    links = "".join(
        f'<a href="{esc(base)}?range={name}{esc(keep)}"'
        f"{' aria-current=true class=on' if name == active else ''}>{name}</a>"
        for name, _ in RANGES
    )
    return f'<nav class="ranges" aria-label="How far back">{links}</nav>'


def hero_html(
    view,
    cur: str,
    active: str = DEFAULT_RANGE,
    ranges_base: str = "",
    height: int = 320,
    link: str = "",
) -> str:
    """The value, today's move and the value line. `ranges_base` (a path such as `/portfolio`)
    adds links to change how far back the line goes; empty leaves them out."""
    if view is None or not view.holdings:
        return ""
    kind = "pos" if view.day_ret > 0 else "neg" if view.day_ret < 0 else ""
    arrow = "▲" if view.day_ret > 0 else "▼" if view.day_ret < 0 else "•"
    move = (
        f'<span class="delta {kind}"><i>{arrow}</i> {signed(view.day_ret * 100, 1)}% '
        f"<small>({view.day_pnl:+,.0f} {esc(cur)} on {esc(view.day)})</small></span>"
    )
    chart = ""
    if view.history is not None and len(view.history) >= 2:
        picker = ranges_html(ranges_base, active) if ranges_base else ""
        chart = (
            f'{picker}<div class="chartbox herochart">'
            f"{price_chart(view.history, None, '', (), range_days(active), 'value of your holdings', height)}"
            "</div>"
            '<p class="meta">The line is your <b>current</b> holdings priced with the stored '
            "history (cash not included), not what your account held on those days.</p>"
        )
    more = (
        f'<p class="herolink"><a href="{esc(link)}">Portfolio in detail →</a></p>' if link else ""
    )
    return (
        '<div class="hero"><div class="herotop"><div>'
        '<span class="herolabel">Portfolio value</span>'
        f'<span class="heronum">{view.total:,.0f} <small>{esc(cur)}</small></span>'
        f'<span class="herosub">{view.invested:,.0f} invested + {view.cash:,.0f} cash</span></div>'
        f"{move}</div>{chart}{more}</div>"
    )
