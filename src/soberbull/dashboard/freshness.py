"""The line at the top of every page: how old the data are, and one button to refresh them.

It answers the first question of a session ("is this today's data?") and gives the answer to
a stale one on the spot. The time is the start of the latest collection, in this machine's local
clock; the button starts a collection and brings you back to the page you were on. While a
collection runs the line says so (`live.js` keeps it current without reloading the page).
"""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit

from .. import readable
from .widgets import chip, esc

OLD_HOURS = 12  # from here on the age of the data is shown as a warning chip
_QUIET = ("live", "msg", "name")  # parts of an address that are not the page itself


def when_text(started: str) -> str:
    """`2026-12-03T13:32:00+00:00` -> `Thu 03 Dec, 14:32` on this machine's clock."""
    when = datetime.fromisoformat(started)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return f"{when.astimezone():%a %d %b, %H:%M}"


def hours_since(started: str, now: datetime) -> float:
    when = datetime.fromisoformat(started)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return (now - when).total_seconds() / 3600


def local_target(raw: str, fallback: str) -> str:
    """An address on this server (a path with an optional query), else `fallback`. A page the
    button returns to is never an outside address: no scheme, no host, no `//`."""
    ok = (
        raw.startswith("/")
        and not raw.startswith("//")
        and "\\" not in raw
        and len(raw) <= 300
        and raw.isprintable()
        and not urlsplit(raw).netloc
    )
    return raw if ok else fallback


def with_message(target: str, code: str) -> str:
    """`/s/MU?range=1y` + `started` -> `/s/MU?range=1y&msg=started` (an old msg is replaced)."""
    parts = urlsplit(target)
    keep = [(k, v) for k, v in parse_qsl(parts.query) if k != "msg"]
    return f"{parts.path}?{urlencode([*keep, ('msg', code)])}"


def back_target(current: tuple | None, active: str) -> str:
    """Where the button sends you back to: this page with its own query (not the live or flash
    parts). A page that is the answer to a form has no address to return to: its tab."""
    if not current or current[0] != "GET":
        return active
    keep = [(k, v) for k, v in current[2] if k not in _QUIET]
    return f"{current[1]}?{urlencode(keep)}" if keep else str(current[1])


def strip(
    csrf: str,
    back: str,
    started: str | None,
    working: bool,
    demo: bool,
    now: datetime,
    msg: str = "",
) -> str:
    """The freshness line. `started` is the start of the latest collection (ISO) or None."""
    if working:
        state = (
            '<span class="when"><b>Updating…</b> <progress aria-label="Collection running">'
            "</progress></span>"
        )
    elif started:
        old = hours_since(started, now) >= OLD_HOURS
        state = (
            f'<span class="when">Data from <b>{esc(when_text(started))}</b> '
            f'<span class="ago">({esc(readable.ago(started, now))})</span></span>'
            + (chip("old", "bad") if old else "")
        )
    else:
        state = '<span class="when"><b>No data yet</b></span>'
    label = "Refresh data" if started else "Fetch data"
    off = ""
    if demo:
        off = ' disabled title="Demo: live collection is switched off"'
        state += '<span class="ago">(demo: invented data)</span>'
    elif working:
        off = ' disabled title="A collection is already running"'
    hint = (
        '<span class="ago">Nothing to fetch yet: add symbols or watchlists on '
        '<a href="/profile">Profile</a>.</span>'
        if msg == "empty"
        else ""
    )
    return (
        '<div class="fresh" data-live="fresh" role="status">'
        f"{state}"
        f'<form method="post" action="/runs/start" class="inline">{csrf}'
        f'<input type="hidden" name="next" value="{esc(back)}">'
        f'<button class="ghost"{off}>{label}</button></form>{hint}</div>'
    )
