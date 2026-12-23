"""Invented voices for the demo desk: people, quotes and trades are all made up."""

from __future__ import annotations

from datetime import datetime, timedelta

from .connectors.voices import Voice
from .store import Store

TRADED = (  # (days ago disclosed, days before that traded, member, seat, symbol, side, amount)
    (5, 31, "Pat Placeholder", "House, XX", "ACMEX", "down", "$15K–$50K"),
    (20, 28, "Robin Fictional", "Senate, YY", "HOOLI", "up", "$1K–$15K"),
    (20, 26, "Pat Placeholder", "House, XX", "BAGHX", "down", "$1K–$15K"),
    (24, 40, "Robin Fictional", "Senate, YY", "BAGHX", "down", "$1K–$15K"),
)


def fill(store: Store, now: datetime, stamp: str) -> None:
    def day(ago: int) -> str:
        return f"{now - timedelta(days=ago):%Y-%m-%d}"

    def trade(key: str, ago: int, before: int, who: str, seat: str, sym: str, lean: str,
              amount: str) -> Voice:  # fmt: skip
        return Voice("capitol-street-bets", key, sym, who, seat, lean, day(ago), day(ago + before),
                     amount)  # fmt: skip

    found = [trade(f"demo-{n}", *row) for n, row in enumerate(TRADED)]
    for n in range(20):  # older trades, so that the record has something to count
        sym, lean = ("ACMEX", "PIEDP", "HOOLI")[n % 3], "up" if n % 2 else "down"
        found.append(
            trade(
                f"old-{n}", 45 + n * 14, 30, "Robin Fictional", "Senate, YY", sym, lean, "$1K–$15K"
            )
        )
    store.save_voices(found, stamp)
