"""Setup in plain words: what you can do right now, what each missing setting would unlock.

The Setup page used to start from the settings (an environment variable name, "Used by:
alphavantage"). A person starts from what they want: US stock prices, SEC filings, the Telegram
brief. This module turns the registry's facts into that list. Nothing here changes any data; it
only names things.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import registry
from .readable import KIND_NAMES, source_name

# what a person wants to do, and which sources make it possible
# (title, [(kind, id), ...], "any": one ready source is enough; "all": every one is needed)
CAPABILITIES = (
    ("Crypto prices", (("prices", "binance"),), "any"),
    ("US stock prices", (("prices", "alphavantage"), ("prices", "twelvedata")), "any"),
    ("SEC filings and insider trades", (("filings", "sec"), ("insiders", "sec")), "all"),
    ("Insider scan of the whole US market", (("scan", "sec"),), "any"),
    ("News about a company", None, "any"),  # every news source
    ("Rates, inflation and positioning", None, "partly"),  # every macro source
    ("World events (earthquakes, storms)", None, "any"),
    ("Prediction markets", None, "any"),
    ("What Reddit is talking about", None, "any"),
    ("Posts of accounts you follow on X", (("social", "x"),), "any"),
    ("Company fundamentals and analyst view", (("fundamentals", "alphavantage-overview"),), "any"),
    (
        "Dates of the big US releases (jobs, inflation, the Fed)",
        (("calendar", "fred-calendar"),),
        "any",
    ),
    (
        "Trades that members of the US Congress disclosed",
        (("voices", "capitol-street-bets"),),
        "any",
    ),
    ("Similar companies of a stock", (("industry", "sec"),), "any"),
    ("Find a stock by its name worldwide", (("lookup", "alphavantage-search"),), "any"),
    ("What people search for (Google Trends)", (("macro", "google-trends"),), "any"),
    ("The morning picture on Telegram", (("channels", "telegram"),), "all"),
)
KIND_FOR_ALL = {
    "News about a company": "news",
    "Rates, inflation and positioning": "macro",
    "World events (earthquakes, storms)": "events",
    "Prediction markets": "markets",
    "What Reddit is talking about": "attention",
}

HEADINGS = {
    "prices": "Daily prices",
    "news": "News",
    "filings": "Company filings",
    "insiders": "Insider trades",
    "scan": "Insider scan of the whole market",
    "events": "World events",
    "macro": "Economic data",
    "markets": "Prediction markets",
    "attention": "Attention (what retail is talking about)",
    "social": "Social posts",
    "fundamentals": "Company fundamentals",
    "lookup": "Finding a stock by name",
    "channels": "Telegram",
    "calendar": "Economic calendar",
    "industry": "Similar companies",
    "voices": "Voices (what others say and trade)",
}


@dataclass
class Capability:
    title: str
    state: str  # "ready", "partly" or "needs"
    detail: str
    settings: list[str] = field(default_factory=list)  # what is missing, for the first button


def _specs_for(title: str, pairs, mode: str) -> list:
    if pairs is not None:
        out = []
        for kind, ident in pairs:
            try:
                out.append(registry.get(kind, ident))
            except ValueError:
                continue
        return out
    return list(registry.specs(KIND_FOR_ALL[title]))


def capabilities(setting_label) -> list[Capability]:
    """What works now and what is missing for each thing a person may want. `setting_label`
    turns a setting name into its plain label ("Alpha Vantage key")."""
    out = []
    for title, pairs, mode in CAPABILITIES:
        specs = _specs_for(title, pairs, mode)
        if not specs:
            continue
        missing = {s.id: registry.missing_settings(s) for s in specs}
        ready = [s for s in specs if not missing[s.id]]
        if mode == "all":
            needed = sorted({n for m in missing.values() for n in m})
            if not needed:
                out.append(Capability(title, "ready", "Works now."))
            else:
                labels = " and ".join(setting_label(n) for n in needed)
                out.append(Capability(title, "needs", f"Needs {labels}.", needed))
            continue
        if ready and (mode != "partly" or len(ready) == len(specs)):
            names = ", ".join(sorted({source_name(s.id) for s in ready}))
            out.append(Capability(title, "ready", f"Works now (via {names})."))
        elif ready:  # partly
            lacking = sorted({n for s in specs for n in missing[s.id]})
            labels = " and ".join(setting_label(n) for n in lacking)
            out.append(
                Capability(
                    title,
                    "partly",
                    f"{len(ready)} of {len(specs)} sources work now; the rest need {labels}.",
                    lacking,
                )
            )
        else:
            options = sorted({n for s in specs for n in missing[s.id]})
            labels = " or ".join(setting_label(n) for n in options)
            out.append(Capability(title, "needs", f"Needs {labels} (free).", options))
    return out


def summary(caps: list[Capability]) -> str:
    """One sentence on top of the page."""
    ready = [c for c in caps if c.state == "ready"]
    todo = [c for c in caps if c.state != "ready"]
    if not todo:
        return "Everything is set up: every source can be used."
    first = todo[0]
    head = f"{len(ready)} of {len(caps)} things work without more setup."
    detail = first.detail[:1].lower() + first.detail[1:]
    title = first.title if first.title[1:2].isupper() else first.title[:1].lower() + first.title[1:]
    return f"{head} Next most useful: {title}, which {detail}"


def key_unlocks(name: str) -> str:
    """What one setting unlocks, as a phrase: `daily prices and news from Alpha Vantage`."""
    from .ai.providers import KEY_SETTINGS

    if name in KEY_SETTINGS:
        return "the AI assistant (optional; hosted, so your questions leave this machine)"
    by_kind: dict[str, set[str]] = {}
    for s in registry.specs():
        if name in (*s.needs, *s.wants):
            by_kind.setdefault(s.kind, set()).add(s.id)
    parts = []
    for kind in registry.KINDS:
        if kind in by_kind:
            who = ", ".join(sorted(source_name(i) for i in by_kind[kind]))
            parts.append(f"{KIND_NAMES.get(kind, kind)} from {who}")
    return "; ".join(parts) or "nothing yet"


def display(source_id: str) -> str:
    """A source's name for a heading: `Alpha Vantage`, `ECB`, `US Treasury`."""
    name = source_name(source_id)
    if name.startswith("the "):
        name = name[4:]
    return name[:1].upper() + name[1:]
