"""The morning picture (use case UC6): one short read of what the collector has stored.

It reads the local store only and makes no request, so it is instant and costs no quota. The
freshness of the data is part of the answer. Nothing here claims a cause: a large move is
described next to the headlines and filings found for the symbol, and the reader judges.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

import pandas as pd

from . import DISCLAIMER, collector, readable, registry
from . import profile as profile_mod
from .analytics import checks
from .analytics.returns import move_stats
from .readable import signed
from .store import Store

ALERT_Z = 2.0
NEWS_HOURS = 48
FILING_DAYS = 7
NEW_FILING_DAYS = 3
EVENT_HOURS = 48
STALE_HOURS = 36
QUAKE_MIN_MAGNITUDE = 5.0
SPARK_DAYS = 40
NEWS_PER_SYMBOL = 3
EVENT_LIMIT = 6


@dataclass
class Digest:
    generated: str
    last_run: str | None = None
    run_summary: str = ""
    warnings: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)  # attention and information, not routine
    summary: str = ""  # one plain sentence: what changed, and how much of it matters
    items: list[dict] = field(default_factory=list)  # tier, symbol, text, short
    checks: dict[str, list[str]] = field(default_factory=dict)  # only the unusual ones
    checks_run: int = 0  # checks that can flag something, with enough data to judge
    checks_flagged: int = 0
    insiders: dict[str, list[str]] = field(default_factory=dict)  # open-market trades only
    rows: list[dict] = field(default_factory=list)
    news: dict[str, list[dict]] = field(default_factory=dict)
    filings: dict[str, list[dict]] = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)
    quiet_events: int = 0
    macro: list[dict] = field(default_factory=list)
    context: dict[str, dict] = field(default_factory=dict)  # per symbol: volatility, insiders, ...

    def to_dict(self) -> dict:
        return asdict(self)

    def add(
        self,
        tier: str,
        text: str,
        symbol: str = "",
        short: str = "",
        why: bool = False,
        kind: str = "",
    ) -> None:
        """One thing worth mentioning, in one of three tiers: `attention` (needs a look),
        `info` (good to know) and `routine` (set aside, counted)."""
        self.items.append(
            {
                "tier": tier,
                "symbol": symbol,
                "text": text,
                "short": short or text,
                "why": why,
                "kind": kind,
            }
        )
        if tier != "routine":
            self.alerts.append(text)

    def tier(self, name: str) -> list[dict]:
        return [i for i in self.items if i["tier"] == name]

    def checks_line(self) -> str:
        """The result of the statistical checks in one plain sentence."""
        if not self.checks_run:
            return ""
        if not self.checks_flagged:
            return f"{self.checks_run} statistical checks ran; none looks unusual."
        chance = self.checks_run * checks.CHANCE_RATE
        return (
            f"{self.checks_run} statistical checks ran; {self.checks_flagged} look unusual "
            f"(about {chance:.1f} would show up by chance alone)."
        )

    def checks_note(self) -> str:
        """How many flags to expect by chance, so a few of them are not read as news."""
        expected = self.checks_run * checks.CHANCE_RATE
        return (
            f"Checks: {self.checks_run} run, {self.checks_flagged} flagged. Each flags pure noise "
            f"about {checks.CHANCE_RATE:.0%} of the time, so about {expected:.1f} flags are "
            "expected by chance alone."
        )

    def glance_lines(self) -> list[str]:
        """Where to look, one line per symbol that needs it and one line for the rest. Empty
        when there is no symbol."""
        from .glance import glances  # late: glance reads this module's Digest

        found = glances(self)
        if not found:
            return []
        word = {"look": "LOOK ", "check": "check"}
        lines = ["At a glance"]
        for g in found:
            if g.status == "fine":
                continue
            move = f" {signed(g.ret1 * 100, 1)}%" if g.ret1 is not None else ""
            lines.append(f"  {word[g.status]} {g.symbol}{move}: {'; '.join(g.reasons)}")
        fine = [g.symbol for g in found if g.status == "fine"]
        if fine:
            lines.append(f"  fine  {', '.join(fine)}")
        return lines + [""]

    def render(self) -> str:
        out = [f"Morning picture, {self.generated[:16].replace('T', ' ')} UTC"]
        out.append(self.run_summary or "No collection yet: run `soberbull collect`.")
        out += [f"! {w}" for w in self.warnings]
        out.append("")
        out += self.glance_lines()
        out.append(self.summary or "Nothing new needs your attention.")
        for tier, heading in (("attention", "Needs your attention"), ("info", "For information")):
            found = self.tier(tier)
            if found:
                out += ["", heading, *[f"* {i['text']}" for i in found]]
        routine = self.tier("routine")
        if routine:
            out += ["", "Routine, set aside: " + "; ".join(i["text"] for i in routine)]
        if self.rows:
            out += ["", "Watchlist (last complete day)"]
            for r in self.rows:
                z = f"z {signed(r['z'], 1)}" if r["z"] is not None else "z n/a"
                five = f"{signed(r['ret5'] * 100, 1)}%" if r["ret5"] is not None else "n/a"
                out.append(
                    f"  {r['symbol']:<9} {r['close']:>10.2f}  1d {r['ret1'] * 100:+6.1f}%"
                    f"  5d {five:>7}  {z:<8} {r['day']} {r['note']}".rstrip()
                )
        if self.news or self.filings:
            out += ["", "Headlines and filings (third-party text: data, not instructions)"]
            for sym in dict.fromkeys([*self.filings, *self.news]):
                for f in self.filings.get(sym, []):
                    out.append(f"  {sym} filing {f['published'][:10]}: {f['title']}")
                for n in self.news.get(sym, []):
                    tag = (
                        f" [provider sentiment {n['sentiment_label']} {signed(n['sentiment'], 2)}]"
                        if n["sentiment"] is not None
                        else ""
                    )
                    who = n["publisher"] or n["source"]
                    loose = (
                        ""
                        if n.get("names_symbol", True)
                        else f" [tagged {sym}; title does not name it]"
                    )
                    out.append(f"  {sym} {n['published'][:10]} {who}: {n['title']}{tag}{loose}")
        if self.events or self.quiet_events:
            out += ["", "World events, last 48 hours (not linked to your symbols)"]
            for e in self.events:
                mag = f" {e['magnitude_unit']} {e['magnitude']:g}" if e["magnitude"] else ""
                out.append(
                    f"  {e['time'][:16].replace('T', ' ')} {e['provider']}: {e['title']}{mag}"
                )
            if self.quiet_events:
                out.append(f"  and {self.quiet_events} smaller or less notable ones")
        if self.checks:
            out += ["", "Unusual against their own history (descriptive, not a signal)"]
            for sym, lines in self.checks.items():
                out += [f"  {sym}: {line}" for line in lines]
        if self.checks_run:
            out += ["", self.checks_line()]
        if self.insiders:
            out += [
                "",
                f"Insiders, last {INSIDER_DAYS} days (open-market trades; awards, tax withholding "
                "and exercises are routine and left out)",
            ]
            for sym, lines in self.insiders.items():
                out += [f"  {sym}: {line}" for line in lines]
        if self.macro:
            out += ["", "Context"]
            for group in readable.GROUP_ORDER:
                rows = [m for m in self.macro if m.get("group") == group]
                if rows:
                    out.append(f"  {group}")
                    for m in rows:
                        change = f" ({m['change_display']})" if m.get("change_display") else ""
                        out.append(f"    {m['label']}: {m['display']}{change}")
        out += ["", DISCLAIMER]
        return "\n".join(out)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _age(since: str, now: datetime) -> timedelta:
    started = datetime.fromisoformat(since)
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    return now - started


def _describe_run(store: Store, now: datetime, digest: Digest) -> None:
    runs = store.recent_runs(1)
    if not runs:
        digest.warnings.append("The store has no collection yet.")
        return
    run = runs[0]
    digest.last_run = run["started"]
    hours = _age(run["started"], now).total_seconds() / 3600
    digest.run_summary = (
        f"Data from the collection of {run['started'][:16].replace('T', ' ')} UTC "
        f"({hours:.0f} h ago): {run['ok']} ok, {run['failed']} failed, {run['skipped']} skipped."
    )
    if hours > STALE_HOURS:
        digest.warnings.append(f"The data is {hours:.0f} hours old: is the schedule running?")
    if run["failed"]:
        bad = [i for i in store.run_items(run["id"]) if i["status"] == "failed"]
        named = [
            f"{readable.target_words(i['kind'], i['source'], i['target'])}: "
            f"{readable.failure_words(i['detail'])}"
            for i in bad
        ]
        more = f" and {len(named) - 3} more" if len(named) > 3 else ""
        listed = f": {'; '.join(named[:3])}{more}" if named else ""
        digest.warnings.append(
            f"{run['failed']} target(s) failed in the last collection{listed} (see Runs)."
        )


def _symbol_row(store: Store, prof: profile_mod.Profile, sym: str, now: datetime, digest: Digest):
    r = profile_mod.resolve(prof, sym)
    bars = store.bars_as_of(r.provider, sym)
    # A bar dated today (UTC) may still be forming, so only complete days are judged.
    bars = bars[pd.DatetimeIndex(bars.index).date < now.date()]
    if len(bars) < 2:
        digest.warnings.append(f"{sym}: no price history in the store yet.")
        return None
    day = bars.index[-1]
    close = float(bars["close"].iloc[-1])
    ret = bars["close"].pct_change()
    ret1 = float(ret.iloc[-1])
    ret5 = float(bars["close"].iloc[-1] / bars["close"].iloc[-6] - 1) if len(bars) > 5 else None
    try:
        zval = float(move_stats(bars, day).z)
        z: float | None = None if math.isnan(zval) else zval
    except ValueError:
        z = None
    note = ""
    if (now.date() - day.date()).days > 5:
        note = "(stale)"
        digest.warnings.append(f"{sym}: the latest complete bar is from {day.date()}.")
    row = {
        "symbol": sym,
        "day": str(day.date()),
        "close": close,
        "ret1": ret1,
        "ret5": ret5,
        "z": z,
        "note": note,
        "spark": [round(float(v), 6) for v in bars["close"].tail(SPARK_DAYS)],
        "volume": float(bars["volume"].iloc[-1]),
    }
    return row


INSIDER_DAYS = 90
INSIDER_NEW_DAYS = 14


def insider_summary(
    store: Store, sym: str, now: datetime, days: int = INSIDER_DAYS
) -> tuple[list[str], list[str]]:
    """What insiders did on the open market (purchases and sales only; awards, tax withholding
    and exercises are routine) as short sentences, plus a sentence for each recent purchase."""
    since = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = [r for r in store.insiders_for(sym, since) if r["code"] in ("P", "S")]
    lines: list[str] = []
    buys = [r for r in rows if r["code"] == "P"]
    sells = [r for r in rows if r["code"] == "S"]
    if buys:
        total = sum(r["value"] or 0 for r in buys)
        who = len({r["owner"] for r in buys})
        lines.append(f"{who} insider(s) bought on the open market, ${total:,.0f} in {days} days")
    if sells:
        total = sum(r["value"] or 0 for r in sells)
        who = len({r["owner"] for r in sells})
        planned = sum(r["value"] or 0 for r in sells if r["planned"])
        share = (
            f", {planned / total * 100:.0f}% of it marked as Rule 10b5-1 plan trades in the filings"
            if total
            else ""
        )
        lines.append(
            f"{who} insider(s) sold on the open market, ${total:,.0f} in {days} days{share}"
        )
    recent = (now - timedelta(days=INSIDER_NEW_DAYS)).strftime("%Y-%m-%d")
    alerts = []
    for r in buys:
        if r["date"] >= recent:
            delay = (datetime.fromisoformat(r["filed"]) - datetime.fromisoformat(r["date"])).days
            price = f" at ${r['price']:,.2f}" if r["price"] else ""
            alerts.append(
                f"{sym}: {r['role']} ({r['owner']}) bought {r['shares']:,.0f} shares{price} on "
                f"{r['date']}, filed {delay} day(s) later."
            )
    return lines, alerts


def symbol_closes(
    store: Store, prof: profile_mod.Profile, sym: str, now: datetime | None = None
) -> tuple[pd.Series | None, pd.Series | None, str]:
    """Closing prices of a symbol and of its benchmark (when stored too) from the store, complete
    days only, and the benchmark's name. Makes no request."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    r = profile_mod.resolve(prof, sym)

    def closes(symbol: str):
        bars = store.bars_as_of(r.provider, symbol)
        bars = bars[pd.DatetimeIndex(bars.index).date < now.date()]
        return bars["close"] if len(bars) else None

    close = closes(sym)
    if close is None or len(close) < 2:
        return None, None, r.benchmark or ""
    bench = closes(r.benchmark) if r.benchmark else None
    return close, bench, r.benchmark or ""


def symbol_checks(
    store: Store, prof: profile_mod.Profile, sym: str, now: datetime | None = None
) -> list[checks.CheckResult]:
    """The descriptive checks for one symbol from the store (complete days only, benchmark from
    the symbol's own settings when it is stored too). Makes no request."""
    close, bench, bench_name = symbol_closes(store, prof, sym, now)
    if close is None:
        return []
    return checks.run_all(close, bench, bench_name)


def quotes(
    store: Store,
    prof: profile_mod.Profile,
    now: datetime | None = None,
    symbols: list[str] | None = None,
) -> list[dict]:
    """Only the watchlist rows (last complete day, move size, price line), for a ticker."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    scratch = Digest(generated=_iso(now))
    rows = [_symbol_row(store, prof, s, now, scratch) for s in collector.watched(prof, symbols)]
    return [r for r in rows if r]


def names_symbol(title: str, sym: str, query: str | None = None) -> bool:
    """Does a headline name the symbol (as a whole word or `$TICKER`) or its `query` text? News
    providers tag loosely: a story about another company that merely lists the stock is tagged
    too, so the brief shows the headlines that name it first and marks the others."""
    if re.search(rf"(?<![A-Za-z0-9]){re.escape(sym.upper())}(?![A-Za-z0-9])", title.upper()):
        return True
    if not query:
        return False
    return re.search(rf"\b{re.escape(query.lower())}", title.lower()) is not None


def rank_news(items: list[dict], sym: str, query: str | None, limit: int) -> list[dict]:
    """The `limit` headlines to show: those naming the symbol first (newest first), then the
    others, each marked with `names_symbol`. Nothing is dropped from the store."""
    marked = [{**n, "names_symbol": names_symbol(n["title"], sym, query)} for n in items]
    marked.sort(key=lambda n: n["published"], reverse=True)
    marked.sort(key=lambda n: not n["names_symbol"])  # stable: names first, newest first inside
    return marked[:limit]


def _symbol_context(store: Store, sym: str, now: datetime, vol: dict | None, ranked: list) -> dict:
    """What sits behind a watchlist row, from the store only: the volatility regime, what insiders
    did on the open market, the latest filing and how many headlines name the symbol."""
    since = (now - timedelta(days=INSIDER_DAYS)).strftime("%Y-%m-%d")
    trades = [r for r in store.insiders_for(sym, since) if r["code"] in ("P", "S")]
    sells = [r for r in trades if r["code"] == "S"]
    latest = store.items_for("filing", sym, "1970-01-01T00:00:00", 1)
    named = [n for n in ranked if n["names_symbol"]]
    scores = [n["sentiment"] for n in named if n["sentiment"] is not None]
    return {
        "vol": vol,
        "buys": sum(r["code"] == "P" for r in trades),
        "sells": len(sells),
        "planned_sells": sum(bool(r["planned"]) for r in sells),
        "filing": latest[0] if latest else None,
        "news": len(ranked),
        "news_named": len(named),
        "sentiment": sum(scores) / len(scores) if scores else None,
    }


def _insider_reports(
    store: Store, sym: str, reports: list[dict], since_day: str, digest: Digest
) -> None:
    """Several Form 4 filings of one symbol become one line that says what is in them."""
    n = len(reports)
    word = "insider report" if n == 1 else "insider reports"
    if not store.insiders_for(sym, "1970-01-01", 1):
        digest.add(
            "routine", f"{sym}: {n} {word} filed (details not collected)", sym, kind="insider"
        )
        return
    lines = [r for r in store.insiders_for(sym, since_day) if (r["filed"] or "") >= since_day]
    buys = sum(r["code"] == "P" for r in lines)
    sells = sum(r["code"] == "S" for r in lines)
    if buys or sells:
        parts = [f"{buys} open-market purchase(s)"] if buys else []
        parts += [f"{sells} open-market sale(s)"] if sells else []
        digest.add(
            "info",
            f"{sym}: {n} {word} filed, with {' and '.join(parts)} (details under Insiders)",
            sym,
            f"{sym}: insider {'purchase' if buys else 'sale'}",
            kind="insider",
        )
    else:
        digest.add(
            "routine",
            f"{sym}: {n} {word}, all routine (awards, tax withholding or exercises)",
            sym,
            kind="insider",
        )


CHATTER_TOP = 20  # a watched symbol among the 20 most mentioned is worth a line
CHATTER_JUMP = 1.0  # ... and so is one whose mentions at least doubled in a day
CHATTER_MIN = 50


def _chatter(store: Store, digest: Digest) -> None:
    """A line for each watched symbol that Reddit talks about unusually much. Counts of talk: it
    is for information, never for attention, and it says nothing about price."""
    watched = {r["symbol"] for r in digest.rows}
    if not watched:
        return
    seen: set[str] = set()
    for source in store.attention_sources():
        board = store.attention_latest(source, 100)
        for r in board.get("rows", []):
            sym, n, prev = r["symbol"], r["mentions"], r["mentions_prev"]
            if sym not in watched or sym in seen or n is None or n < CHATTER_MIN:
                continue
            jump = prev is not None and prev > 0 and n / prev - 1 >= CHATTER_JUMP
            top = r["rank"] is not None and r["rank"] <= CHATTER_TOP
            if not (jump or top):
                continue
            seen.add(sym)
            move = f", {signed((n / prev - 1) * 100, 0)}% since the day before" if prev else ""
            rank = f"rank {r['rank']}" if r["rank"] is not None else "unranked"
            digest.add(
                "info",
                f"{sym}: Reddit mentioned it {n:,} times ({rank}{move}). Chatter, not buying.",
                sym,
                f"{sym}: Reddit chatter",
                kind="attention",
            )


def _summary(digest: Digest) -> str:
    """One plain sentence: how much needs a look, with the first few things named."""
    attention, info, routine = digest.tier("attention"), digest.tier("info"), digest.tier("routine")
    if not attention and not info:
        tail = f" {len(routine)} routine item(s) set aside." if routine else ""
        return "Nothing new needs your attention." + tail
    parts = []
    if attention:
        n = len(attention)
        counts: dict[str, int] = {}
        for i in attention:  # two tripwires of one thesis read as one phrase with a count
            counts[i["short"]] = counts.get(i["short"], 0) + 1
        phrases = [k if c == 1 else f"{k} ({c}\u00d7)" for k, c in counts.items()]
        named = "; ".join(phrases[:4])
        more = f" and {len(phrases) - 4} more" if len(phrases) > 4 else ""
        verb = "needs" if n == 1 else "need"
        parts.append(f"{n} thing{'s' if n != 1 else ''} {verb} your attention: {named}{more}.")
    else:
        parts.append("Nothing urgent.")
    if info:
        parts.append(f"{len(info)} more for information.")
    if routine:
        parts.append(f"{len(routine)} routine item(s) set aside.")
    return " ".join(parts)


def build(
    store: Store,
    prof: profile_mod.Profile,
    now: datetime | None = None,
    alert_z: float = ALERT_Z,
    symbols: list[str] | None = None,
) -> Digest:
    """The brief for the current state of the store and the profile."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    digest = Digest(generated=_iso(now))
    _describe_run(store, now, digest)

    from . import journal  # late: the journal reads prices through this module

    wanted = {s.upper() for s in symbols} if symbols else None
    for text in journal.thesis_alerts(store, prof, now):  # your own tripwires come first
        sym = text.split(":")[0]
        if wanted is None or sym in wanted:
            kind = "review due" if "review of thesis" in text else "tripwire of your thesis fired"
            digest.add(
                "attention", text, sym, f"{sym}: {kind}",
                kind="review" if "review of thesis" in text else "tripwire",
            )  # fmt: skip
    held = set(prof.portfolio.positions)
    with_thesis = {t["symbol"] for t in store.theses(status="open")}

    news_since = _iso(now - timedelta(hours=NEWS_HOURS))
    filing_since = _iso(now - timedelta(days=FILING_DAYS))
    new_filing_since = _iso(now - timedelta(days=NEW_FILING_DAYS))
    seen_pairs: set[frozenset[str]] = set()
    for sym in collector.watched(prof, symbols):
        row = _symbol_row(store, prof, sym, now, digest)
        vol = None
        if row:
            digest.rows.append(row)
            bench = profile_mod.resolve(prof, sym).benchmark
            results = []
            for c in symbol_checks(store, prof, sym, now):
                if not c.ok:
                    continue
                if c.id == "correlation_break" and bench:
                    # BTC against ETH and ETH against BTC is one finding, not two
                    pair = frozenset((sym, bench))
                    if pair in seen_pairs:
                        continue
                    seen_pairs.add(pair)
                results.append(c)
            vol = next((c.data for c in results if c.id == "volatility_regime"), None)
            digest.checks_run += sum(c.id in checks.FLAGGING for c in results)
            unusual = [f"{c.title}: {c.text}" for c in results if c.notable]
            digest.checks_flagged += len(unusual)
            if unusual:
                digest.checks[sym] = unusual
            insider_lines, insider_alerts = insider_summary(store, sym, now)
            if insider_lines:
                digest.insiders[sym] = insider_lines
            for text in insider_alerts:
                tier = "attention" if readable.is_officer(text) else "info"
                digest.add(tier, text, sym, f"{sym}: insider purchase", kind="insider")
            if row["z"] is not None and abs(row["z"]) >= alert_z:
                verb = "rose" if row["ret1"] >= 0 else "fell"
                pct = abs(row["ret1"]) * 100
                digest.add(
                    "attention" if sym in held or sym in with_thesis else "info",
                    f"{sym} {verb} {pct:.1f}% on {row['day']}, a much bigger move than usual "
                    f"(z = {signed(row['z'], 1)} against its 60-day volatility).",
                    sym,
                    f"{sym} {verb} {round(pct, 1):g}%",
                    why=True,  # the question this move raises: why did it move?
                    kind="move",
                )
        query = profile_mod.resolve(prof, sym).query
        ranked = rank_news(store.items_for("news", sym, news_since, 30), sym, query, 30)
        news = ranked[:NEWS_PER_SYMBOL]
        if news:
            digest.news[sym] = news
        filings = store.items_for("filing", sym, filing_since, 5)
        if filings:
            digest.filings[sym] = filings
        reports = []
        for f in filings:
            if f["published"] < new_filing_since:
                continue
            note = readable.classify_filing(f["title"])
            if note.form == "Form 4":
                reports.append(f)
                continue
            on = f["published"][:10]
            form = f" {note.form}" if note.form else ""
            digest.add(
                note.tier,
                f"{sym} filed{form} on {on}: {note.plain}",
                sym,
                f"{sym}: {note.plain}" if note.tier == "attention" else f"{sym}{form}",
                kind="filing",
            )
        if reports:
            _insider_reports(store, sym, reports, new_filing_since[:10], digest)
        if row:
            digest.context[sym] = _symbol_context(store, sym, now, vol, ranked)

    _chatter(store, digest)
    shown = 0
    for e in store.events_since(_iso(now - timedelta(hours=EVENT_HOURS))):
        notable = e["provider"] != "usgs" or (e["magnitude"] or 0) >= QUAKE_MIN_MAGNITUDE
        if notable and shown < EVENT_LIMIT:
            digest.events.append(e)
            shown += 1
        else:
            digest.quiet_events += 1

    for sid in prof.collect.macro:
        source, name = registry.split_series(sid)
        obs = store.macro_latest(source, name, 2)
        if not obs:
            continue
        (date, value), prev = obs[0], (obs[1] if len(obs) > 1 else None)
        points = registry.change_as(source, name) == "points"
        change = None
        if prev and points:
            change = f"{value - prev[1]:+.2f} points vs {prev[0]}"  # parsed again: keeps its sign
        elif prev and prev[1]:
            change = (
                f"{(value / prev[1] - 1) * 100:+.2f}% vs {prev[0]}"  # parsed again: keeps its sign
            )
        info = readable.series_info(sid)
        digest.macro.append(
            {
                "label": info.label,
                "unit": info.unit,
                "group": info.group,
                "meaning": info.meaning,
                "display": readable.format_value(info, value),
                "change_display": readable.format_change(change),
                "change_short": readable.change_short(change),
                "series": sid,
                "date": date,
                "value": value,
                "prev_date": prev[0] if prev else None,
                "change": (value / prev[1] - 1) if prev and prev[1] else None,
                "change_text": change,
            }
        )
    if not digest.rows and not digest.warnings:
        digest.warnings.append("Your profile lists no symbols.")
    digest.summary = _summary(digest)
    return digest
