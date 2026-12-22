"""Plain-text answers from the local store, for the command line and the MCP server.

Portfolio, insider trades, descriptive checks and event studies. None of them makes a request or
changes anything outside the local store.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from . import fx, journal, morning
from .analytics import checks, event_study
from .analytics import portfolio as portfolio_mod
from .readable import signed
from .store import Store


def insider_text(
    store: Store, sym: str, now: datetime, days: int = 90, include_routine: bool = False
) -> str:
    """Insider trades from Form 4 filings, newest first, with the disclosure delay."""
    since = (now - timedelta(days=max(1, min(days, 365)))).strftime("%Y-%m-%d")
    rows = store.insiders_for(sym, since)
    if not rows:
        return (
            f"No insider filings for {sym} in the store (last {days} days). Only US-listed "
            "symbols with `filings = true` in the profile are collected."
        )
    shown = [r for r in rows if include_routine or r["code"] in ("P", "S")]
    lines = [
        f"{sym}, insider trades, last {days} days (SEC Form 4). Open-market purchases (P) and "
        "sales (S) show a choice; sales are often planned under a Rule 10b5-1 plan."
    ]
    for r in shown:
        kind = {"P": "BUY ", "S": "SELL"}.get(r["code"], f"{r['code']}   ")
        delay = (datetime.fromisoformat(r["filed"]) - datetime.fromisoformat(r["date"])).days
        price = f"@ {r['price']:,.2f}" if r["price"] else "@ n/a"
        value = f"${r['value']:,.0f}" if r["value"] else "n/a"
        plan = " [10b5-1 plan]" if r["planned"] else ""
        lines.append(
            f"  {r['date']} {kind} {r['shares']:>12,.0f} sh {price:<12} {value:>14}  "
            f"{r['owner']} ({r['role']}), filed +{delay}d{plan}"
        )
    hidden = len(rows) - len(shown)
    if hidden:
        lines.append(f"  ({hidden} routine line(s): awards, tax withholding, exercises, gifts)")
    if not shown:
        lines.append("  No open-market purchases or sales in this period.")
    lines.append("(public filings; describes what happened, not what it means)")
    return "\n".join(lines)


FLAG_WORDS = {
    "Volatility regime": "unusual swings",
    "Co-movement with the benchmark": "moves unlike its benchmark",
    "Change in the average return": "average return shifted",
}


def portfolio_state(store: Store, prof, now: datetime):
    """The holdings valued from the store, and per symbol the short flags worth a look (large
    move, new filing, insider purchase, an unusual check). Makes no request."""
    held = prof.portfolio
    closes = {}
    for sym in held.positions:
        close, _, _ = morning.symbol_closes(store, prof, sym, now)
        if close is not None:
            closes[sym] = close
    view = portfolio_mod.analyse(
        held.positions,
        closes,
        held.cash,
        held.currency,
        fx.quotes_of(prof),
        fx.rates_for(store, prof),
    )
    flags: dict[str, list[str]] = {sym: [] for sym in held.positions}
    if held.positions:
        digest = morning.build(store, prof, now, symbols=list(held.positions))
        for alert in digest.alerts:
            sym = alert.split(" ", 1)[0].rstrip(":")
            if sym not in flags:
                continue
            if "your thesis #" in alert:
                flags[sym].append("thesis tripwire")
            elif " filed " in alert:
                flags[sym].append("new filing")
            elif " rose " in alert or " fell " in alert:
                flags[sym].append("large move")
            elif "bought" in alert:
                flags[sym].append("insider purchase")
        for sym, lines in digest.checks.items():
            for line in lines:
                title = line.split(":", 1)[0]
                flags.setdefault(sym, []).append(FLAG_WORDS.get(title, title))
    return view, flags


def portfolio_text(store: Store, prof, now: datetime) -> str:
    held = prof.portfolio
    if not held.positions:
        return (
            "No positions in your profile. Add one with `soberbull config add-position MU 10 "
            "--cost 85.5` or on the Portfolio page of the dashboard."
        )
    view, flags = portfolio_state(store, prof, now)
    if not view.holdings:
        return "No prices stored yet for your positions. Run `soberbull collect` first."
    cur = held.currency
    lines = [
        f"Portfolio on {view.day}: {view.total:,.0f} {cur} "
        f"({view.invested:,.0f} invested + {view.cash:,.0f} cash)",
        "",
        *[f"  {s}" for s in portfolio_mod.summary_lines(view, cur)],
        "",
        f"  {'symbol':<9}{'value':>11}{'weight':>8}{'risk':>7}{'today':>8}{'5 days':>8}"
        f"{'vs cost':>9}  flags",
    ]
    for h in view.holdings:
        risk = f"{h.risk_share * 100:.0f}%" if h.risk_share is not None else "n/a"
        five = f"{signed(h.ret5 * 100, 1)}%" if h.ret5 is not None else "n/a"
        cost = f"{signed(h.pnl_pct * 100, 1)}%" if h.pnl_pct is not None else "-"
        stale = ["stale"] if h.stale else []
        lines.append(
            f"  {h.symbol:<9}{h.value:>11,.0f}{h.weight * 100:>7.0f}%{risk:>7}"
            f"{h.day_ret * 100:>+7.1f}%{five:>8}{cost:>9}  "
            + ", ".join(dict.fromkeys(flags.get(h.symbol, []) + stale))
        )
    note = (
        "Prices as stored, no currency conversion needed"
        if not view.conversions
        else "Converted at the ECB's daily rates"
    )
    lines += ["", f"  {checks.DISCLAIMER} {note}."]
    return "\n".join(lines)


STUDY_KINDS = ("insiders", "sales", "filings")


def study_events(
    store: Store, sym: str, what: str, match: str | None = None
) -> tuple[str, list, str]:
    """The dates of past events of one kind for a symbol, a phrase naming them and a note about
    them (may be empty). Insider trades count on the day they were filed (when the market could
    first know). `insiders` are open-market purchases, `sales` open-market sales."""
    if what in ("insiders", "sales"):
        code = "P" if what == "insiders" else "S"
        rows = [r for r in store.insiders_for(sym, "1970-01-01", 1000) if r["code"] == code]
        dates = [r["filed"] or r["date"] for r in rows]
        if what == "insiders":
            return "open-market insider purchases", dates, ""
        planned = sum(r["planned"] for r in rows)
        note = (
            f"{planned} of {len(rows)} sale lines are marked in the filings as Rule 10b5-1 plan "
            "trades: scheduled long before, so a sale on its own says little about the day."
        )
        return "open-market insider sales", dates, note
    rows = store.items_for("filing", sym, "1970-01-01T00:00:00", 200)
    if match:
        rows = [r for r in rows if match.lower() in r["title"].lower()]
    label = "filings" + (f" with '{match}' in the title" if match else "")
    return label, [r["published"][:10] for r in rows], ""


def _noun(label: str, n: int) -> str:
    """`open-market insider purchases` -> `open-market insider purchase` for one event."""
    if n != 1:
        return label
    return (
        label.replace("filings", "filing", 1)
        .replace("purchases", "purchase", 1)
        .replace("sales", "sale", 1)
    )


def study_headline(store: Store, prof, sym: str, what: str, now: datetime) -> str:
    """One plain sentence about what an event study found, with the number of events in front.
    Makes no request and writes nothing (the full text, `study_text`, is what the ledger counts)."""
    close, bench, _ = morning.symbol_closes(store, prof, sym, now)
    if close is None:
        return "No price history stored."
    label, dates, _ = study_events(store, sym, what)
    if not dates:
        return f"No {label} on record."
    res = event_study.event_study(close, bench, dates)
    if not res.horizons:
        return (
            f"Not enough price history around the {len(dates)} {_noun(label, len(dates))} "
            "to measure anything."
        )
    h = next((x for x in res.horizons if x.horizon == 5), res.horizons[-1])
    base = "its benchmark" if res.market_model else "its own average"
    if h.n < event_study.MIN_EVENTS:
        return (
            f"Only {h.n} past {_noun(label, h.n)} could be measured: too few to say anything "
            f"(average {signed(h.mean * 100, 1)}% beyond {base} over {h.horizon} days)."
        )
    if h.notable:
        return (
            f"After {h.n} past {_noun(label, h.n)}, {sym} did on average "
            f"{signed(h.mean * 100, 1)}% beyond {base} over {h.horizon} days: more than chance "
            "usually produces. A prompt to look at the chart, not a finding."
        )
    return (
        f"After {h.n} past {_noun(label, h.n)}: average {signed(h.mean * 100, 1)}% beyond {base} "
        f"over {h.horizon} "
        "days. Chance alone produces a result like this easily."
    )


def study_text(
    store: Store, prof, sym: str, what: str, now: datetime, match: str | None = None
) -> str:
    """Abnormal returns around past events of one kind, from the local store (no request)."""
    if what not in STUDY_KINDS:
        return f"usage: study SYMBOL {'|'.join(STUDY_KINDS)}"
    close, bench, bench_name = morning.symbol_closes(store, prof, sym, now)
    if close is None:
        return f"No price history for {sym} in the store, so there is nothing to study."
    label, dates, note = study_events(store, sym, what, match)
    if not dates:
        return f"No {label} for {sym} in the store (collect first, or none happened)."
    res = event_study.event_study(close, bench, dates)
    ledger_note = ""
    if res.horizons:  # every result shown is a look; the ledger counts it (a local write)
        journal.record_study(
            store, sym, what, match, label, res, f"{close.index[-1]:%Y-%m-%d}", now
        )
        ledger_note = journal.study_ledger_note(store, sym, label, now)
    base = f"against {bench_name}" if res.market_model and bench_name else "against its own average"
    dated = "; dated by the filing day" if what in ("insiders", "sales") else ""
    noun = _noun(label, res.events)
    lines = [f"{sym}, return beyond the market after {res.events} {noun} ({base}{dated})"]
    if note:
        lines.append(f"  {note}")
    if not res.market_model:
        lines.append(
            "  No benchmark in the store: returns are only compared with the stock's own average."
        )
    if res.skipped:
        why = ", ".join(f"{n} {k}" for k, n in res.skipped.items())
        lines.append(f"  {res.used} used, {sum(res.skipped.values())} left out ({why}).")
    if not res.horizons:
        lines.append("  Not enough price history around these events to measure anything.")
    for h in res.horizons:
        mark = "*" if h.notable else " "
        unit = "day" if h.horizon == 1 else "days"
        lines.append(
            f" {mark} {h.horizon} {unit}: average {signed(h.mean * 100, 2)}%,"
            f" median {signed(h.median * 100, 2)}%,"
            f" {round(h.share_positive * h.n)} of {h.n} positive, p = {h.p_value:.2f}"
        )
    few = min((h.n for h in res.horizons), default=0)
    if res.horizons and few < event_study.MIN_EVENTS:
        lines.append(
            f"  Fewer than {event_study.MIN_EVENTS} usable events: shown, but never called unusual."
        )
    lines.append(
        "Reading: p comes from flipping the signs of the observed results (no distribution"
        f" assumed) and is compared with {res.threshold:.3f} because {len(event_study.HORIZONS)}"
        " horizons were looked at. Pure noise passes that bar in about 3% of cases. Events"
        " cluster in time and in market phases, so even a low p is a prompt to look at the chart,"
        f" not a finding. {checks.DISCLAIMER}"
    )
    if ledger_note:
        lines.append(ledger_note)
    return "\n".join(lines)


def checks_text(store: Store, prof, sym: str, now: datetime) -> str:
    results = morning.symbol_checks(store, prof, sym, now)
    if not results:
        return f"No price history for {sym} in the store, so there is nothing to check."
    lines = [f"{sym}, checks on closing prices ({checks.DISCLAIMER})"]
    for c in results:
        mark = "*" if c.notable else " "
        lines.append(f" {mark} {c.title}: {c.text}")
    lines.append("(* unusual against its own history)")
    return "\n".join(lines)
