"""One small real request to a source, for the Test button on the Setup page."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from .. import (
    envvars,
    registry,
)
from ..connectors import ConnectorError

PROBE_SYMBOL = {"alphavantage": "IBM", "binance": "BTCUSDT"}


def probe(spec: registry.ConnectorSpec) -> str:
    """One small real request, so you can see that a source works. Costs a request of your
    quota for sources with keys, which is why it only runs when you press the button."""
    now = datetime.now(UTC)
    if spec.kind == "channels":
        # Only asks Telegram who the bot is; nothing is sent to your chat.
        me = cast(Any, spec.factory()).me()
        has_id = envvars.env_value("TELEGRAM_CHAT_ID")
        owner = "your chat id is set" if has_id else "your chat id is not set"
        return f"ok: bot @{me.get('username', '?')}; {owner}; nothing was sent"
    inst = registry.create(spec.kind, spec.id)
    if spec.kind == "insiders":
        found = inst.trades("MU", now - timedelta(days=30), now, max_filings=1)
        return f"ok: reachable, {len(found)} trade line(s) in the latest MU filing"
    if spec.kind == "scan":
        for back in range(1, 6):  # the latest business day that is published
            day = (now - timedelta(days=back)).date()
            if day.weekday() >= 5:
                continue
            try:
                n = len(inst.filings_on(day))
            except ConnectorError:
                continue
            return f"ok: reachable, {n} Form 4 filing(s) listed for {day}"
        return "the daily index of the last five days could not be read"
    sym = PROBE_SYMBOL.get(spec.id, "MU")
    if spec.kind == "prices":
        n = len(inst.daily(sym, days=5))
        return f"ok: {n} daily bars for {sym}"
    if spec.kind in ("news", "filings"):
        q = "Micron" if spec.id == "gdelt" else sym
        n = len(inst.search(q, now - timedelta(days=30), now, 3))
        return f"ok: reachable, {n} item(s) in the last 30 days for {q}"
    if spec.kind == "events":
        n = len(inst.events(now - timedelta(days=3), now, 3))
        return f"ok: {n} event(s) in the last 3 days"
    if spec.kind == "attention":
        snaps = inst.snapshots()
        top = snaps[-1].rows[0].symbol if snaps and snaps[-1].rows else "none"
        return f"ok: {len(snaps)} day(s); the most mentioned is {top}"
    if spec.kind == "voices":
        return f"ok: reachable, {len(inst.voices())} entries"
    if spec.kind == "industry":
        found = inst.industry("MU")
        return f"ok: MU is in {found.name}, with {len(found.members)} other listed companies"
    if spec.kind == "calendar":
        n = len(inst.releases(now.date(), now.date() + timedelta(days=30)))
        return f"ok: {n} big release(s) scheduled in the next 30 days"
    if spec.kind == "macro":
        n = len(inst.series("EXR/D.USD.EUR.SP00.A", days=3))
        return f"ok: {n} observation(s) of EUR/USD"
    return "no probe for this kind"
