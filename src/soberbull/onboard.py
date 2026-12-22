"""Adding a ticker, end to end.

Until now a new symbol meant three separate chores in three places: a `[symbols.X]` block on
the Profile page, a watchlist entry in the file, a position on the Portfolio page — and then
nothing happened until the next scheduled collection, so the new ticker showed up nowhere.
`ensure_ticker` does the paperwork in one go (sensible per-symbol settings, a watchlist for
structure, the position when shares are given) and `collect_ticker` then fetches everything
the collector would ever fetch for that one symbol — its prices, its benchmark's prices, its
news, its filings and its insider trades — so it appears on the overview, in the brief, on its
symbol page and in the portfolio at once. Targets whose source still needs a key are reported
as skipped with the setting named, never silently dropped and never attempted.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import collector, fx, registry
from . import profile as profile_mod
from .profile import ProfileError, Resolved, Settings
from .providers import Providers
from .store import Store

FETCH_KINDS = ("prices", "news", "filings", "insiders")
MAX_TICKERS_AT_ONCE = 20


@dataclass(frozen=True)
class TickerSetup:
    """What adding one ticker changed, and the settings it now runs with."""

    symbol: str
    created_block: bool
    watchlist: str
    watchlist_added: bool
    position_added: bool
    resolved: Resolved

    def describe(self) -> str:
        r = self.resolved
        parts = [
            f"prices {r.provider}",
            f"benchmark {r.benchmark}" if r.benchmark else "no benchmark",
            f"news {r.news}",
            "SEC filings + insiders" if r.filings else "no filings",
        ]
        written = "profile block written" if self.created_block else "profile block kept"
        return (
            f"{self.symbol}: {written}"
            f" ({', '.join(parts)}); "
            f"{'added to' if self.watchlist_added else 'already on'} watchlist {self.watchlist}"
            + ("; position added" if self.position_added else "")
        )


@dataclass
class FetchOutcome:
    """One thing that was (or was not) fetched for a new ticker."""

    label: str
    status: str  # ok, failed, skipped
    detail: str = ""
    missing: tuple[str, ...] = ()


@dataclass
class FetchReport:
    symbol: str
    outcomes: list[FetchOutcome] = field(default_factory=list)
    expected: int = 0  # how many things are to be fetched for it in all

    @property
    def status(self) -> str:
        """done (everything fetched), partly (some of it), failed (none of it)."""
        ok = sum(o.status == "ok" for o in self.outcomes)
        if ok and ok == len(self.outcomes):
            return "done"
        return "partly" if ok else "failed"

    @property
    def missing_settings(self) -> list[str]:
        return sorted({m for o in self.outcomes for m in o.missing})

    def describe(self) -> str:
        lines = [f"Fetching everything for {self.symbol}:"]
        lines += [f"  {o.status:<8} {o.label} {o.detail}".rstrip() for o in self.outcomes]
        if self.missing_settings:
            lines.append(
                f"  Set {', '.join(self.missing_settings)} under Setup, then collect again."
            )
        return "\n".join(lines)


def split_symbols(text: str) -> list[str]:
    """`MU, NVDA  BTCUSDT;solusdt` -> the symbols, upper case, no repeats, order kept."""
    out = list(dict.fromkeys(s.upper() for s in re.split(r"[\s,;]+", text or "") if s))
    if not out:
        raise ProfileError("no symbol given")
    if len(out) > MAX_TICKERS_AT_ONCE:
        raise ProfileError(f"at most {MAX_TICKERS_AT_ONCE} tickers at once")
    for sym in out:
        if not profile_mod.SYMBOL.match(sym):
            raise ProfileError(f"not a ticker symbol: {sym!r}")
    return out


def is_crypto(symbol: str) -> bool:
    return symbol.upper().endswith(profile_mod.CRYPTO_SUFFIXES)


def suggest(symbol: str, prof: profile_mod.Profile) -> Settings:
    """The per-symbol settings a new ticker starts with, before the user ever edits anything.

    Crypto pairs trade on Binance against each other and have no SEC filings or ticker news;
    a US-style equity gets the profile's (or the built-in) price and news sources, a broad
    benchmark so the checks have something to compare against, and SEC filings, which also
    switches on the insider trades parsed from Form 4."""
    sym = symbol.upper()
    if is_crypto(sym):
        return Settings(
            provider="binance",
            benchmark="ETHUSDT" if sym == "BTCUSDT" else "BTCUSDT",
            news="none",
            filings=False,
        )
    return Settings(
        provider=prof.defaults.provider or "alphavantage",
        benchmark=None if sym == "SPY" else "SPY",
        news=prof.defaults.news or "alphavantage",
        filings=True,
    )


def ensure_ticker(
    symbol: str,
    *,
    shares: float | None = None,
    cost: float | None = None,
    currency: str | None = None,
    watchlist: str = "portfolio",
    path: str | Path | None = None,
) -> TickerSetup:
    """Write everything a ticker needs into the profile: its own settings block (only when it
    has none yet — hand-tuned settings are never overwritten), a watchlist entry so several
    tickers keep a structure, and the position when shares are given."""
    p = Path(path) if path else profile_mod.default_path()
    sym = symbol.upper()
    if not profile_mod.SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    before = profile_mod.load(p)
    if shares is not None and sym in before.portfolio.positions:
        raise ProfileError(
            f"{sym} is already in [portfolio.positions] of {p}; edit that line to change it"
        )
    created = False
    if sym not in before.symbols:
        want = suggest(sym, before)
        profile_mod.add_symbol(
            sym,
            p,
            provider=want.provider,
            benchmark=want.benchmark,
            news=want.news,
            filings=want.filings,
        )
        created = True
    _, wl_added = profile_mod.add_to_watchlist(sym, watchlist, p)
    held = False
    if shares is not None:
        profile_mod.add_position(sym, shares, cost, p, currency)
        held = True
    return TickerSetup(
        symbol=sym,
        created_block=created,
        watchlist=watchlist,
        watchlist_added=wl_added,
        position_added=held,
        resolved=profile_mod.resolve(profile_mod.load(p), sym),
    )


def targets_for(prof: profile_mod.Profile, symbol: str) -> list[collector.Target]:
    """Everything the collector fetches for one symbol (never the world events or macro
    series that belong to the whole profile)."""
    return collector.plan(prof, symbols=[symbol.upper()], what=FETCH_KINDS)


def missing_for(target: collector.Target) -> list[str]:
    try:
        return registry.missing_settings(registry.get(target.kind, target.source))
    except Exception:  # an unknown source is the collector's error to report, not a missing key
        return []


def collect_tickers(
    providers: Providers,
    symbols: list[str],
    store_path: Path | None = None,
    on_progress: Callable[[str, FetchReport], None] | None = None,
) -> dict[str, FetchReport]:
    """Fetch what the collector fetches for each of the symbols (their own prices, their
    benchmark's and peers' prices, news, filings, insider trades) in one run under the usual
    collection lock and daily budgets. A benchmark several symbols share is fetched once, and
    every symbol's prices come before anything else, so when a free key's budget runs out each
    symbol still has its prices.

    Targets whose source needs a setting that is not there yet are skipped up front with the
    setting named: adding an equity ticker before the price key exists still sets everything
    up, and the answer says exactly what is missing instead of failing four requests.
    `on_progress(symbol, report)` is called after every target that concerns a symbol."""
    prof = providers.profile()
    reports = {s.upper(): FetchReport(s.upper()) for s in symbols}
    owners: dict[collector.Target, list[str]] = {}
    order: dict[str, dict[str, int]] = {}
    for sym, report in reports.items():
        targets = targets_for(prof, sym)
        order[sym] = {t.label: i for i, t in enumerate(targets)}
        report.expected = len(targets)
        for t in targets:
            missing = missing_for(t)
            if missing:
                detail = f"needs {', '.join(missing)} (Setup)"
                report.outcomes.append(FetchOutcome(t.label, "skipped", detail, tuple(missing)))
            else:
                owners.setdefault(t, []).append(sym)
    for cur in fx.needed(prof):  # the ECB's rates for what is held in another currency
        owners.setdefault(collector.Target("macro", fx.PROVIDER, fx.series_id(cur)), [])
    runnable = sorted(owners, key=lambda t: t.kind != "prices")  # stable: prices first

    def told(outcome: collector.Outcome) -> None:
        for sym in owners[outcome.target]:
            done = FetchOutcome(outcome.target.label, outcome.status, outcome.detail)
            reports[sym].outcomes.append(done)
            if on_progress:
                on_progress(sym, reports[sym])

    if runnable:
        with collector.collect_lock(store_path.with_name("collect.lock") if store_path else None):
            store = Store(store_path)
            try:
                collector.run(providers, prof, runnable, store, on_outcome=told)
            finally:
                store.close()
    for sym, report in reports.items():
        rank = order[sym]
        report.outcomes.sort(key=lambda o: rank.get(o.label, 99))
    return reports


def collect_ticker(
    providers: Providers,
    symbol: str,
    store_path: Path | None = None,
) -> FetchReport:
    """`collect_tickers` for one symbol."""
    return collect_tickers(providers, [symbol], store_path)[symbol.upper()]


__all__ = [
    "FETCH_KINDS",
    "FetchOutcome",
    "FetchReport",
    "TickerSetup",
    "collect_ticker",
    "collect_tickers",
    "ensure_ticker",
    "is_crypto",
    "missing_for",
    "split_symbols",
    "suggest",
    "targets_for",
]
