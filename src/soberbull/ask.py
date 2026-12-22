"""Ask your desk: a question in plain words, answered from what is already stored.

No AI and no request: a short list of rules reads the question, picks one of four answers
(one of your symbols, what changed, what is coming up, your portfolio) and builds it from the
same pieces as the overview and the brief. The answer names where it comes from and what it does
not know. A question the rules do not understand gets a list of what can be asked, never a guess.
Everything describes the past or names a date; nothing here is a forecast or a signal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pandas as pd

from . import ask_window, collector, commands, glance, journal, morning, readable, search
from .analytics import portfolio as portfolio_mod
from .ask_window import Window
from .readable import signed
from .store import Store

MAX_QUESTION = 200
QUESTION_WORDS = {
    "what", "why", "how", "which", "who", "when", "show", "tell", "did", "does", "is", "are",
    "any", "anything", "give", "has", "have",
}  # fmt: skip
NOT_A_TICKER = {  # words of a question that are also tickers: only an upper-case ticker counts
    "all", "now", "new", "for", "are", "can", "the", "has", "any", "one", "out", "run", "see",
    "big", "low", "end", "own", "fun", "how", "may", "tell", "next", "good", "real", "full",
}  # fmt: skip
TOPIC_WORDS = {
    "insiders": {"insider", "insiders", "ceo", "cfo", "executives", "officers", "directors"},
    "filings": {"filing", "filings", "sec", "8-k", "10-k", "10-q"},
    "news": {"news", "headlines", "headline"},
    "portfolio": {"portfolio", "positions", "position", "holdings", "holding", "invested", "owned"},
    "ahead": {
        "coming", "ahead", "upcoming", "next", "earnings", "reviews", "review", "due", "calendar",
        "soon", "scheduled",
    },
    "changed": {
        "changed", "change", "new", "happened", "happening", "moved", "attention",
        "look", "today", "yesterday", "matters", "anything", "overnight", "missed",
    },
}  # fmt: skip
MOVE_WORDS = {"why", "moved", "move", "fell", "dropped", "rose", "jumped", "drop", "fall", "up"}
EXAMPLES = (
    "What changed since yesterday?",
    "What is coming up?",
    "How is my portfolio?",
    "How is MU doing?",
    "How did MU do since Monday?",
    "Did insiders buy anything in the last 30 days?",
    "Any filings for MU this week?",
    "What are the headlines for MU?",
)  # MU is for show: the page swaps in one of your own symbols
SHOW_MAX = 6  # lines of headlines, filings or moves in one answer
WHAT_I_KNOW = (
    "I read the stored data only (no request, no AI). I can answer: what changed on your "
    "watchlist, what is coming up, how your portfolio did, how one of your own symbols did "
    "(also since a day or over the last days), what insiders did and which headlines and "
    "filings were stored. For anything else, ask the Assistant, which may use an AI provider "
    "you set up."
)


@dataclass
class Answer:
    topic: str  # symbol, changed, ahead, portfolio, insiders, news, filings or unknown
    title: str
    lines: list[str] = field(default_factory=list)
    source: str = ""
    links: list[tuple[str, str]] = field(default_factory=list)
    symbol: str = ""

    def render(self) -> str:
        out = [self.title, ""] + [f"- {x}" for x in self.lines]
        if self.source:
            out += ["", f"From: {self.source}"]
        out += ["", "A description of the past from stored data, not a forecast or advice."]
        return "\n".join(out)


def words(text: str) -> list[str]:
    return [w.strip(".-") for w in re.findall(r"[A-Za-z][A-Za-z.\-]*", text)]


def looks_like_question(text: str) -> bool:
    """A question, not a company name: it ends in a question mark, opens with a question word or
    is at least four words long. "MU" and "Deutsche Bank" stay stock searches."""
    found = [w.lower() for w in words(text)]
    if not found:
        return False
    return "?" in text or found[0] in QUESTION_WORDS or len(found) >= 4


def named_symbol(text: str, own: set[str]) -> str:
    """Which of your symbols the question names. A ticker typed in capitals counts; a lower-case
    one only from three letters on and when it is not an ordinary word. One-letter tickers are
    not recognised in a sentence ("A" and "I" are words): find those with the stock search."""
    for w in words(text):
        up = w.upper()
        if len(w) < 2 or up not in own:
            continue
        if w == up or (len(w) >= 3 and w.lower() not in NOT_A_TICKER):
            return up
    return ""


def topic_of(text: str) -> str:
    found = {w.lower() for w in words(text)}
    for topic in ("insiders", "filings", "news", "portfolio", "ahead", "changed"):
        if found & TOPIC_WORDS[topic]:
            return topic
    return ""


def _when(digest) -> str:
    return f"collected {digest.generated[:16].replace('T', ' ')} UTC, read without a new request"


def _symbol(digest, g_by: dict, sym: str, text: str) -> Answer:
    row = next((r for r in digest.rows if r["symbol"] == sym), None)
    ans = Answer("symbol", sym, symbol=sym, source=f"stored prices, {_when(digest)}")
    ans.links = [(f"Open {sym}", f"/s/{sym}")]
    if row is None:
        ans.lines.append(
            f"No stored prices for {sym} yet, so there is nothing to say. "
            "Run a collection (Refresh data), then ask again."
        )
        return ans
    five = f", over 5 days {signed(row['ret5'] * 100, 1)}%" if row["ret5"] is not None else ""
    ans.lines.append(
        f"{sym} closed at {row['close']:.2f} on {row['day']}: {signed(row['ret1'] * 100, 1)}% "
        f"on the day{five}."
    )
    g = g_by.get(sym)
    if g and g.reasons:
        verdict = "Needs a look" if g.status == "look" else "Worth a glance"
        ans.lines.append(f"{verdict}: {'; '.join(g.reasons)}.")
    else:
        ans.lines.append(
            "Nothing unusual in what is stored (checks, filings, insiders, tripwires)."
        )
    moved = {w.lower() for w in words(text)} & MOVE_WORDS
    if (g and g.why) or moved:
        ans.links.append(("Why did it move?", f"/explore?symbol={sym}&run=1#result"))
    return ans


def _changed(digest, glances: list) -> Answer:
    ans = Answer("changed", "What changed", source=f"the morning digest, {_when(digest)}")
    ans.links = [("Brief", "/brief"), ("Overview", "/")]
    if not glances:
        ans.lines.append("No symbols with stored prices yet. Add one and run a collection.")
        return ans
    ans.lines.append(glance.sentence(glances))
    for g in glances:
        if g.status == "fine":
            continue
        word = "LOOK" if g.status == "look" else "glance"
        move = f" {signed(g.ret1 * 100, 1)}%" if g.ret1 is not None else ""
        ans.lines.append(f"{word} {g.symbol}{move}: {'; '.join(g.reasons)}")
    return ans


def _ahead(store: Store, prof, now: datetime, schedule) -> Answer:
    views = journal.views(store, prof, now, "open")
    found = glance.coming_up(store, prof, views, now, schedule)
    ans = Answer(
        "ahead",
        "Coming up",
        source="your thesis review dates, earlier company reports and your schedule",
    )
    ans.links = [("Journal", "/journal"), ("Overview", "/")]
    today = now.date()
    for a in found:
        est = " (estimated from earlier reports, not an announcement)" if a.estimated else ""
        ans.lines.append(f"{glance.when_words(a.when, today)}: {a.text}{est}")
    if not found:
        ans.lines.append(
            f"Nothing dated in the next {glance.LOOKAHEAD_DAYS} days: no thesis review date is "
            "due and no earlier company reports allow an estimate."
        )
    return ans


def _portfolio(store: Store, prof, now: datetime) -> Answer:
    ans = Answer("portfolio", "Your portfolio", source="your positions and the stored prices")
    ans.links = [("Portfolio", "/portfolio")]
    if not prof.portfolio.positions:
        ans.lines.append("No positions in your profile yet: add one on the Portfolio page.")
        return ans
    view, _ = commands.portfolio_state(store, prof, now)
    if not view.holdings:
        ans.lines.append("No prices stored yet for your positions. Run a collection first.")
        return ans
    cur = prof.portfolio.currency
    ans.lines.append(f"On {view.day} it was worth {view.total:,.0f} {cur}.")
    ans.lines += portfolio_mod.summary_lines(view, cur)[:3]
    return ans


def _closes(store: Store, prof, sym: str, now: datetime):
    close, _, _ = morning.symbol_closes(store, prof, sym, now)
    return close


def _over_window(store: Store, prof, sym: str, win: Window, now: datetime) -> Answer:
    ans = Answer("symbol", sym, symbol=sym, source=f"stored closing prices, over {win.label}")
    ans.links = [(f"Open {sym}", f"/s/{sym}")]
    close = _closes(store, prof, sym, now)
    if close is None:
        ans.lines.append(f"No stored prices for {sym} yet. Run a collection (Refresh data).")
        return ans
    mv = ask_window.move_over(close, win.since)
    if mv is None:
        first = pd.Timestamp(close.index[0]).date()
        ans.lines.append(
            f"The stored history of {sym} starts on {first}, after the start of {win.label}, "
            "so there is no honest move to show for that span."
        )
        return ans
    ans.lines.append(
        f"{sym} went from {mv.base:.2f} ({mv.base_day}) to {mv.last:.2f} ({mv.last_day}): "
        f"{signed(mv.change * 100, 1)}% over {win.label}."
    )
    return ans


def _moves(store: Store, prof, win: Window, now: datetime) -> Answer:
    ans = Answer("changed", "What moved", source=f"stored closing prices, over {win.label}")
    ans.links = [("Overview", "/"), ("Portfolio", "/portfolio")]
    found = []
    for sym in collector.watched(prof):
        close = _closes(store, prof, sym, now)
        mv = ask_window.move_over(close, win.since) if close is not None else None
        if mv is not None:
            found.append((sym, mv))
    if not found:
        ans.lines.append(
            f"No symbol has stored prices reaching back to the start of {win.label}. "
            "Run a collection, or ask over a shorter span."
        )
        return ans
    found.sort(key=lambda x: -abs(x[1].change))
    ans.lines.append(f"Moves of your watchlist over {win.label}, the biggest first.")
    ans.lines += [
        f"{sym} {signed(mv.change * 100, 1)}% ({mv.base:.2f} to {mv.last:.2f})"
        for sym, mv in found[:SHOW_MAX]
    ]
    if len(found) > SHOW_MAX:
        ans.lines.append(f"and {len(found) - SHOW_MAX} more.")
    return ans


def _names(syms: list[str]) -> str:
    return ", ".join(syms[:4]) + (f" and {len(syms) - 4} more" if len(syms) > 4 else "")


def _insiders(store: Store, prof, syms: list[str], win: Window | None, now: datetime) -> Answer:
    days = win.days if win else morning.INSIDER_DAYS
    span = win.label if win else f"the last {days} days"
    ans = Answer("insiders", "Insiders", source=f"stored insider reports (Form 4), over {span}")
    ans.links = [("Insider scan", "/scan")]
    for sym in syms:
        found, _ = morning.insider_summary(store, sym, now, days)
        ans.lines += [f"{sym}: {line}" for line in found]
    if not ans.lines:
        ans.lines.append(
            f"No open-market insider trades stored for {_names(syms)} over {span}. Only what a "
            "collection of insider reports has stored is known; awards, tax withholding and "
            "exercises are routine and left out."
        )
    return ans


def _headlines(
    store: Store, prof, syms: list[str], win: Window | None, now: datetime, kind: str
) -> Answer:
    win = win or Window(7, "the last 7 days", now.date() - timedelta(days=7))
    word = "Filings" if kind == "filing" else "Headlines"
    ans = Answer(
        "filings" if kind == "filing" else "news",
        word,
        source=f"stored {'SEC filings' if kind == 'filing' else 'news'}, over {win.label}",
    )
    ans.links = [("Brief", "/brief")]
    found = []
    for sym in syms:
        found += [(sym, i) for i in store.items_for(kind, sym, win.since.isoformat(), 3)]
    found.sort(key=lambda x: x[1]["published"], reverse=True)
    for sym, item in found[:SHOW_MAX]:
        when = item["published"][:10]
        if kind == "filing":
            note = readable.classify_filing(item["title"])
            form = f"{note.form}: " if note.form else ""
            ans.lines.append(f"{sym} {when}: {form}{note.plain}")
        else:
            ans.lines.append(f"{sym} {when} {item['publisher'] or item['source']}: {item['title']}")
    if len(found) > SHOW_MAX:
        ans.lines.append(f"and {len(found) - SHOW_MAX} more.")
    if not found:
        ans.lines.append(
            f"No {word.lower()} stored for {_names(syms)} over {win.label}. "
            "Run a collection, or ask over a longer span."
        )
    elif kind == "news":
        ans.lines.append("Headlines are third-party text, shown as data, not as a cause.")
    return ans


def unknown(own: list[str]) -> Answer:
    ans = Answer("unknown", "I did not understand that as a question I can answer")
    ans.lines = [WHAT_I_KNOW]
    ans.lines += [f"Try: {q}" for q in examples(own)]
    ans.links = [("Ask the Assistant", "/assistant"), ("Find a stock", "/search")]
    return ans


def examples(own: list[str]) -> list[str]:
    first = own[0] if own else "MU"
    return [q.replace("MU", first) for q in EXAMPLES]


def answer(
    store: Store | None,
    prof,
    question: str,
    now: datetime | None = None,
    schedule=None,
) -> Answer:
    """The answer to one question. Never invents: no match gives the list of what can be asked."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    text = " ".join(question.split())[:MAX_QUESTION]
    own = search.mine(prof)
    sym = named_symbol(text, set(own))
    topic = topic_of(text)
    if sym and topic not in ("insiders", "news", "filings"):
        topic = "symbol"
    if not topic:
        return unknown(list(own))
    if store is None:
        return Answer(
            topic, "Nothing collected yet", ["Run a collection first (Refresh data)."],
            links=[("Runs", "/runs")],
        )  # fmt: skip
    win = ask_window.window_of(text, now.date())
    scope = [sym] if sym else collector.watched(prof)
    if topic == "portfolio":
        return _portfolio(store, prof, now)
    if topic == "ahead":
        return _ahead(store, prof, now, schedule)
    if topic == "insiders":
        return _insiders(store, prof, scope, win, now)
    if topic in ("news", "filings"):
        return _headlines(store, prof, scope, win, now, "filing" if topic == "filings" else "news")
    if win and topic == "symbol":
        return _over_window(store, prof, sym, win, now)
    if win:
        return _moves(store, prof, win, now)
    digest = morning.build(store, prof)
    found = glance.glances(digest)
    if topic == "symbol":
        return _symbol(digest, {g.symbol: g for g in found}, sym, text)
    return _changed(digest, found)
