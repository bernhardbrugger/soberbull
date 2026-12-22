"""Your industries: what the world reports about them, and how it relates to what you hold.

A headline about one company is over in a day; a new export rule or a shortage stays in the news
for weeks and concerns every company of the industry. Nobody can say from headlines what a price
will do. What can be counted is how long a theme stays in the news and how many outlets carry it,
so that is what this module does: it sorts each stored headline into a theme by its words, counts
the days, and puts next to it how much of your portfolio sits in the industry and how the group
moved. It reads the store only and makes no request.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd

from . import commands, morning, readable
from . import profile as profile_mod
from .industry_setup import label
from .readable import signed
from .store import Store

DAYS = 30
STORY_DAYS = 7
STORIES = 5
EARLY = 7  # with fewer days of stored news nothing is said about how long a theme lasts
LASTING_DAYS, LASTING_OUTLETS = 5, 3
SPARK_DAYS = 60
OTHER = "Other"

# Theme -> words that put a headline there. The first theme with the most hits wins.
THEMES = (
    ("Rules and trade", r"tariffs?|exports?|imports?|bans?|banned|sanction(?:s|ed)?|regulat\w+|"
     r"antitrust|laws?|lawmakers|lawsuits?|legal|legislation|bills?|congress|senate|parliament|"
     r"subsid(?:y|ies)|licen[cs]es?|probe|court|ruling|curbs?|restrict\w*|loopholes?|"
     r"trade (?:war|deal|talks)|government|govt|policy"),
    ("Supply and production", r"shortages?|supply|supplies|suppliers?|factory|factories|plants?|"
     r"fabs?|campus|capacity|production|manufacturing|output|strikes?|outage|"
     r"inventor(?:y|ies)|backlog|recalls?|stockpil\w+|utili[sz]ation"),
    ("Demand and prices", r"demand|prices?|pricing|orders?|sales?|spending|glut|slump|slowdown|"
     r"boom|rebound|shipments?|market share|growth|forecasts?"),
    ("Technology", r"breakthrough|patents?|launch(?:es|ed)?|unveil(?:s|ed)?|innovations?|"
     r"research(?:ers)?|next[- ]generation|prototype|develop(?:s|ed)?"),
    ("Deals and money", r"mergers?|acqui\w+|takeover|buyout|buyback|stake|IPO|"
     r"invest(?:s|ed|ments?|ing)?|funding|bankrupt\w*|layoffs?|job cuts|earnings|profits?"),
    ("Conflict and disaster", r"war|wars|attacks?|missiles?|earthquake|flood(?:s|ing)?|hurricane|"
     r"typhoon|drought|fire|cyberattack|blockade"),
)  # fmt: skip
_THEMES = [(name, re.compile(rf"\b(?:{words})\b", re.IGNORECASE)) for name, words in THEMES]


@dataclass
class Theme:
    name: str
    days: list[int]  # headlines per day, oldest first, DAYS long
    on: int = 0  # days with at least one
    outlets: int = 0
    count: int = 0
    status: str = ""  # "keeps coming up", "new", "now and then"; "" while it is too early


@dataclass
class Story:
    title: str
    published: str
    url: str
    outlets: list[str]
    theme: str


@dataclass
class Industry:
    key: str
    label: str
    query: str
    symbols: list[str] = field(default_factory=list)
    weight: float | None = None  # the part of your invested value in it (a fraction)
    held: list[str] = field(default_factory=list)
    members: list[str] = field(default_factory=list)  # whose stored prices make up the group
    ret5: float | None = None
    ret20: float | None = None
    bench: str = ""
    bench5: float | None = None
    bench20: float | None = None
    spark: list[float] = field(default_factory=list)
    themes: list[Theme] = field(default_factory=list)  # most days in the news first
    stories: list[Story] = field(default_factory=list)  # carried by most outlets first
    covered: int = 0  # days with any stored headline (a day never collected says nothing)
    count: int = 0
    gaps: list[str] = field(default_factory=list)


# ── headlines ─────────────────────────────────────────────────────────────────────────────────


def theme_of(title: str) -> str:
    """The theme whose words a headline uses most; OTHER when it uses none."""
    hits = [(len(rx.findall(title)), name) for name, rx in _THEMES]
    best = max(n for n, _ in hits)
    return next(name for n, name in hits if n == best) if best else OTHER


def _outlet(row: dict) -> str:
    return (row.get("source") or row.get("publisher") or "").removeprefix("www.")


def same_story(title: str) -> str:
    """What two copies of one agency report share: the words, without the outlet's own suffix."""
    cut = re.sub(r"\s+[|\-\u2013\u2014]\s+[^|\-\u2013\u2014]{2,40}$", "", title)
    return " ".join(re.findall(r"\w+", (cut if len(cut) >= 20 else title).lower()))


def _stories(rows: list[dict], since: str) -> list[Story]:
    found: dict[str, Story] = {}
    for r in rows:  # newest first
        if r["published"] < since:
            continue
        key, who = same_story(r["title"]), _outlet(r)
        if not key:
            continue
        s = found.get(key)
        if s is None:
            found[key] = Story(r["title"], r["published"], r["url"], [who], theme_of(r["title"]))
        elif who not in s.outlets:
            s.outlets.append(who)
    ranked = sorted(found.values(), key=lambda s: s.published, reverse=True)
    return sorted(ranked, key=lambda s: -len(s.outlets))[:STORIES]


def _status(t: Theme, covered: int) -> str:
    if covered < EARLY:
        return ""
    if t.outlets >= LASTING_OUTLETS and t.on >= max(LASTING_DAYS, covered / 2):
        return "keeps coming up"
    if not any(t.days[:-3]):
        return "new"
    return "now and then"


def _themes(rows: list[dict], today: date, covered: int) -> list[Theme]:
    themes = {name: Theme(name, [0] * DAYS) for name, _ in _THEMES}
    outlets: dict[str, set[str]] = {name: set() for name in themes}
    for r in rows:
        t = themes.get(theme_of(r["title"]))
        ago = (today - datetime.fromisoformat(r["published"]).date()).days
        if t is None or not 0 <= ago < DAYS:
            continue
        t.days[DAYS - 1 - ago] += 1
        t.count += 1
        outlets[t.name].add(_outlet(r))
    for t in themes.values():
        t.on, t.outlets = sum(1 for n in t.days if n), len(outlets[t.name])
        t.status = _status(t, covered)
    return sorted((t for t in themes.values() if t.count), key=lambda t: (-t.on, -t.count))


# ── the group ─────────────────────────────────────────────────────────────────────────────────


def _change(moves: pd.Series, days: int) -> float | None:
    return float(np.prod(1 + moves.tail(days).to_numpy()) - 1) if len(moves) >= days else None


def _group(store: Store, prof, out: Industry, now: datetime) -> None:
    """The average daily move of the industry's stocks and their peers, from stored prices."""
    moves: dict[str, pd.Series] = {}
    benches: Counter[str] = Counter()
    bench_moves: dict[str, pd.Series] = {}
    for sym in out.symbols:
        r = profile_mod.resolve(prof, sym)
        close, bench, name = morning.symbol_closes(store, prof, sym, now)
        if close is not None:
            moves[sym] = close.pct_change().dropna()
        if bench is not None and name:
            benches[name] += 1
            bench_moves[name] = bench.pct_change().dropna()
        for peer in r.peers:
            if peer not in moves and peer not in out.symbols:
                bars = store.bars_as_of(r.provider, peer)
                bars = bars[pd.DatetimeIndex(bars.index).date < now.date()]
                if len(bars) >= 2:
                    moves[peer] = bars["close"].pct_change().dropna()
    if not moves:
        out.gaps.append("No prices are stored for its stocks yet.")
        return
    out.members = list(moves)
    # days on which at least half of the group traded; one straggler must not decide a day
    table = pd.concat(moves, axis=1).sort_index()
    table = table[table.notna().sum(axis=1) >= len(moves) / 2]
    average = table.mean(axis=1)
    out.ret5, out.ret20 = _change(average, 5), _change(average, 20)
    out.spark = [float(v) for v in (1 + average.tail(SPARK_DAYS)).cumprod()]
    if benches:
        out.bench = benches.most_common(1)[0][0]
        same = bench_moves[out.bench].reindex(average.index).dropna()
        out.bench5, out.bench20 = _change(same, 5), _change(same, 20)
    if len(moves) == 1:
        out.gaps.append(f"Only {out.members[0]} has stored prices, so this is no group yet.")


# ── all of them ───────────────────────────────────────────────────────────────────────────────


def build(
    store: Store, prof: profile_mod.Profile, now: datetime | None = None, view=None
) -> list[Industry]:
    """One entry per industry of the profile, the one you hold most of first. `view` is the
    valued portfolio when the caller has it already."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    if not prof.industries:
        return []
    if view is None and prof.portfolio.positions:
        view, _ = commands.portfolio_state(store, prof, now)
    weights = {h.symbol: h.weight for h in view.holdings} if view is not None else {}
    today = now.date()
    first = (now - timedelta(days=DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    since = first.isoformat(timespec="seconds")
    recent = (now - timedelta(days=STORY_DAYS)).isoformat(timespec="seconds")
    out = []
    for key, watch in prof.industries.items():
        it = Industry(key, label(key), watch.query, list(watch.symbols))
        it.held = [s for s in it.symbols if s in weights]
        if weights:
            it.weight = sum(weights[s] for s in it.held)
        rows = store.items_for("industry", key, since, 5000)
        it.count = len(rows)
        if rows:
            it.covered = len({r["published"][:10] for r in rows})
            it.themes = _themes(rows, today, it.covered)
            it.stories = _stories(rows, recent)
        elif prof.collect.industry_news == "none":
            it.gaps.append('News are switched off (industry_news = "none" in your profile).')
        else:
            it.gaps.append("No news stored yet. They come with the next collection.")
        if it.symbols:
            _group(store, prof, it, now)
        else:
            it.gaps.append("No stock is assigned to it yet.")
        out.append(it)
    return sorted(out, key=lambda i: -(i.weight or 0.0))


# ── words ─────────────────────────────────────────────────────────────────────────────────────

NOTE = (
    "Themes are found by words in the headline, a rough sorting. How long a theme stays in the "
    "news is counted, not predicted: it says what is worth reading about, not what a price will do."
)


def weight_words(i: Industry) -> str:
    if i.weight is None:
        return ""
    if not i.held:
        return "none of what you hold"
    return f"{i.weight * 100:.0f}% of what you hold ({', '.join(i.held)})"


def group_words(i: Industry) -> str:
    """How the group moved, against its benchmark."""
    if i.ret5 is None:
        return ""

    def pct(v: float) -> str:
        return f"{signed(v * 100, 1)}%"

    who = "Group of " + str(len(i.members)) if len(i.members) > 1 else i.members[0]
    text = f"{who}: {pct(i.ret5)} in 5 days"
    if i.ret20 is not None:
        text += f", {pct(i.ret20)} in 20"
    if i.bench and i.bench5 is not None:
        text += f" ({i.bench} {pct(i.bench5)}"
        text += f" and {pct(i.bench20)})" if i.bench20 is not None else ")"
    return text


def theme_words(t: Theme, covered: int) -> str:
    outlets = f"{t.outlets} outlet{'s' if t.outlets != 1 else ''}"
    return f"on {t.on} of {covered} day{'s' if covered != 1 else ''} with news, {outlets}"


def story_words(s: Story, now: datetime) -> str:
    who = s.outlets[0]
    if len(s.outlets) > 1:
        who += f" and {len(s.outlets) - 1} more"
    return " · ".join(x for x in (who, readable.ago(s.published, now)) if x)


def lines(i: Industry, now: datetime, themes: int = 3, stories: int = 2) -> list[str]:
    head = "; ".join(x for x in (weight_words(i), group_words(i)) if x)
    out = [f"{i.label}{': ' + head if head else ''}"]
    for t in i.themes[:themes]:
        status = f" ({t.status})" if t.status else ""
        out.append(f"  {t.name}: {theme_words(t, i.covered)}{status}")
    out += [f"  - {s.title} [{story_words(s, now)}]" for s in i.stories[:stories]]
    return out + [f"  {g}" for g in i.gaps]


def text(found: list[Industry], now: datetime | None = None) -> str:
    """All industries as plain text, for the terminal."""
    now = now or datetime.now(UTC)
    if not found:
        return (
            "You follow no industry yet. Add one on the dashboard (More, Your industries) or with "
            "`soberbull industries --add Semiconductors --query semiconductor --symbols MU,NVDA`."
        )
    blocks = ["\n".join(lines(i, now, len(THEMES), STORIES)) for i in found]
    return "\n\n".join(["Your industries", *blocks, NOTE])
