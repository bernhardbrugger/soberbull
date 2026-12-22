"""Invented AI readings for the demo desk: no model was asked, the texts are written by hand and
each says so by its author. The prices they are scored against are invented too."""

from __future__ import annotations

from datetime import datetime, timedelta

from . import hypotheses, outlook
from . import profile as profile_mod
from .store import Store

BY = ("Demo", "no real AI, invented answer")
READINGS = (  # (days ago, symbol, lean, horizon, confidence, why, priced, against, watch)
    (0, "ACMEX", "down", 5, "low",
     "The guidance cut and the delayed warehouse project point the same way, and the quarterly "
     "report came out after that close.",
     "Partly: the fall came with the first headline, but the report itself was not out yet.",
     "Earlier falls like this gave no clear direction, and a director bought shares days before.",
     "Whether the report names a new date for the delayed project."),
    (13, "HOOLI", "up", 5, "low",
     "A large public contract was reported, and its peers rose along with it.",
     "Mostly: the contract was announced before the close.",
     "One contract is small next to the whole company.",
     "A second contract, or the size of this one in the next report."),
    (24, "PIEDP", "unclear", 5, "low",
     "Nothing about the company was published; the move fits the market.",
     "There is no news that could still have to be priced.",
     "A quiet day can hide news that is not stored here.",
     "Any filing in the next days."),
    (41, "ACMEX", "down", 20, "medium",
     "Two customers postponed orders within a week, which rarely ends with one headline.",
     "Partly: the first delay was known, the second one was new.",
     "The fall before it may have gone too far already.",
     "The order book in the next quarterly report."),
    (62, "HOOLI", "down", 5, "low",
     "New rules for cloud providers were proposed and concern its largest customers.",
     "Unclear: the proposal came out during the trading day.",
     "Proposals often change before they become rules.",
     "The reaction of its peers on the next day."),
    (90, "ACMEX", "up", 1, "low",
     "The fall had no news behind it, and the whole group went down with it.",
     "There was nothing to price.",
     "A fall without news can be the first sign of it.",
     "Whether the group recovers first."),
)  # fmt: skip


def fill(store: Store, prof: profile_mod.Profile, now: datetime) -> None:
    for ago, sym, lean, horizon, confidence, why, priced, against, watch in READINGS:
        at = now - timedelta(days=ago)
        p = hypotheses.prices(store, prof, sym, at)
        if p is None:
            continue
        day = f"{p.close.index[-1]:%Y-%m-%d}"
        start = outlook.count_from(profile_mod.resolve(prof, sym), day, at)
        store.outlook_add(
            {
                "symbol": sym, "provider": BY[0], "model": BY[1], "day": day, "start": start,
                "horizon": horizon, "lean": lean, "confidence": confidence, "why": why,
                "priced": priced, "against": against, "watch": watch, "market": p.market_name,
            },
            at.isoformat(timespec="seconds"),
        )  # fmt: skip
