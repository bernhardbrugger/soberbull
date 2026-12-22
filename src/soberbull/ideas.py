"""Ideas: names you do not follow yet, measured by seven fixed checks instead of by their last jump.

A list of the biggest movers shows what already happened. This list starts from the other end:
where directors and officers put their own money on the open market (the stored market-wide Form 4
scan), then asks seven yes-or-no questions about each name. Every question counts the same, every
answer is shown, and an answer that is not known counts as not known, never as a yes. The number
of checks passed is a reading order, not a probability.

Whether such a list is any good is an open question, so it is measured: each name is noted on the
day it first appears with a price, and 20 trading days after the next close it is compared with
its benchmark. Everything here reads the store and makes no request."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from statistics import median

import pandas as pd

from . import commands
from . import profile as profile_mod
from . import scan as scan_mod
from .readable import signed
from .store import Store

WINDOW_DAYS = 30  # how far back a purchase may have been reported
MIN_TOTAL = 50_000  # dollars; smaller purchases are often symbolic
LIST = 12  # names on the list, and the most prices asked for per collection
MAX_GAP = 0.05  # how much dearer than what insiders paid still passes
MIN_TRADED = 1_000_000  # dollars a day, the middle of the last 20 days
MAX_CORR = 0.5  # below this it moves differently from your portfolio
CORR_DAYS, MIN_CORR_DAYS = 120, 40
CROWD_RANK, BOARD_DAYS = 15, 3
STALE_DAYS = 7  # an older last price answers nothing about today
HORIZON = 20  # trading days until an idea is compared with its benchmark
RECORD_DAYS = 730  # how far back the record goes
LOST_DAYS = 60  # calendar days after which a missing price stays missing
RELIST_DAYS = 60  # a name that comes back later than this is a new idea
STRONG = 5
JUMP = 0.10  # "had already jumped": this much in the five days before it was listed
ENOUGH = 20  # below this many results nothing is said about the list
CHART_DAYS = 120
FALLBACK_BENCHMARK = "SPY"
OUTSIDERS = {"10% owner", "Other insider", ""}  # funds and relatives, not people who run it
BOARD_NAMES = {"apewisdom": "Reddit mentions (ApeWisdom)", "reddit-board": "Reddit board"}
BOARDS = tuple(BOARD_NAMES)  # stock chatter; coin boards say nothing about shares

RULES = (  # (id, the question, why it is asked); fixed in code, all worth the same
    ("several", "More than one insider bought",
     "Two people deciding to buy is rarer than one."),
    ("boss", "The CEO or CFO bought",
     "They know the numbers best. Read from the title in the filing."),
    ("nosale", "No insider sold",
     "Sales outside a fixed plan in the same 30 days would tell a mixed story."),
    ("price", "Not dearer than what insiders paid",
     f"The last close is at most {MAX_GAP:.0%} above their average price: you are not late."),
    ("liquid", "Traded enough",
     f"At least ${MIN_TRADED / 1e6:.0f} million changes hands on a usual day, so you can get out "
     "again."),
    ("quiet", "Not a crowd favourite",
     f"Not among the {CROWD_RANK} most discussed names on the stored chatter board."),
    ("different", "Moves differently from your portfolio",
     f"Its daily moves follow yours only loosely (correlation below {MAX_CORR}), so it adds "
     "something you do not have."),
)  # fmt: skip
NOTE = (
    "The checks give a reading order, not a probability: nobody knows what a price will do next. "
    "Insider purchases are public and many people watch them."
)


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    ok: bool | None  # None: not known
    text: str


@dataclass
class Idea:
    symbol: str
    name: str
    people: int
    total: float  # dollars the insiders spent
    paid: float | None  # their average price per share
    first_filed: str
    last_filed: str
    bought: list[str] = field(default_factory=list)  # the days they bought
    url: str = ""
    checks: list[Check] = field(default_factory=list)
    price: float | None = None
    price_day: str = ""
    gap: float | None = None  # the last close against what insiders paid (a fraction)
    ret5: float | None = None
    closes: pd.Series | None = None
    listed: str = ""  # the day it was first noted

    @property
    def passed(self) -> int:
        return sum(1 for c in self.checks if c.ok)

    @property
    def unknown(self) -> int:
        return sum(1 for c in self.checks if c.ok is None)


@dataclass(frozen=True)
class Result:
    symbol: str
    day: str
    passed: int
    jumped: bool
    excess: float  # its return minus the benchmark's over the same days


@dataclass
class Track:
    results: list[Result] = field(default_factory=list)
    waiting: int = 0
    lost: int = 0  # no price any more, so it cannot be judged (it may well have gone badly)
    next_day: str = ""  # about when the next result is due


@dataclass
class Ideas:
    found: list[Idea] = field(default_factory=list)
    companies: int = 0  # with a purchase large enough, before the list was cut
    listed: int = 0  # Form 4 reports filed in the window that are known
    read: int = 0
    track: Track = field(default_factory=Track)


# ── who bought ────────────────────────────────────────────────────────────────────────────────


def _insider(line: dict) -> bool:
    return (line["role"] or "") not in OUTSIDERS


def _purchases(store: Store, prof: profile_mod.Profile, now: datetime) -> list[Idea]:
    """The companies whose own people bought, with the checks that need no price."""
    from . import collector

    followed = set(collector.watched(prof))
    since = (now.date() - timedelta(days=WINDOW_DAYS)).isoformat()
    buys: dict[str, list[dict]] = {}
    sellers: dict[str, set[str]] = {}
    for ln in store.scan_trades_since(since):
        if ln["symbol"] in followed or ln["planned"] or not _insider(ln):
            continue
        if ln["code"] == "P" and ln["acquired"]:
            rows = buys.setdefault(ln["symbol"], [])
            # one trade reported by two people (a couple, a joint account) is one decision
            same = (ln["date"], ln["shares"], ln["price"])
            if not any(same == (r["date"], r["shares"], r["price"]) for r in rows):
                rows.append(ln)
        elif ln["code"] == "S" and not ln["acquired"]:
            sellers.setdefault(ln["symbol"], set()).add(ln["owner"])
    out = []
    for sym, rows in buys.items():
        priced = [r for r in rows if r["value"] and r["shares"]]
        total = sum(r["value"] for r in priced)
        if total < MIN_TOTAL:
            continue
        people = {r["owner"] for r in rows}
        bosses = sorted({r["owner"] for r in rows if scan_mod.is_officer(r["role"])})
        sold = len(sellers.get(sym, ()))
        idea = Idea(
            sym, rows[0]["issuer"] or sym, len(people), total,
            total / sum(r["shares"] for r in priced),
            min(r["filed"] for r in rows), max(r["filed"] for r in rows),
            sorted({r["date"] for r in rows}), rows[0]["url"] or "",
        )  # fmt: skip
        idea.checks = [
            _check("several", len(people) > 1, f"{len(people)} bought"),
            _check("boss", bool(bosses), ", ".join(bosses[:2]) or "other directors or officers"),
            _check("nosale", not sold, f"{sold} sold outside a plan" if sold else "none reported"),
        ]
        out.append(idea)
    return sorted(out, key=lambda i: (-i.passed, -i.people, -i.total))


def _check(rule: str, ok: bool | None, text: str) -> Check:
    return Check(rule, next(label for rid, label, _ in RULES if rid == rule), ok, text)


# ── the checks that need prices, a board or your portfolio ────────────────────────────────────


def _closes(store: Store, provider: str, sym: str, now: datetime) -> pd.DataFrame:
    bars = store.bars_as_of(provider, sym)
    return bars[pd.DatetimeIndex(bars.index).date < now.date()]


def _price_checks(idea: Idea, bars: pd.DataFrame, now: datetime) -> list[Check]:
    close = bars["close"].dropna()
    if len(close) < 2:
        why = "no price stored yet"
        return [_check("price", None, why), _check("liquid", None, why)]
    idea.closes = close.tail(CHART_DAYS)
    last = pd.Timestamp(close.index[-1]).date()
    if (now.date() - last).days > STALE_DAYS:
        why = f"its last price is from {last}"
        return [_check("price", None, why), _check("liquid", None, why)]
    idea.price, idea.price_day = float(close.iloc[-1]), last.isoformat()
    if len(close) > 5:
        idea.ret5 = float(close.iloc[-1] / close.iloc[-6] - 1)
    gap = idea.price / idea.paid - 1 if idea.paid else None
    if gap is None or not -0.67 < gap < 2:  # a split or another share class, not a move
        price = _check("price", None, "the filed price does not fit the market price")
    else:
        idea.gap = gap
        price = _check(
            "price", round(gap, 3) <= MAX_GAP,
            f"{signed(gap * 100, 1)}% against their average of {idea.paid:,.2f}",
        )  # fmt: skip
    traded = float((bars["close"] * bars["volume"]).dropna().tail(20).median())
    if not traded > 0:
        return [price, _check("liquid", None, "no volume stored")]
    return [price, _check("liquid", traded >= MIN_TRADED, f"about ${_short(traded)} a day")]


def _short(value: float) -> str:
    for size, unit in ((1e9, "billion"), (1e6, "million"), (1e3, "thousand")):
        if value >= size:
            return f"{value / size:,.1f} {unit}"
    return f"{value:,.0f}"


def _board(store: Store, now: datetime) -> dict[str, int] | None:
    """Rank by symbol on the newest fresh chatter board, or None when there is none."""
    for source in BOARDS:
        board = store.attention_latest(source, 100)
        if board and (now.date() - date.fromisoformat(board["day"][:10])).days <= BOARD_DAYS:
            rows = enumerate(board["rows"], 1)
            return {r["symbol"]: r["rank"] or place for place, r in rows}
    return None


def _quiet(sym: str, board: dict[str, int] | None) -> Check:
    if board is None:
        return _check("quiet", None, "no fresh chatter board stored")
    rank = board.get(sym)
    if rank is None:
        return _check("quiet", True, "not on the board")
    return _check("quiet", rank > CROWD_RANK, f"rank {rank} on the board")


def _different(idea: Idea, mine: pd.Series | None) -> Check:
    if mine is None or len(mine) < MIN_CORR_DAYS:
        return _check("different", None, "no portfolio with enough prices stored")
    if idea.closes is None:
        return _check("different", None, "no price stored yet")
    both = pd.concat([idea.closes.pct_change(), mine.pct_change()], axis=1, sort=True).dropna()
    both = both.tail(CORR_DAYS)
    if len(both) < MIN_CORR_DAYS:
        return _check("different", None, f"only {len(both)} days in common")
    if not both.std().min() > 0:
        return _check("different", None, "one of the two prices did not move")
    corr = float(both.iloc[:, 0].corr(both.iloc[:, 1]))
    return _check("different", corr < MAX_CORR, f"correlation {signed(corr, 2)}")


# ── keeping score ─────────────────────────────────────────────────────────────────────────────


def benchmark(prof: profile_mod.Profile, sym: str) -> str:
    """What an idea is compared with: your default benchmark, else the US market."""
    return profile_mod.resolve(prof, sym).benchmark or FALLBACK_BENCHMARK


def _track(store: Store, now: datetime) -> Track:
    track = Track()
    due = []
    benches: dict[tuple[str, str], pd.Series] = {}
    for row in store.idea_log((now.date() - timedelta(days=RECORD_DAYS)).isoformat()):
        stock = _closes(store, row["provider"], row["symbol"], now)["close"].dropna()
        key = (row["provider"], row["bench"])
        if key not in benches:
            benches[key] = _closes(store, *key, now)["close"].dropna()
        bench = benches[key]
        # the first close after the day it was listed: a price a reader could still have had
        after = stock[stock.index > pd.Timestamp(row["day"])]
        if len(after) > HORIZON:
            start, end = after.index[0], after.index[HORIZON]
            if start in bench.index and end in bench.index:
                excess = after.iloc[HORIZON] / after.iloc[0] - bench[end] / bench[start]
                jumped = row["ret5"] is not None and row["ret5"] >= JUMP
                track.results.append(
                    Result(row["symbol"], row["day"], row["passed"], jumped, float(excess))
                )
                continue
        listed = date.fromisoformat(row["day"])
        if (now.date() - listed).days > LOST_DAYS:
            track.lost += 1
        else:
            track.waiting += 1
            due.append(max(listed + timedelta(days=HORIZON * 7 // 5 + 2), now.date()))
    track.next_day = min(due).isoformat() if due else ""
    return track


def remember(store: Store, prof: profile_mod.Profile, now: datetime | None = None) -> int:
    """Note the names that are on the list for the first time (with a price, so that they can be
    judged later). Returns how many were new. A note is never changed afterwards."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    fresh = 0
    for i in build(store, prof, now, record=False).found:
        if i.price is None or i.listed:
            continue
        provider = profile_mod.resolve(prof, i.symbol).provider
        store.idea_note(
            i.symbol, now.date().isoformat(), provider, benchmark(prof, i.symbol),
            i.passed, i.ret5,
        )  # fmt: skip
        fresh += 1
    return fresh


def prices_wanted(
    store: Store, prof: profile_mod.Profile, now: datetime | None = None
) -> list[tuple[str, str]]:
    """(provider, symbol) of the prices the list needs: its benchmark, the names on it, and noted
    ideas whose 20 days are not over."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    out = []
    for i in _purchases(store, prof, now)[:LIST]:
        provider = profile_mod.resolve(prof, i.symbol).provider
        out += [(provider, benchmark(prof, i.symbol)), (provider, i.symbol)]
    for row in store.idea_log((now.date() - timedelta(days=LOST_DAYS)).isoformat()):
        stock = store.bars_as_of(row["provider"], row["symbol"])
        if int((stock.index > pd.Timestamp(row["day"])).sum()) <= HORIZON:
            out += [(row["provider"], row["bench"]), (row["provider"], row["symbol"])]
    return list(dict.fromkeys(out))


# ── all of it ─────────────────────────────────────────────────────────────────────────────────


def build(
    store: Store,
    prof: profile_mod.Profile,
    now: datetime | None = None,
    view=None,
    record: bool = True,
) -> Ideas:
    """The list with its checks and its record. `view` is the valued portfolio when the caller
    has it already; `record` is off where only the list is shown."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    all_found = _purchases(store, prof, now)
    since = (now.date() - timedelta(days=WINDOW_DAYS)).isoformat()
    cov = store.scan_coverage(since)
    out = Ideas(all_found[:LIST], len(all_found), cov["listed"], cov["read"])
    if record:
        out.track = _track(store, now)
    if view is None and out.found and prof.portfolio.positions:
        view, _ = commands.portfolio_state(store, prof, now)
    mine = view.history if view is not None else None
    board = _board(store, now)
    relist = (now.date() - timedelta(days=RELIST_DAYS)).isoformat()
    noted = {r["symbol"]: r["day"] for r in store.idea_log(relist)}
    for i in out.found:
        provider = profile_mod.resolve(prof, i.symbol).provider
        i.checks += _price_checks(i, _closes(store, provider, i.symbol, now), now)
        i.checks += [_quiet(i.symbol, board), _different(i, mine)]
        i.listed = noted.get(i.symbol, "")
    out.found.sort(key=lambda i: (-i.passed, i.unknown, -i.people, -i.total))
    return out


# ── words ─────────────────────────────────────────────────────────────────────────────────────


def _day(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.day} {day:%b}"


def bought_words(i: Idea) -> str:
    who = f"{i.people} insider{'s' if i.people != 1 else ''}"
    first, last = _day(i.first_filed), _day(i.last_filed)
    filed = last if first == last else f"{first} to {last}"
    return f"{who} bought for ${i.total:,.0f}, reported {filed}"


def score_words(i: Idea) -> str:
    text = f"{i.passed} of {len(i.checks)} checks"
    return f"{text}, {i.unknown} not known" if i.unknown else text


def coverage_words(d: Ideas) -> str:
    if not d.listed:
        return "No insider report has been read yet."
    text = f"{d.read:,} of {d.listed:,} insider reports of the last {WINDOW_DAYS} days read"
    if d.read < d.listed:
        text += ", so names can be missing"
    return text + "."


def groups(track: Track) -> list[tuple[str, int, int, float]]:
    """(who, how many, how many beat their benchmark, the middle difference) for the record."""
    parts = (
        ("All ideas", track.results),
        (f"{STRONG} or more checks passed", [r for r in track.results if r.passed >= STRONG]),
        (f"Fewer than {STRONG}", [r for r in track.results if r.passed < STRONG]),
        (f"Had already jumped {JUMP:.0%} or more", [r for r in track.results if r.jumped]),
    )
    return [
        (name, len(rows), sum(1 for r in rows if r.excess > 0), median(r.excess for r in rows))
        for name, rows in parts
        if rows
    ]


def track_words(track: Track) -> str:
    """What the record says so far, and what it cannot say yet."""
    n = len(track.results)
    waiting = f"{track.waiting} still inside their {HORIZON} trading days" if track.waiting else ""
    lost = (
        f"{track.lost} cannot be judged because their prices are missing, which can hide bad ones"
        if track.lost
        else ""
    )
    if not n:
        due = f", the first is due around {track.next_day}" if track.next_day else ""
        rest = f" ({waiting}{due})" if waiting else ""
        text = f"No idea has been judged yet{rest}. Until then nobody knows whether this list helps"
        return f"{text}; {lost}." if lost else f"{text}."
    beat = sum(1 for r in track.results if r.excess > 0)
    text = f"{beat} of {n} did better than their benchmark over {HORIZON} trading days"
    if n < ENOUGH:
        text += f"; fewer than {ENOUGH} results say nothing yet"
    else:
        text += "; a coin would give about half"
    return "; ".join(x for x in (text, waiting, lost) if x) + "."


def empty_words(d: Ideas) -> str:
    """Why the list is empty, or "" when it is not."""
    if d.found:
        return ""
    if not d.listed:
        return (
            "This list starts from the insider reports of the whole US market, and none has been "
            "read yet."
        )
    return (
        f"No company you do not follow had insider purchases of ${MIN_TOTAL:,.0f} or more in the "
        f"reports read so far."
    )


def lines(i: Idea, full: bool = False) -> list[str]:
    out = [f"{i.symbol} ({i.name}): {score_words(i)}. {bought_words(i)}."]
    if full:
        mark = {True: "+", False: "-", None: "?"}
        out += [f"  {mark[c.ok]} {c.label}: {c.text}" for c in i.checks]
    return out


def text(d: Ideas) -> str:
    """The list as plain text, for the terminal and the MCP server."""
    out = ["Ideas: names you do not follow, by seven fixed checks", coverage_words(d)]
    if not d.found:
        out += ["", empty_words(d)]
        if not d.listed:
            out.append("Run `soberbull scan sync`, or set scan = true under [collect].")
    for i in d.found:
        out += ["", *lines(i, True)]
    if d.companies > len(d.found):
        out += ["", f"The first {len(d.found)} of {d.companies} companies with such purchases."]
    out += ["", "How past ideas did", f"  {track_words(d.track)}"]
    out += [
        f"  {name}: {beat} of {n} beat their benchmark, middle difference "
        f"{signed(mid * 100, 1)} points"
        for name, n, beat, mid in groups(d.track)
    ]
    return "\n".join([*out, "", NOTE, "A description of the past, not advice."])
