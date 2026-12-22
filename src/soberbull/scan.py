"""The market-wide insider scan: who is buying across the US market, and how far to trust it.

Two steps. `sync` reads the Form 4 filings of recent business days from the EDGAR daily index into
the local store (capped per run, newest first, and it always says how much of each day was read).
`run_filter` then looks through the stored open-market trades with a filter whose definition is
fixed in code: a **preset** is pre-registered (its numbers do not change under you), and any
change of a number makes the result **exploratory**, counted as one more variant tried.

What it does not do: it does not say a match will do well. No outcomes are measured here (the
scan holds no prices). A list is a place to look; the way to test whether such events have
preceded outperformance for a name is `soberbull study SYMBOL insiders`, and that test is counted
in the ledger of looks.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from .analytics import checks as checks_mod
from .connectors.base import ConnectorError
from .connectors.scan import IndexEntry
from .store import Store

OFFICER_TOKENS = ("chief executive", "ceo", "chief financial", "cfo")
VARIANT_DAYS = 30
SYNC_DAYS = 5
SYNC_MAX = 300
HOLIDAY_AFTER_DAYS = 4  # a 404 for a day older than this is a holiday, not "not published yet"


@dataclass(frozen=True)
class Filter:
    id: str
    title: str
    side: str  # "buy" or "sell"
    min_insiders: int
    window_days: int
    min_total: float
    officers_only: bool = False
    preset: str = ""  # the preset this was derived from; "" for a preset itself
    note: str = ""

    @property
    def exploratory(self) -> bool:
        return bool(self.preset)

    def key(self) -> str:
        return (
            f"{self.side}:{self.min_insiders}:{self.window_days}:{self.min_total:g}"
            f":{'officers' if self.officers_only else 'anyone'}"
        )

    def describe(self) -> str:
        who = "the CEO or CFO" if self.officers_only else f"{self.min_insiders} or more insiders"
        if self.officers_only and self.min_insiders > 1:
            who = f"{self.min_insiders} or more of the CEO and CFO"
        verb = "bought" if self.side == "buy" else "sold (no plan trades)"
        return (
            f"{who} {verb} on the open market within {self.window_days} days, "
            f"${self.min_total:,.0f} or more in all"
        )


PRESETS: dict[str, Filter] = {
    "cluster-buy": Filter(
        "cluster-buy", "Several insiders buying", "buy", 3, 14, 100_000,
        note="Several people deciding to buy within two weeks is rarer than one.",
    ),
    "officer-buy": Filter(
        "officer-buy", "CEO or CFO buying", "buy", 1, 14, 100_000, officers_only=True,
        note="Role is read from the filing's officer title (chief executive, CEO, chief "
        "financial, CFO).",
    ),
    "large-buy": Filter(
        "large-buy", "A large purchase", "buy", 1, 14, 500_000,
        note="Size is not conviction: a large purchase can be small next to the person's wealth.",
    ),
    "cluster-sell": Filter(
        "cluster-sell", "Several insiders selling, none under a plan", "sell", 3, 14, 1_000_000,
        note="Most sales are routine or planned; sales say much less than purchases.",
    ),
}  # fmt: skip


def make_filter(
    preset: str,
    min_insiders: int | None = None,
    window_days: int | None = None,
    min_total: float | None = None,
) -> Filter:
    """A preset, or a variant of it when a number is changed (then it is exploratory)."""
    if preset not in PRESETS:
        raise ValueError(f"unknown filter {preset!r}; choose from {', '.join(PRESETS)}")
    base = PRESETS[preset]
    if min_insiders is not None and not 1 <= min_insiders <= 20:
        raise ValueError("min insiders must be between 1 and 20")
    if window_days is not None and not 1 <= window_days <= 90:
        raise ValueError("the window must be between 1 and 90 days")
    if min_total is not None and not 0 <= min_total <= 1e9:
        raise ValueError("the minimum value must be between 0 and 1,000,000,000")
    changed: dict[str, Any] = {
        k: v
        for k, v in (
            ("min_insiders", min_insiders), ("window_days", window_days), ("min_total", min_total)
        )
        if v is not None and v != getattr(base, k)
    }  # fmt: skip
    if not changed:
        return base
    return replace(base, preset=preset, **changed)


# ── step one: read what was filed ──────────────────────────────────────────────────────────


@dataclass
class SyncReport:
    days_listed: int = 0
    filings_new: int = 0
    read: int = 0
    skipped: int = 0  # no ticker (a private company, a fund)
    failed: int = 0
    trades: int = 0
    remaining: int = 0
    notes: list[str] = field(default_factory=list)

    def text(self) -> str:
        lines = [
            f"Scan sync: {self.days_listed} new day(s) listed ({self.filings_new} Form 4 filings),"
            f" {self.read} read ({self.trades} open-market trade line(s)),"
            f" {self.skipped} without a ticker, {self.failed} failed;"
            f" {self.remaining} still to read."
        ]
        lines += [f"  {n}" for n in self.notes]
        if self.remaining:
            lines.append("  Run it again to read more; coverage is shown with every result.")
        return "\n".join(lines)


def business_days(end: date, count: int) -> list[date]:
    """The `count` weekdays before `end` (not including it), newest first."""
    out: list[date] = []
    day = end
    while len(out) < count:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            out.append(day)
    return out


def sync(
    connector,
    store: Store,
    now: datetime,
    days: int = SYNC_DAYS,
    max_filings: int = SYNC_MAX,
    pause: float = 0.15,
) -> SyncReport:
    """List the Form 4 filings of the last `days` business days, then read up to `max_filings` of
    those still unread, newest first. A filing that cannot be read is retried twice on later runs
    and then left."""
    rep = SyncReport()
    today = now.astimezone(UTC).date()
    stamp = now.astimezone(UTC).isoformat(timespec="seconds")
    for day in business_days(today, max(1, min(days, 30))):
        iso = day.isoformat()
        if store.scan_day_known(iso):
            continue
        try:
            entries = connector.filings_on(day)
        except ConnectorError as exc:
            if "HTTP 404" in str(exc):
                if (today - day).days > HOLIDAY_AFTER_DAYS:
                    store.scan_register_day(iso, [], stamp)  # a holiday: nothing was filed
                else:
                    rep.notes.append(f"{iso}: the index is not published yet; try later")
            else:
                rep.notes.append(f"{iso}: {str(exc)[:120]}")
            continue
        rep.days_listed += 1
        rep.filings_new += store.scan_register_day(iso, entries, stamp)
    for item in store.scan_pending(max(1, min(max_filings, 2000))):
        if pause:
            time.sleep(pause)
        entry = IndexEntry(item["accession"], item["filed"], item["path"], "")
        try:
            issuer, trades = connector.read(entry)
        except (ConnectorError, ValueError):
            store.scan_mark(entry.accession, "failed")
            rep.failed += 1
            continue
        if issuer is None:
            store.scan_mark(entry.accession, "skipped")
            rep.skipped += 1
            continue
        rep.trades += store.scan_save_trades(issuer.name, trades)
        store.scan_mark(entry.accession, "ok")
        rep.read += 1
    rep.remaining = len(store.scan_pending(100_000))
    return rep


# ── step two: look through what was read ──────────────────────────────────────────────────


@dataclass
class Candidate:
    symbol: str
    issuer: str
    insiders: list[dict]  # owner, role, value, filed
    total: float
    first_filed: str
    last_filed: str
    max_delay: int
    price_missing: bool
    flags: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    filter: Filter
    since: str
    until: str
    candidates: list[Candidate]
    issuers_any: int  # issuers with any open-market trade in the window
    issuers_side: int  # ... on the side the filter looks at
    listed: int
    read: int
    missing_days: list[str]
    variants: int
    exploratory_variants: int

    @property
    def coverage(self) -> float | None:
        return self.read / self.listed if self.listed else None

    @property
    def complete(self) -> bool:
        return bool(self.listed) and self.read >= self.listed and not self.missing_days


def is_officer(role: str) -> bool:
    low = (role or "").lower()
    return any(t in low for t in OFFICER_TOKENS)


def run_filter(store: Store, flt: Filter, now: datetime, prof=None) -> ScanResult:
    """The matches of one filter in the stored trades, with the coverage they rest on. Makes no
    request. Running it is noted: a definition that is not a preset counts as a variant tried."""
    now = now.astimezone(UTC)
    today = now.date()
    since = (today - timedelta(days=flt.window_days)).isoformat()
    lines = store.scan_trades_since(since)
    wanted_code = "P" if flt.side == "buy" else "S"
    every = {ln["symbol"] for ln in lines}
    side = [
        ln
        for ln in lines
        if ln["code"] == wanted_code
        and (ln["acquired"] if flt.side == "buy" else not ln["acquired"] and not ln["planned"])
    ]
    by_symbol: dict[str, list[dict]] = {}
    for ln in side:
        if flt.officers_only and not is_officer(ln["role"]):
            continue
        by_symbol.setdefault(ln["symbol"], []).append(ln)
    watched = set()
    held = set()
    thesis = set()
    if prof is not None:
        from . import collector

        watched = set(collector.watched(prof))
        held = set(prof.portfolio.positions)
        thesis = {t["symbol"] for t in store.theses(status="open")}
    out: list[Candidate] = []
    for sym, rows in by_symbol.items():
        people: dict[str, dict] = {}
        for r in rows:
            p = people.setdefault(
                r["owner"],
                {"owner": r["owner"], "role": r["role"], "value": 0.0, "filed": r["filed"]},
            )
            p["value"] += r["value"] or 0.0
            p["filed"] = max(p["filed"], r["filed"])
        total = sum(p["value"] for p in people.values())
        if len(people) < flt.min_insiders or total < flt.min_total:
            continue
        delays = [
            (date.fromisoformat(r["filed"]) - date.fromisoformat(r["date"])).days for r in rows
        ]
        flags = []
        if sym in held:
            flags.append("you hold it")
        elif sym in watched:
            flags.append("on your watchlist")
        if sym in thesis:
            flags.append("you wrote a thesis")
        out.append(
            Candidate(
                symbol=sym,
                issuer=rows[0]["issuer"] or sym,
                insiders=sorted(people.values(), key=lambda p: -p["value"]),
                total=total,
                first_filed=min(r["filed"] for r in rows),
                last_filed=max(r["filed"] for r in rows),
                max_delay=max(delays),
                price_missing=any(r["value"] is None for r in rows),
                flags=flags,
            )
        )
    out.sort(key=lambda c: -c.total)
    cov = store.scan_coverage(since)
    missing = [
        d.isoformat()
        for d in business_days(today, flt.window_days)  # the weekdays before today in the window
        if d.isoformat() >= since and not store.scan_day_known(d.isoformat())
    ]
    store.scan_note_variant(
        flt.key(), flt.preset or flt.id, flt.exploratory, now.isoformat(timespec="seconds")
    )
    recent = store.scan_variants_since(
        (now - timedelta(days=VARIANT_DAYS)).isoformat(timespec="seconds")
    )
    return ScanResult(
        filter=flt,
        since=since,
        until=today.isoformat(),
        candidates=out,
        issuers_any=len(every),
        issuers_side=len({ln["symbol"] for ln in side}),
        listed=cov["listed"],
        read=cov["read"],
        missing_days=missing,
        variants=len(recent),
        exploratory_variants=sum(1 for v in recent if v["exploratory"]),
    )


# ── text ───────────────────────────────────────────────────────────────────────────────────


FOLLOW_UP = (
    "To test whether such events preceded outperformance for a name: "
    "`soberbull config add-ticker SYMBOL`, then `soberbull study SYMBOL insiders` "
    "(counted in the ledger)."
)
VARIANT_NOTE = (
    "Exploratory variants of these filters run in the last {days} days: {n}. Every variant is "
    "another way to find something; a match from the fifth variant means less than from the first."
)
READING = (
    "Reading: a list to look at, not a finding. No outcomes are measured here, so nothing says a "
    "match will do well; purchases are public and many people watch them. Public filings: names "
    f"and amounts are as filed. {checks_mod.DISCLAIMER}"
)


def result_text(res: ScanResult, compact: bool = False) -> str:
    f = res.filter
    tag = "EXPLORATORY variant of " + f.preset if f.exploratory else "preset, definition fixed"
    lines = [f"{f.id}: {f.describe()}", f"  ({tag})"]
    cov = (
        f"{res.read:,} of {res.listed:,} Form 4 filings read ({res.coverage:.0%})"
        if res.listed
        else "nothing read yet"
    )
    lines.append(f"Filed {res.since} to {res.until}. Coverage: {cov}.")
    if not res.complete:
        why = []
        if res.listed and res.read < res.listed:
            why.append(f"{res.listed - res.read:,} filings are still unread")
        if res.missing_days:
            shown = ", ".join(res.missing_days[:4]) + (" ..." if len(res.missing_days) > 4 else "")
            why.append(f"{len(res.missing_days)} business day(s) were never listed ({shown})")
        if not res.listed:
            why.append("run `soberbull scan sync` first")
        lines.append(
            "  PARTIAL: " + "; ".join(why) + ". A match can be missing, and the counts below are"
            " lower bounds."
        )
    side = "purchases" if f.side == "buy" else "sales"
    lines.append(
        f"Of {res.issuers_any} issuers with any open-market trade in the window, "
        f"{res.issuers_side} had {side}; {len(res.candidates)} match."
    )
    for c in res.candidates:
        who = len(c.insiders)
        filed = (
            c.first_filed if c.first_filed == c.last_filed else f"{c.first_filed} to {c.last_filed}"
        )
        money = f"${c.total:,.0f}" + ("+" if c.price_missing else "")
        flags = f"   [{', '.join(c.flags)}]" if c.flags else ""
        lines.append("")
        lines.append(
            f"  {c.symbol:<7}{c.issuer[:34]:<35}{who} insider(s)  {money:>12}  filed {filed}, "
            f"delay up to {c.max_delay}d{flags}"
        )
        for p in c.insiders[:4]:
            lines.append(f"            {p['owner']} ({p['role']}) ${p['value']:,.0f}")
        if who > 4:
            lines.append(f"            and {who - 4} more")
    if compact:
        return "\n".join(lines)
    if res.candidates:
        lines += ["", "  " + FOLLOW_UP]
    lines.append("")
    if res.exploratory_variants:
        lines.append(VARIANT_NOTE.format(n=res.exploratory_variants, days=VARIANT_DAYS))
    if f.note:
        lines.append(f"Note: {f.note}")
    lines.append(READING)
    return "\n".join(lines)


def status_text(store: Store, now: datetime) -> str:
    since = (now.astimezone(UTC).date() - timedelta(days=30)).isoformat()
    cov = store.scan_coverage(since)
    if not cov["days"]:
        return "The scan has read nothing yet. Run `soberbull scan sync` (needs SOBERBULL_CONTACT)."
    lines = [
        f"Scan store, filing days since {since}: {cov['read']:,} of {cov['listed']:,} Form 4 "
        f"filings read; {store.info()['scan_trades']:,} open-market trade lines kept."
    ]
    for d in cov["days"][-10:]:
        pct = d["read"] / d["listed"] if d["listed"] else 0
        lines.append(f"  {d['day']}  {d['read']:>5} of {d['listed']:<5} read  ({pct:.0%})")
    return "\n".join(lines)


def scan_text(
    store: Store,
    prof,
    now: datetime,
    preset: str = "cluster-buy",
    min_insiders: int | None = None,
    window_days: int | None = None,
    min_total: float | None = None,
) -> str:
    flt = make_filter(preset, min_insiders, window_days, min_total)
    return result_text(run_filter(store, flt, now, prof))
