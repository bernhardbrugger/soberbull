"""The basket of one stock: everything about it over time, in one dated list.

A thesis and its notes, the AI analyses, the answers to "Why did it move?", insider purchases
and sales, company filings and your own notes, newest first. Only things that already exist
elsewhere are gathered here (nothing is fetched); what you write or ask is kept in
`basket_entries`, add-only, like the journal, so hindsight cannot rewrite what you thought at
the time. The dashboard page and the command line both build on `timeline`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from . import daily
from .explain_plain import Story
from .journal import clean_text
from .profile import Profile
from .store import Store

KINDS = {
    "note": "Your note",
    "why": "Why did it move?",
    "thesis": "Thesis",
    "thesis-note": "Thesis note",
    "thesis-closed": "Thesis closed",
    "analysis": "AI analysis",
    "guess": "Your daily answer",
    "insider-buy": "Insider purchase",
    "insider-sell": "Insider sale",
    "filing": "Filing",
}
GROUPS = {  # the filter on the page: a key, its label and the kinds it shows
    "mine": ("Yours", ("note", "why", "guess")),
    "thesis": ("Thesis", ("thesis", "thesis-note", "thesis-closed")),
    "analysis": ("AI analyses", ("analysis",)),
    "insiders": ("Insiders", ("insider-buy", "insider-sell")),
    "filings": ("Filings", ("filing",)),
}
MARKS = {  # the mark an entry gets on the price chart (see widgets.MARK_STYLE)
    "note": "note",
    "why": "why",
    "thesis": "thesis",
    "thesis-note": "thesis",
    "thesis-closed": "thesis",
    "analysis": "analysis",
    "insider-buy": "buy",
    "insider-sell": "sell",
    "filing": "filing",
}
INSIDER_DAYS = 365
FILING_DAYS = 365
MAX_FILINGS = 40
PAGE_LIMIT = 300  # entries the page reads; the filter then works on all of them


def group_of(kind: str) -> str:
    return next(key for key, (_, kinds) in GROUPS.items() if kind in kinds)


def only(entries: list[Entry], group: str) -> list[Entry]:
    """The entries of one filter group; an unknown or empty group means all of them."""
    if group not in GROUPS:
        return entries
    kinds = GROUPS[group][1]
    return [e for e in entries if e.kind in kinds]


@dataclass(frozen=True)
class Entry:
    at: str  # ISO date or date and time
    kind: str  # a key of KINDS
    title: str
    text: str
    href: str = ""  # where the whole thing lives (a local path), if anywhere
    outcome: str = ""  # a daily answer once settled: "hit" or "miss"

    @property
    def label(self) -> str:
        return KINDS[self.kind]

    @property
    def day(self) -> str:
        return self.at[:10]

    @property
    def mark(self) -> str:
        """The kind of mark this entry gets on the price chart."""
        if self.kind == "guess":
            return f"guess-{self.outcome or 'open'}"
        return MARKS[self.kind]


def add_note(store: Store, symbol: str, text: str, now: str | None = None) -> bool:
    """Write one note for a stock; ValueError when it is empty, too long or has odd characters."""
    return bool(store.basket_add(symbol, "note", clean_text(text, "note"), "", now))


def record_why(store: Store, symbol: str, story: Story, now: str | None = None) -> bool:
    """Keep the answer to "Why did it move?" with its date; False when it was kept already."""
    text = "\n".join(f"{p.question} {p.answer}" for p in story.points)
    return bool(store.basket_add(symbol, "why", text or story.headline, story.headline, now))


def _analysis_entry(row: dict) -> Entry:
    stance = [f"{w} term {row[k]}" for w, k in (("short", "short"), ("medium", "medium")) if row[k]]
    tail = f" (confidence {row['confidence']})" if row["confidence"] else ""
    price = f"; last close then {row['price']:,.2f} on {row['price_day']}" if row["price"] else ""
    text = (", ".join(stance) or "no tendency given") + tail + price
    return Entry(
        row["at"],
        "analysis",
        f"{row['provider']} {row['model']}",
        text,
        f"/analyze/{row['symbol']}",
    )


def _insider_entries(store: Store, sym: str, now: datetime) -> list[Entry]:
    since = (now - timedelta(days=INSIDER_DAYS)).strftime("%Y-%m-%d")
    out = []
    for r in store.insiders_for(sym, since):
        if r["code"] not in ("P", "S"):
            continue  # awards, tax withholding and exercises are routine, not a choice
        bought = r["code"] == "P"
        price = f" at {r['price']:,.2f}" if r["price"] else ""
        plan = " under a 10b5-1 plan" if r["planned"] else ""
        text = (
            f"{r['owner']} ({r['role']}) {'bought' if bought else 'sold'} {r['shares']:,.0f} "
            f"shares{price}{plan}; filed {r['filed']}."
        )
        out.append(
            Entry(r["date"], "insider-buy" if bought else "insider-sell", "SEC Form 4", text)
        )
    return out


def _filing_entries(store: Store, sym: str, now: datetime) -> list[Entry]:
    """Company filings stored for the stock. Form 4 is left out: the insider trades in it are
    listed on their own, by name. A link is kept only when it is a web address."""
    since = (now - timedelta(days=FILING_DAYS)).strftime("%Y-%m-%dT00:00:00")
    out = []
    for r in store.items_for("filing", sym, since, 200):
        title = r["title"] or "filing"
        if title.lower().startswith(("form 4", "4 ", "4/a")):
            continue
        url = r["url"] if str(r["url"]).startswith(("https://", "http://")) else ""
        out.append(Entry(r["published"], "filing", r["publisher"] or "", title, url))
    return out[:MAX_FILINGS]


def _guess_entry(c: daily.Call) -> Entry:
    base = f"You said {c.answer.upper()} against the close of {c.close:,.2f}"
    if not c.settled:
        return Entry(c.asked_day, "guess", "", f"{base}; waiting for the next close.", "/daily")
    word = "right" if c.hit else "wrong"
    change = (c.change or 0.0) * 100
    text = f"{base}: {word}, it closed {c.next_close:,.2f} on {c.next_day} ({change:+.1f}%)."
    return Entry(c.asked_day, "guess", "", text, "/daily", "hit" if c.hit else "miss")


def timeline(
    store: Store, symbol: str, now: datetime, limit: int = 80, prof: Profile | None = None
) -> list[Entry]:
    """Everything stored about one stock, newest first. With the profile (which knows where the
    prices come from) your daily answers settled against the prices are on it too."""
    sym = symbol.upper()
    out = [Entry(r["at"], r["kind"], r["title"], r["text"]) for r in store.basket_for(sym, 500)]
    for t in store.theses(symbol=sym):
        out.append(Entry(t["created"], "thesis", f"Thesis #{t['id']}", t["text"], "/journal"))
        out += [
            Entry(n["at"], "thesis-note", f"Thesis #{t['id']}", n["text"], "/journal")
            for n in t["notes"]
        ]
        if t["closed"]:
            out.append(
                Entry(
                    t["closed"],
                    "thesis-closed",
                    f"Thesis #{t['id']}",
                    t["outcome"] or "closed",
                    "/journal",
                )
            )
    out += [_analysis_entry(r) for r in store.analyses_for(sym, 50)]
    out += _insider_entries(store, sym, now)
    out += _filing_entries(store, sym, now)
    if prof is not None:
        out += [_guess_entry(c) for c in daily.calls(store, prof, now, sym)]
    out.sort(key=lambda e: e.at, reverse=True)
    return out[:limit]


def basket_text(
    store: Store, symbol: str, now: datetime, limit: int = 40, prof: Profile | None = None
) -> str:
    """The timeline as plain text, for the terminal."""
    sym = symbol.upper()
    entries = timeline(store, sym, now, limit, prof)
    if not entries:
        return (
            f"The basket of {sym} is empty. Add a note (`soberbull basket {sym} --note TEXT`), "
            "ask why it moved, or write a thesis."
        )
    lines = [f"{sym}: {len(entries)} entries, newest first."]
    for e in entries:
        head = f"{e.day}  {e.label}" + (f" ({e.title})" if e.title and e.kind != "note" else "")
        body = e.text.splitlines() or [""]
        lines.append(f"  {head}: {body[0]}")
        lines += [f"      {more}" for more in body[1:]]
    lines.append("(what you wrote and what is stored; describes the past, not a view or advice)")
    return "\n".join(lines)
