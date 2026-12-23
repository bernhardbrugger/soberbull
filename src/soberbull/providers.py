from __future__ import annotations

import os

from . import profile as profile_mod
from . import registry
from .connectors import price_provider
from .store import Store


class Providers:
    """Where the interfaces get their data from. One place, so the MCP server and the dashboard
    behave the same, and tests can replace it with offline fixtures."""

    def __init__(self, config: str | None = None):
        self.config = config

    def prices(self, name: str):
        return price_provider(name)

    def news(self, name: str):
        return registry.create("news", name)

    def filings(self):
        return registry.create("filings", "sec")

    def markets(self, name: str):
        return registry.create("markets", name)

    def insiders(self):
        return registry.create("insiders", "sec")

    def scan(self):
        return registry.create("scan", "sec")

    def calendar(self, name: str = "fred-calendar"):
        return registry.create("calendar", name)

    def events(self, name: str):
        return registry.create("events", name)

    def macro(self, name: str):
        return registry.create("macro", name)

    def fundamentals(self, name: str = "alphavantage-overview"):
        return registry.create("fundamentals", name)

    def lookup(self, name: str = "alphavantage-search"):
        return registry.create("lookup", name)

    def industry(self):
        return registry.create("industry", "sec")

    def voices(self, name: str):
        return registry.create("voices", name)

    def social(self, name: str):
        return registry.create("social", name)

    def attention(self, name: str, arg: str = ""):
        """A source of chatter. `arg`: a filter name (apewisdom) or `owner/repo` (reddit-board)."""
        from .connectors.attention import (
            DEFAULT_BOARD,
            ApeWisdom,
            CoinGeckoTrending,
            RedditBoard,
        )

        if name == "apewisdom":
            return ApeWisdom(arg or "all-stocks")
        if name == "reddit-board":
            return RedditBoard(arg or DEFAULT_BOARD)
        if name == "coingecko":
            return CoinGeckoTrending()
        return registry.create("attention", name)

    def profile(self) -> profile_mod.Profile:
        return profile_mod.load(self.config)

    def store(self) -> Store | None:
        if os.environ.get("SOBERBULL_MCP_NO_STORE"):
            return None
        return Store()
