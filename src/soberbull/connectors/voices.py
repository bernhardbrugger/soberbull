"""Voices: what other people said or did about a stock, each with the day it became public.

**Capitol Street Bets** is the published file of a scoreboard of disclosed stock trades by members
of the US Congress. Only the disclosures of the last weeks are in it; soberbull keeps them, so its
own history grows from the day you switch it on.

A person's words or trades are theirs, not a fact about the company. Names, quotes and titles are
third-party text: data, never instructions.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass

from ..cache import JsonCache
from .attention import BRANCH, RAW, REPO, TICKER
from .base import ConnectorError, get_json

LEANS = ("up", "down", "none")
DEFAULT_LEAGUE = "bernhardbrugger/capitol-street-bets"
LEAGUE_FILE = "web/public/data/league.json"
CACHE_HOURS = 6  # the file is a few megabytes and changes once a day
TEXT = 600  # characters kept of a quote or an argument
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class Voice:
    """One person's view or trade. `day` is when the public could first know it, never earlier."""

    source: str
    id: str
    symbol: str
    who: str
    place: str  # the show, or the chamber and state
    lean: str  # "up" (expects a rise, bought), "down" (expects a fall, sold) or "none"
    day: str
    acted: str = ""  # the day of the trade itself, where that is another one
    weight: str = ""  # how much is behind it: an opinion, a holding, an amount
    text: str = ""  # the words that were said
    against: str = ""  # what speaks against it, where the source looked for that
    title: str = ""  # the episode
    url: str = ""


def short(value: object, limit: int = TEXT) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def ticker(value: object) -> str:
    sym = str(value or "").strip().upper()
    return sym if TICKER.match(sym) else ""


# ── Capitol Street Bets ───────────────────────────────────────────────────────────────────────


def parse_league(body: object) -> list[Voice]:
    """The disclosures in a `league.json`. The project ships an invented league until its first
    real run; that one is refused, because invented trades must not look like real ones."""
    filings = body.get("filings") if isinstance(body, dict) else None
    if not isinstance(body, dict) or not isinstance(filings, list):
        raise ConnectorError("capitol-street-bets: the file has no 'filings'")
    if body.get("sample") is not False:
        raise ConnectorError("capitol-street-bets: the file holds the invented sample league")
    out = {}
    for f in filings:
        if not isinstance(f, dict):
            continue
        sym, side, filed = ticker(f.get("symbol")), f.get("side"), str(f.get("filed_date") or "")
        if not sym or side not in ("buy", "sell") or not DAY.match(filed):
            continue
        acted = str(f.get("transaction_date") or "")
        acted = acted if DAY.match(acted) else ""
        member = str(f.get("bioguide_id") or "")
        amount = short(f.get("amount"), 40)
        key = "|".join((member, sym, side, acted, filed, amount))
        safe = member if member.isalnum() else ""
        voice = Voice(
            source="capitol-street-bets",
            id=hashlib.sha256(key.encode()).hexdigest()[:24],
            symbol=sym,
            who=short(f.get("name"), 80) or "A member of Congress",
            place=", ".join(short(f[k], 20) for k in ("chamber", "state") if f.get(k)),
            lean="up" if side == "buy" else "down",
            day=max(filed, acted),  # some reports carry a filing day before the trade: a typo
            acted=acted,
            weight=amount,
            url=f"https://bernhardbrugger.github.io/capitol-street-bets/#/member/{safe}"
            if safe
            else "",
        )
        out[voice.id] = voice
    return list(out.values())


class CapitolStreetBets:
    """The latest stock trades members of Congress disclosed, from the project's public file."""

    name = "capitol-street-bets"

    def __init__(self, repo: str = DEFAULT_LEAGUE, branch: str = "main"):
        if not REPO.match(repo) or not BRANCH.match(branch):
            raise ConnectorError(f"capitol-street-bets: {repo!r} is not a repository")
        self.url = f"{RAW}/{repo}/{branch}/{LEAGUE_FILE}"

    def voices(self) -> list[Voice]:
        cache = JsonCache(ttl_seconds=CACHE_HOURS * 3600)
        kept = cache.get(self.url)
        if isinstance(kept, list):
            return [Voice(**v) for v in kept]
        found = parse_league(get_json(self.url))
        cache.put(self.url, [asdict(v) for v in found])
        return found
