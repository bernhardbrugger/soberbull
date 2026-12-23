from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import cache, fx, registry
from . import profile as profile_mod
from .connectors import ConnectorError
from .connectors.gdelt import any_of, names_one
from .providers import Providers
from .store import Store, default_path

KINDS = (
    "prices", "news", "filings", "insiders", "events", "macro", "scan", "attention", "social",
    "calendar", "industries", "ideas", "voices",
)  # fmt: skip
INSIDER_WINDOW_DAYS = 120
CALENDAR_DAYS = 60  # how far ahead the release dates are asked for
CALENDAR_SOURCE = "fred-calendar"
INDUSTRY_DAYS = 7  # how far back an industry's news are asked for
IDEA_PRICES, IDEA_LIST = "prices", "list"  # the two steps of the ideas list
INDUSTRY_LIMIT = 250  # articles per question; those that only mention it are dropped
LOCK_STALE_SECONDS = 2 * 3600


class CollectorBusy(RuntimeError):
    """Another collection is running."""


@dataclass(frozen=True)
class Target:
    kind: str
    source: str
    key: str
    query: str = ""

    @property
    def label(self) -> str:
        return f"{self.kind}/{self.source}:{self.key}"


@dataclass
class Outcome:
    target: Target
    status: str
    detail: str = ""
    new_rows: int = 0


@dataclass
class Report:
    run_id: int | None = None
    outcomes: list[Outcome] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for o in self.outcomes if o.status == status)

    def render(self) -> str:
        lines = [
            f"Collected {len(self.outcomes)} target(s): {self.count('ok')} ok, "
            f"{self.count('failed')} failed, {self.count('skipped')} skipped"
        ]
        for o in self.outcomes:
            extra = f" ({o.detail})" if o.detail else ""
            rows = f" +{o.new_rows}" if o.status == "ok" else ""
            lines.append(f"  {o.status:<8} {o.target.label}{rows}{extra}")
        return "\n".join(lines)


def _symbols(prof: profile_mod.Profile, symbols: list[str] | None, lists: list[str] | None):
    if symbols:
        return [s.upper() for s in symbols]
    chosen = lists if lists is not None else list(prof.collect.lists)
    if chosen:
        out: list[str] = []
        for name in chosen:
            if name not in prof.watchlists:
                raise ValueError(f"no watchlist named {name!r} in your profile")
            out += list(prof.watchlists[name])
        return list(dict.fromkeys(out + list(prof.portfolio.positions)))
    everything = (
        [s for members in prof.watchlists.values() for s in members]
        + list(prof.symbols)
        + list(prof.portfolio.positions)  # what you hold is always collected
    )
    return list(dict.fromkeys(everything))


def watched(prof: profile_mod.Profile, symbols: list[str] | None = None) -> list[str]:
    """The symbols of the profile (every watchlist and symbol), or the ones given."""
    return _symbols(prof, symbols, None)


def plan(
    prof: profile_mod.Profile,
    symbols: list[str] | None = None,
    lists: list[str] | None = None,
    what: tuple[str, ...] = KINDS,
) -> list[Target]:
    """What a collection would fetch, in order, without fetching anything. Every symbol's prices
    come first (your own symbols, then their benchmarks, then their peers), then news, filings and
    insider trades: when a free key's daily budget runs out, each symbol still has its prices and
    only the extras wait for tomorrow."""
    unknown = [w for w in what if w not in KINDS]
    if unknown:
        raise ValueError(f"unknown kind(s) {unknown}; choose from {', '.join(KINDS)}")
    targets: list[Target] = []
    priced: list[Target] = []
    benchmarks: list[Target] = []
    peers: list[Target] = []
    for sym in _symbols(prof, symbols, lists):
        r = profile_mod.resolve(prof, sym)
        if "prices" in what:
            priced.append(Target("prices", r.provider, sym))
            if r.benchmark:
                benchmarks.append(Target("prices", r.provider, r.benchmark))
            peers += [Target("prices", r.provider, p) for p in r.peers]
        if "news" in what and r.news != "none":
            targets.append(Target("news", r.news, sym, r.query or sym))
        if "news" in what:
            # More sources ask with the search text; a bare short or crypto ticker says too little
            text = r.query or (
                sym if len(sym) >= 3 and not sym.endswith(profile_mod.CRYPTO_SUFFIXES) else ""
            )
            if text:
                for source in prof.collect.extra_news:
                    if source != r.news:
                        targets.append(Target("news", source, sym, text))
        if "filings" in what and r.filings:
            targets.append(Target("filings", "sec", sym))
        if "insiders" in what and r.filings:  # the same US-listed symbols the SEC covers
            targets.append(Target("insiders", "sec", sym))
    targets = priced + benchmarks + peers + targets
    if "scan" in what and prof.collect.scan:
        targets.append(Target("scan", "sec", "market"))
    if "events" in what:
        targets += [Target("events", src, "-") for src in prof.collect.events]
    if "macro" in what:
        for sid in prof.collect.macro:
            source, name = registry.split_series(sid)
            targets.append(Target("macro", source, name))
        # the ECB's rates for what you hold in another currency than the one you see it in
        targets += [Target("macro", fx.PROVIDER, fx.series_id(cur)) for cur in fx.needed(prof)]
    if "attention" in what:
        for entry in prof.collect.attention:
            source, _, arg = entry.partition(":")
            targets.append(Target("attention", source, arg or "-"))
    if "voices" in what:
        targets += [Target("voices", source, "-") for source in prof.collect.voices]
    if "social" in what:
        targets += [Target("social", "x", account) for account in prof.collect.x]
    if "calendar" in what and prof.collect.calendar is not False:
        # on its own whenever the FRED key is there; `calendar = true` asks for it (and for the
        # reason it failed when the key is missing), `calendar = false` leaves it out
        spec = registry.get("calendar", CALENDAR_SOURCE)
        if prof.collect.calendar or not registry.missing_settings(spec):
            targets.append(Target("calendar", CALENDAR_SOURCE, "releases"))
    if "industries" in what and symbols is None and prof.collect.industry_news != "none":
        targets += [
            Target("industries", prof.collect.industry_news, name, w.query)
            for name, w in prof.industries.items()
        ]
    if "ideas" in what and symbols is None and prof.collect.scan:
        targets.append(Target("ideas", "sec", IDEA_PRICES))  # `run` adds the prices it needs
    return list(dict.fromkeys(targets))


def _idea_prices(
    store: Store, prof: profile_mod.Profile, now: datetime, planned: list[Target]
) -> list[Target]:
    """The prices the ideas list needs, then the step that notes the list. They come last and use
    at most half of a source's daily budget, so a later run still has requests for your stocks."""
    from . import ideas

    out: list[Target] = []
    left: dict[str, float] = {}
    for provider, sym in ideas.prices_wanted(store, prof, now):
        target = Target("prices", provider, sym)
        if target in planned:
            continue
        if provider not in left:
            limit = prof.collect.budgets.get(provider)
            used = store.requests_today(provider)
            left[provider] = float("inf") if limit is None else limit // 2 - used
        if left[provider] > 0:
            left[provider] -= 1
            out.append(target)
    return [*out, Target("ideas", "sec", IDEA_LIST)]


def _execute(t: Target, providers: Providers, store: Store, now: datetime) -> tuple[int, str]:
    until = now + timedelta(hours=1)
    if t.kind == "prices":
        res = store.save_bars(t.source, t.key, providers.prices(t.source).daily(t.key))
        return res["new"] + res["revised"], f"{res['new']} new, {res['revised']} revised"
    if t.kind == "news":
        items = providers.news(t.source).search(t.query or t.key, now - timedelta(days=2), until)
        return store.save_items("news", items, symbol=t.key), f"{len(items)} seen"
    if t.kind == "filings":
        items = providers.filings().search(t.key, now - timedelta(days=7), until)
        return store.save_items("filing", items, symbol=t.key), f"{len(items)} seen"
    if t.kind == "insiders":
        trades = providers.insiders().trades(
            t.key,
            now - timedelta(days=INSIDER_WINDOW_DAYS),
            until,
            known=store.insider_accessions(t.key),
        )
        return store.save_insiders(trades), f"{len(trades)} trade line(s) from new filings"
    if t.kind == "scan":
        from . import scan as scan_mod

        rep = scan_mod.sync(providers.scan(), store, now)
        return rep.read, (
            f"{rep.days_listed} day(s) listed, {rep.read} filing(s) read, {rep.remaining} to read"
        )
    if t.kind == "events":
        events = providers.events(t.source).events(now - timedelta(days=3), until, limit=100)
        return store.save_events(events), f"{len(events)} seen"
    if t.kind == "macro":
        res = store.save_macro(t.source, t.key, providers.macro(t.source).series(t.key))
        return res["new"] + res["revised"], f"{res['new']} new, {res['revised']} revised"
    if t.kind == "attention":
        snaps = providers.attention(t.source, "" if t.key == "-" else t.key).snapshots()
        return store.save_attention(snaps), f"{len(snaps)} day(s) of the board"
    if t.kind == "voices":
        found = providers.voices(t.source).voices()
        return store.save_voices(found), f"{len(found)} seen"
    if t.kind == "social":
        posts = providers.social(t.source).posts([t.key], now - timedelta(days=14))
        return store.save_posts(posts), f"{len(posts)} seen"
    if t.kind == "calendar":
        start = now.date()
        found = providers.calendar(t.source).releases(start, start + timedelta(days=CALENDAR_DAYS))
        return store.save_calendar(t.source, found, start.isoformat()), f"{len(found)} listed"
    if t.kind == "industries":
        since = now - timedelta(days=INDUSTRY_DAYS)
        terms = profile_mod.search_terms(t.query)
        seen = providers.news(t.source).search(any_of(terms), since, until, INDUSTRY_LIMIT)
        # the source searches the whole article; one that only mentions a chip is not about chips
        items = [i for i in seen if names_one(i.title, terms)]
        fresh = store.save_items("industry", items, symbol=t.key)
        return fresh, f"{len(seen)} seen, {len(items)} name it in the headline"
    raise ValueError(f"unknown kind {t.kind!r}")


def _ideas_step(
    t: Target, queue: list[Target], prof: profile_mod.Profile, store: Store, now: datetime
) -> tuple[int, str]:
    """First the prices the list needs are put in the queue, then the finished list is noted."""
    if t.key == IDEA_PRICES:
        more = _idea_prices(store, prof, now, queue)
        queue += more
        return 0, f"{len(more) - 1} price(s) to fetch"
    from . import ideas

    fresh = ideas.remember(store, prof, now)
    return fresh, f"{fresh} new name(s) noted"


def run(
    providers: Providers,
    prof: profile_mod.Profile,
    targets: list[Target],
    store: Store,
    now: datetime | None = None,
    on_outcome: Callable[[Outcome], None] | None = None,
) -> Report:
    """Fetch every target. A failing source never stops the others; daily request budgets are
    respected and remembered in the store, so repeated runs cannot overspend a free tier. An
    answer served from the local cache costs the provider nothing and is not counted.
    `on_outcome` is told after each target, so a page can show how far a fetch has come."""
    now = now or datetime.now(UTC)
    what = ",".join(sorted({t.kind for t in targets})) or "nothing"
    report = Report(run_id=store.start_run(what))
    queue = list(targets)
    for t in queue:
        limit = prof.collect.budgets.get(t.source)
        if limit is not None and store.requests_today(t.source) >= limit:
            out = Outcome(t, "skipped", f"daily budget of {limit} requests for {t.source} used")
        else:
            hits, network = cache.traffic()
            try:
                if t.kind == "ideas":
                    new_rows, detail = _ideas_step(t, queue, prof, store, now)
                else:
                    new_rows, detail = _execute(t, providers, store, now)
                out = Outcome(t, "ok", detail, new_rows)
            except (ConnectorError, ValueError) as exc:
                out = Outcome(t, "failed", str(exc)[:200])
            except Exception as exc:  # one broken source must not stop the run
                out = Outcome(t, "failed", type(exc).__name__)
            hits_after, network_after = cache.traffic()
            free = hits_after > hits and network_after == network  # answered from the cache
            if limit is not None and not free:
                store.count_request(t.source)
        report.outcomes.append(out)
        if on_outcome:
            on_outcome(out)
        assert report.run_id is not None
        store.log_item(report.run_id, t.kind, t.source, t.key, out.status, out.detail, out.new_rows)
    assert report.run_id is not None
    store.finish_run(report.run_id)
    return report


def is_running(path: Path | None = None) -> bool:
    """Is a collection holding a fresh lock right now?"""
    lock = path or default_path().with_name("collect.lock")
    try:
        return time.time() - lock.stat().st_mtime < LOCK_STALE_SECONDS
    except FileNotFoundError:
        return False


@contextmanager
def collect_lock(path: Path | None = None) -> Iterator[None]:
    """Only one collection at a time. A lock older than two hours counts as left over."""
    lock = path or default_path().with_name("collect.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except FileNotFoundError:
                continue
            if age < LOCK_STALE_SECONDS:
                raise CollectorBusy(f"another collection is running (lock {lock})") from None
            lock.unlink(missing_ok=True)
            continue
        with os.fdopen(fd, "w") as f:
            f.write(f"{os.getpid()} {datetime.now(UTC).isoformat(timespec='seconds')}\n")
        break
    else:
        raise CollectorBusy("could not take the collection lock")
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def collect_now(
    providers: Providers | None = None,
    symbols: list[str] | None = None,
    lists: list[str] | None = None,
    what: tuple[str, ...] = KINDS,
    store_path: Path | None = None,
) -> Report:
    """Plan and run one collection with the lock, the profile and the local store."""
    providers = providers or Providers()
    prof = providers.profile()
    targets = plan(prof, symbols, lists, what)
    if not targets:
        return Report()
    with collect_lock(store_path.with_name("collect.lock") if store_path else None):
        store = Store(store_path)
        try:
            return run(providers, prof, targets, store)
        finally:
            store.close()
