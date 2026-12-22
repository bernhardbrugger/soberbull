"""The evidence journal: why do you hold it, what would make you look again, what happened since.

Two parts that share one idea (a number is only worth as much as the honesty of how it was found):

* **Theses.** You write down, once, why you hold or watch a symbol, and a few *tripwires*: plain
  conditions the local store can check (a close under a price, a loss against your entry, several
  insiders selling, a filing with some words in its title). A thesis is never edited afterwards,
  only closed or given notes, so hindsight cannot rewrite what you believed at the time. Tripwires
  only count evidence dated after you wrote the thesis. Closed theses are scored against the
  benchmark, with the sample size in plain sight.
* **The ledger of looks.** Every study the desk shows you is a hypothesis you tried. Try enough and
  some pass by luck, so each look is recorded and the ledger says how many were taken, how many
  pass on their own, how many chance alone would give, and how many survive a
  Benjamini-Hochberg correction for all of them.

Descriptive and read-only towards the outside world: nothing here says what to buy or sell. The
journal is your own writing and stays in your local store.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from statistics import median

import pandas as pd

from . import morning
from .analytics import checks as checks_mod
from .analytics import event_study
from .checks import check_symbol
from .store import Store

MAX_TEXT = 2000
MAX_RULES = 8
LEDGER_DAYS = 30
FDR = 0.05  # share of "discoveries" allowed to be false after the correction
NOMINAL = 0.05  # what "passes on its own" means
MIN_CLOSED = 8  # fewer closed theses than this are listed, but never turned into a verdict

RULE_KINDS = {
    "below": "below:PRICE            a close at or below this price",
    "above": "above:PRICE            a close at or above this price (a target reached)",
    "loss": "loss:PERCENT           a close this far under your entry price (needs --entry)",
    "insider-sales": "insider-sales:N        N or more insiders selling on the open market",
    "filing": "filing:WORDS           a filing with these words in its title, e.g. filing:8-K",
}
RULE_HELP = "Tripwires, one per --rule:\n  " + "\n  ".join(RULE_KINDS.values())
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_text(text: str, what: str = "text") -> str:
    """Your own words, trimmed; control characters are refused so nothing odd reaches a terminal."""
    out = (text or "").strip()
    if not out:
        raise ValueError(f"The {what} is empty.")
    if len(out) > MAX_TEXT:
        raise ValueError(f"The {what} is longer than {MAX_TEXT} characters.")
    if _CONTROL.search(out):
        raise ValueError(f"The {what} contains control characters.")
    return out


def _number(text: str, rule: str) -> float:
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise ValueError(f"rule {rule!r}: {text!r} is not a number") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"rule {rule!r}: the value must be a number above zero")
    return value


def parse_rule(text: str, entry_price: float | None = None) -> tuple[str, str, str]:
    """`below:80` -> (kind, parameter, a plain-words label). Raises ValueError with the fix."""
    kind, sep, param = (text or "").strip().partition(":")
    kind, param = kind.strip().lower(), param.strip()
    if not sep or not param:
        raise ValueError(f"rule {text!r}: write it as KIND:VALUE. {RULE_HELP}")
    if kind in ("below", "above"):
        x = _number(param, text)
        word = "below" if kind == "below" else "above"
        return kind, f"{x:g}", f"closes at or {word} {x:g}"
    if kind == "loss":
        x = _number(param, text)
        if x >= 100:
            raise ValueError(f"rule {text!r}: a loss is a percentage under 100")
        if entry_price is None:
            raise ValueError(f"rule {text!r}: a loss is measured from your entry price (--entry)")
        return kind, f"{x:g}", f"closes {x:g}% or more under your entry of {entry_price:g}"
    if kind == "insider-sales":
        try:
            n = int(param)
        except ValueError:
            raise ValueError(f"rule {text!r}: N must be a whole number") from None
        if not 1 <= n <= 20:
            raise ValueError(f"rule {text!r}: N must be between 1 and 20")
        return (
            kind,
            str(n),
            f"{n} or more insiders sold on the open market (plan trades not counted)",
        )
    if kind == "filing":
        words = clean_text(param, "filing words")
        if len(words) > 60:
            raise ValueError(f"rule {text!r}: at most 60 characters")
        return kind, words, f"a filing with '{words}' in its title"
    raise ValueError(f"rule {text!r}: unknown kind {kind!r}. {RULE_HELP}")


def parse_day(text: str, what: str = "date") -> str:
    try:
        return date.fromisoformat((text or "").strip()).isoformat()
    except ValueError:
        raise ValueError(f"The {what} must look like 2027-02-01.") from None


def write_thesis(
    store: Store,
    symbol: str,
    text: str,
    entry_price: float | None = None,
    review_by: str | None = None,
    rules: list[str] | None = None,
    now: datetime | None = None,
) -> int:
    """Validate everything, then store the thesis. Returns its id."""
    sym = check_symbol(symbol)
    body = clean_text(text, "thesis")
    if entry_price is not None and (not math.isfinite(entry_price) or entry_price <= 0):
        raise ValueError("The entry price must be a number above zero.")
    if len(rules or []) > MAX_RULES:
        raise ValueError(f"At most {MAX_RULES} tripwires per thesis.")
    parsed = [parse_rule(r, entry_price) for r in rules or []]
    review = parse_day(review_by, "review date") if review_by else None
    return store.add_thesis(sym, body, entry_price, review, parsed, stamp(now))


def stamp(now: datetime | None) -> str:
    return (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")


# ── what the store says about a thesis, without hindsight ──────────────────────────────────


@dataclass
class RuleState:
    kind: str
    label: str
    fired: bool | None  # None: the store cannot tell (no data collected)
    detail: str = ""
    line: float | None = None  # the price a price rule trips at, when it is one
    last: float | None = None  # the last stored close it was judged against


@dataclass
class ThesisView:
    id: int
    symbol: str
    created: str
    text: str
    status: str
    entry_price: float | None = None
    review_by: str | None = None
    closed: str | None = None
    exit_price: float | None = None
    outcome: str | None = None
    held: bool = False
    age_days: int = 0
    last_day: str | None = None
    fresh: bool = False  # a close dated after the thesis exists, so "since" means something
    start_price: float | None = None
    end_price: float | None = None
    change: float | None = None
    bench_name: str = ""
    bench_change: float | None = None
    rules: list[RuleState] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    overdue: bool = False
    trail: list[float] = field(default_factory=list)  # closes since it was written, for a line

    @property
    def excess(self) -> float | None:
        if self.change is None or self.bench_change is None:
            return None
        return self.change - self.bench_change

    @property
    def tripped(self) -> list[RuleState]:
        return [r for r in self.rules if r.fired]


def _upto(series: pd.Series | None, day: str) -> tuple[str | None, float | None]:
    """The last value on or before `day` (YYYY-MM-DD) and its date."""
    if series is None or not len(series):
        return None, None
    sidx = pd.DatetimeIndex(series.index)
    idx = sidx.tz_localize(None) if sidx.tz is not None else sidx
    part = series[idx <= pd.Timestamp(day)]
    if not len(part):
        return None, None
    return pd.Timestamp(part.index[-1]).strftime("%Y-%m-%d"), float(part.iloc[-1])


def _rule_state(
    store: Store, sym: str, created: str, rule: dict, last: float | None, day
) -> RuleState:
    kind, param, label = rule["kind"], rule["param"], rule["label"]
    since_day = created[:10]
    if kind in ("below", "above"):
        if last is None:
            return RuleState(kind, label, None, "no prices stored yet")
        x = float(param)
        hit = last <= x if kind == "below" else last >= x
        return RuleState(kind, label, hit, f"last close {last:,.2f} on {day}", x, last)
    if kind == "insider-sales":
        if not store.insiders_for(sym, "1970-01-01", 1):
            return RuleState(kind, label, None, f"no insider filings stored for {sym} at all")
        rows = store.insiders_for(sym, since_day, 1000)
        sellers = sorted(
            {
                r["owner"]
                for r in rows
                if r["code"] == "S" and not r["planned"] and (r["filed"] or r["date"]) >= since_day
            }
        )
        n = int(param)
        names = ", ".join(sellers[:4]) + (" and more" if len(sellers) > 4 else "")
        return RuleState(
            kind, label, len(sellers) >= n,
            f"{len(sellers)} since {since_day}" + (f": {names}" if sellers else ""),
        )  # fmt: skip
    if kind == "filing":
        if not store.items_for("filing", sym, "1970-01-01T00:00:00", 1):
            return RuleState(kind, label, None, f"no filings stored for {sym} at all")
        hits = [
            f
            for f in store.items_for("filing", sym, created, 200)
            if param.lower() in (f["title"] or "").lower() and f["published"][:10] >= since_day
        ]
        newest = f"; latest {hits[0]['published'][:10]}: {hits[0]['title']}" if hits else ""
        return RuleState(kind, label, bool(hits), f"{len(hits)} since {since_day}{newest}")
    return RuleState(kind, label, None, "unknown rule kind")


def build_view(store: Store, prof, row: dict, now: datetime) -> ThesisView:
    """One thesis against the local store. Makes no request."""
    sym = row["symbol"]
    created = row["created"]
    close, bench, bench_name = morning.symbol_closes(store, prof, sym, now)
    closed = row["status"] == "closed"
    v = ThesisView(
        id=row["id"], symbol=sym, created=created, text=row["text"], status=row["status"],
        entry_price=row["entry_price"], review_by=row["review_by"], closed=row["closed"],
        exit_price=row["exit_price"], outcome=row["outcome"], notes=row["notes"],
        held=sym in prof.portfolio.positions, bench_name=bench_name,
    )  # fmt: skip
    end_day = (row["closed"] or stamp(now))[:10]
    v.age_days = max(0, (date.fromisoformat(end_day) - date.fromisoformat(created[:10])).days)
    v.last_day, last = _upto(close, end_day)
    v.fresh = bool(v.last_day and v.last_day > created[:10])
    _, first_close = _upto(close, created[:10])
    v.start_price = row["entry_price"] or first_close
    if closed and row["exit_price"]:
        v.end_price = row["exit_price"]  # your own fill
    elif v.fresh:
        v.end_price = last
    if v.start_price and v.end_price:
        v.change = v.end_price / v.start_price - 1
    if close is not None and len(close):
        days = pd.DatetimeIndex(close.index)
        days = days.tz_localize(None) if days.tz is not None else days
        since = close[(days >= pd.Timestamp(created[:10])) & (days <= pd.Timestamp(end_day))]
        v.trail = [float(x) for x in since.dropna().tail(90)]
    if v.fresh and bench is not None and bench_name:
        _, b0 = _upto(bench, created[:10])
        b1_day, b1 = _upto(bench, end_day)
        if b0 and b1 and b1_day and b1_day > created[:10]:
            v.bench_change = b1 / b0 - 1
    if not closed:
        today = stamp(now)[:10]
        v.overdue = bool(row["review_by"] and row["review_by"] < today)
        for rule in row["rules"]:
            if rule["kind"] == "loss":
                if last is None or not row["entry_price"]:
                    v.rules.append(RuleState("loss", rule["label"], None, "no prices stored yet"))
                else:
                    x = float(rule["param"])
                    floor = row["entry_price"] * (1 - x / 100)
                    v.rules.append(
                        RuleState(
                            "loss",
                            rule["label"],
                            last <= floor,
                            f"last close {last:,.2f} on {v.last_day}, line at {floor:,.2f}",
                            floor,
                            last,
                        )  # fmt: skip
                    )
            else:
                v.rules.append(_rule_state(store, sym, created, rule, last, v.last_day))
    return v


def views(store: Store, prof, now: datetime, status: str | None = "open") -> list[ThesisView]:
    return [build_view(store, prof, r, now) for r in store.theses(status=status)]


def thesis_alerts(store: Store, prof, now: datetime) -> list[str]:
    """One line per open thesis that wants a second look: a tripwire fired, or a review is due.
    For the morning picture. Quiet theses produce nothing."""
    out = []
    for v in views(store, prof, now, "open"):
        for r in v.tripped:
            out.append(f"{v.symbol}: tripwire of your thesis #{v.id} fired: {r.label}")
        if v.overdue:
            out.append(f"{v.symbol}: your review of thesis #{v.id} was due on {v.review_by}")
    return out


# ── plain-text rendering (terminal, CLI, MCP) ───────────────────────────────────────────────


def _pct(x: float | None) -> str:
    return f"{x * 100:+.1f}%" if x is not None else "n/a"


def thesis_lines(v: ThesisView, full: bool = True) -> list[str]:
    state = "open" if v.status == "open" else f"closed {(v.closed or '')[:10]}"
    held = "  held" if v.held else ""
    head = f"#{v.id} {v.symbol}  {state}, {v.age_days} days since {v.created[:10]}{held}"
    if v.status == "open" and v.review_by:
        head += f"  review by {v.review_by}" + ("  (OVERDUE)" if v.overdue else "")
    lines = [head, f'    "{v.text}"  (your words)']
    if v.change is not None:
        span = f"{v.start_price:,.2f} -> {v.end_price:,.2f}"
        move = f"    since then {_pct(v.change)} ({span})"
        if v.excess is not None:
            move += (
                f", {v.bench_name} {_pct(v.bench_change)}, "
                f"beyond the benchmark {v.excess * 100:+.1f} points"
            )
        lines.append(move + (f", last close {v.last_day}" if v.status == "open" else ""))
    elif v.last_day and not v.fresh:
        lines.append(
            f"    no close after the thesis was written yet (last stored close {v.last_day}); "
            "run `soberbull collect`"
        )
    else:
        lines.append("    no prices stored for this period (run `soberbull collect`)")
    if v.status == "closed" and v.outcome:
        lines.append(f'    outcome: "{v.outcome}"')
    if v.rules:
        lines.append("    tripwires:")
        for r in v.rules:
            tag = {True: "TRIPPED", False: "quiet  ", None: "unknown"}[r.fired]
            lines.append(f"      {tag}  {r.label}" + (f"  ({r.detail})" if r.detail else ""))
    if full and v.notes:
        lines.append("    notes:")
        lines += [f"      {n['at'][:10]}  {n['text']}" for n in v.notes]
    return lines


def scorecard(closed: list[ThesisView]) -> list[str]:
    """How the closed theses did against their benchmark, with the sample size in front."""
    scored = [v.excess for v in closed if v.excess is not None]
    if not scored:
        return []
    beat = sum(1 for x in scored if x > 0)
    mid = median(scored) * 100
    lines = [
        f"Scorecard: {len(scored)} closed thesis(es) measured against their benchmark, "
        f"{beat} beat it, median {mid:+.1f} points."
    ]
    if len(scored) < MIN_CLOSED:
        lines.append(
            f"  Fewer than {MIN_CLOSED}: that says nothing yet about whether your theses work. "
            "Beating or trailing a benchmark over a few trades is mostly luck."
        )
    return lines


def theses_text(store: Store, prof, now: datetime, which: str = "open") -> str:
    status = None if which == "all" else which
    items = views(store, prof, now, status)
    if not items:
        return (
            'No theses yet. Write one with `soberbull thesis add MU "why I hold it" '
            "--rule below:70` or on the Journal page of the dashboard."
            if which == "open"
            else f"No {which} theses."
        )
    lines: list[str] = []
    for v in items:
        lines += thesis_lines(v, full=False) + [""]
    closed = [v for v in items if v.status == "closed"]
    lines += scorecard(closed)
    lines.append(f"({checks_mod.DISCLAIMER} A tripwire says look again, not sell.)")
    return "\n".join(lines)


def close_thesis(
    store: Store, prof, thesis_id: int, exit_price: float | None, outcome: str, now: datetime
) -> str:
    """Close an open thesis, with your own price (default: the last stored close), and show how
    it did against its benchmark. Returns the text to print."""
    rows = store.theses(thesis_id=thesis_id)
    if not rows:
        raise ValueError(f"No thesis #{thesis_id}.")
    if rows[0]["status"] != "open":
        raise ValueError(f"Thesis #{thesis_id} is already closed.")
    if exit_price is not None and (not math.isfinite(exit_price) or exit_price <= 0):
        raise ValueError("The exit price must be a number above zero.")
    note = clean_text(outcome, "outcome") if outcome.strip() else ""
    if exit_price is None:
        close, _, _ = morning.symbol_closes(store, prof, rows[0]["symbol"], now)
        _, exit_price = _upto(close, stamp(now)[:10])
    store.close_thesis(thesis_id, exit_price, note, stamp(now))
    shown = build_view(store, prof, store.theses(thesis_id=thesis_id)[0], now)
    lines = [f"Thesis #{thesis_id} closed.", *thesis_lines(shown)]
    lines += scorecard(views(store, prof, now, "closed"))
    return "\n".join(lines)


def thesis_text(store: Store, prof, now: datetime, ref: str) -> str:
    """One thesis by id (`3`), or the open theses of a symbol (`MU`)."""
    rows = (
        store.theses(thesis_id=int(ref))
        if ref.isdigit()
        else store.theses(symbol=check_symbol(ref))
    )
    if not rows:
        return f"No thesis for {ref!r}. `thesis` alone lists them all."
    lines: list[str] = []
    for r in rows:
        lines += thesis_lines(build_view(store, prof, r, now)) + [""]
    lines.append(f"({checks_mod.DISCLAIMER} Your words, not ours; tripwires say look again.)")
    return "\n".join(lines)


# ── the ledger of looks ─────────────────────────────────────────────────────────────────────


def bh_adjust(p_values: list[float]) -> list[float]:
    """Benjamini-Hochberg adjusted p-values (q-values), in the order given. The smallest p of m
    is multiplied by m, the next by m/2 and so on, kept in order from the largest down."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    q = [0.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, p_values[i] * m / rank)
        q[i] = running
    return q


@dataclass
class Look:
    symbol: str
    label: str
    horizon: int
    n: int
    mean: float | None
    p: float
    q: float
    at: str

    @property
    def testable(self) -> bool:
        return self.n >= event_study.MIN_EVENTS

    @property
    def passes(self) -> bool:
        return self.testable and self.p <= NOMINAL

    @property
    def survives(self) -> bool:
        return self.testable and self.q <= FDR

    @property
    def name(self) -> str:
        unit = "day" if self.horizon == 1 else "days"
        return f"{self.symbol} after {self.label}, {self.horizon} {unit}"


def ledger(store: Store, now: datetime, days: int = LEDGER_DAYS) -> list[Look]:
    since = (now - timedelta(days=max(1, min(days, 3650)))).astimezone(UTC)
    rows = store.hypotheses_since(since.isoformat(timespec="seconds"))
    q = bh_adjust([r["p_value"] for r in rows])
    return [
        Look(r["symbol"], r["label"], r["horizon"], r["n"], r["mean"], r["p_value"], qv, r["at"])
        for r, qv in zip(rows, q, strict=True)
    ]


def ledger_summary(looks: list[Look], days: int) -> list[str]:
    if not looks:
        return [
            f"Ledger of looks, last {days} days: empty. Every study you run (`soberbull study`, "
            "the symbol page, an assistant over MCP) is counted here."
        ]
    m = len(looks)
    passing = [x for x in looks if x.passes]
    survivors = [x for x in looks if x.survives]
    chance = NOMINAL * m
    lines = [
        f"Ledger of looks, last {days} days: {m} looks taken (a study at two horizons is two).",
        f"  {len(passing)} pass on their own (p <= {NOMINAL}, at least {event_study.MIN_EVENTS} "
        f"events); chance alone gives about {chance:.1f} of {m}.",
        f"  After counting every look (Benjamini-Hochberg, {FDR:.0%} false discoveries): "
        f"{len(survivors)} survive.",
    ]
    for x in survivors:
        mean = f"{x.mean * 100:+.2f}%" if x.mean is not None else "n/a"
        lines.append(
            f"    survives: {x.name}: average {mean}, {x.n} events, p {x.p:.3f}, adjusted {x.q:.3f}"
        )
    for x in passing:
        if not x.survives:
            lines.append(
                f"    did not survive: {x.name}: p {x.p:.3f}, adjusted {x.q:.3f} "
                f"(the others looked at make it ordinary)"
            )
    return lines


def ledger_text(store: Store, now: datetime, days: int = LEDGER_DAYS) -> str:
    looks = ledger(store, now, days)
    lines = ledger_summary(looks, days)
    if looks:
        lines += ["", f"  {'look':<52}{'events':>7}{'p':>8}{'adjusted':>10}"]
        for x in sorted(looks, key=lambda x: x.p):
            tag = "" if x.testable else "  (too few events)"
            lines.append(f"  {x.name:<52}{x.n:>7}{x.p:>8.3f}{x.q:>10.3f}{tag}")
    guess = [
        v
        for v in store.scan_variants_since(
            (now - timedelta(days=days)).astimezone(UTC).isoformat(timespec="seconds")
        )
        if v["exploratory"]
    ]
    if guess:
        lines += [
            "",
            f"  Exploratory variants of insider-scan filters run in this period: {len(guess)}. "
            "Each is another way to find something.",
        ]
    lines += [
        "",
        "Reading: the more you look, the more passes are luck. A look is a question (symbol, "
        "kind of event, filter) with its data; asking it again with the same data counts once, "
        "a new filter or new data counts again. Checks on the brief are not counted here: they "
        f"carry their own chance rate. {checks_mod.DISCLAIMER}",
    ]
    return "\n".join(lines)


def record_study(
    store: Store,
    sym: str,
    what: str,
    match: str | None,
    label: str,
    result: event_study.EventStudy,
    data_through: str,
    now: datetime,
) -> None:
    """Put one study into the ledger (one entry per horizon)."""
    key = f"study:{sym.upper()}:{what}:{(match or '').lower()}"
    store.log_hypotheses(
        [
            {
                "key": key, "symbol": sym, "label": label, "horizon": h.horizon, "n": h.n,
                "mean": h.mean, "p_value": h.p_value, "data_through": data_through,
            }
            for h in result.horizons
        ],
        stamp(now),
    )  # fmt: skip


def study_ledger_note(store: Store, sym: str, label: str, now: datetime) -> str:
    """One line for the end of a study: how many looks the ledger holds and what that means for
    this result."""
    looks = ledger(store, now)
    mine = [x for x in looks if x.symbol == sym.upper() and x.label == label]
    if not looks or not mine:
        return ""
    best = min(mine, key=lambda x: x.p)
    return (
        f"Ledger: {len(looks)} looks in the last {LEDGER_DAYS} days, so about "
        f"{NOMINAL * len(looks):.1f} would pass by chance alone. This study, counted with all of "
        f"them: smallest p {best.p:.3f}, adjusted {best.q:.3f}"
        + (" (survives)." if best.survives else ".")
        + " `soberbull ledger` lists them."
    )
