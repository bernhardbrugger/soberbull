"""The profile in plain words: what each symbol is read with, and where each choice came from.

The profile file is TOML (`benchmark = "DEMOX"`, `filings = true`). A person reads "Compared with
DEMOX" and "SEC filings: on". Nothing here edits anything; it only describes `Resolved` and the
collection settings.
"""

from __future__ import annotations

from .profile import Collect, Resolved, Settings
from .readable import series_info
from .setup_plain import display

ORIGIN = {
    "flag": "asked for",
    "symbol": "set for this symbol",
    "defaults": "your default",
    "built-in": "built-in default",
    "unset": "not set",
}


def _origin(r: Resolved, key: str) -> str:
    return ORIGIN.get(r.sources.get(key, ""), "")


def symbol_rows(r: Resolved) -> list[tuple[str, str, str]]:
    """(what, value, where it came from) for one symbol, in the order a person asks."""
    rows = [("Prices", display(r.provider), _origin(r, "provider"))]
    rows.append(
        (
            "Compared with",
            r.benchmark or "nothing (no benchmark)",
            _origin(r, "benchmark") if r.benchmark else "",
        )
    )
    if r.peers:
        rows.append(("Similar companies", ", ".join(r.peers), _origin(r, "peers")))
    if r.news != "none":
        search = f", searching for “{r.query}”" if r.query else ", no search text yet"
        rows.append(("News", display(r.news) + search, _origin(r, "news")))
    else:
        rows.append(("News", "off", _origin(r, "news")))
    rows.append(
        (
            "SEC filings and insider trades",
            "on" if r.filings else "off",
            _origin(r, "filings"),
        )
    )
    return rows


def defaults_sentences(d: Settings) -> list[str]:
    """What the profile's [defaults] say, as sentences."""
    out = []
    if d.provider:
        out.append(f"Prices come from {display(d.provider)}.")
    if d.benchmark:
        out.append(f"Symbols are compared with {d.benchmark}.")
    if d.peers:
        out.append("Similar companies: " + ", ".join(d.peers) + ".")
    if d.news:
        out.append("No news." if d.news == "none" else f"News comes from {display(d.news)}.")
    if d.filings is not None:
        out.append(
            "SEC filings and insider trades are on." if d.filings else "SEC filings are off."
        )
    if d.query:
        out.append(f"News is searched for “{d.query}”.")
    return out


def collection_rows(c: Collect, telegram_brief: bool) -> list[tuple[str, str]]:
    """What a collection gathers and when, labelled for a person."""
    when = (
        f"{'Monday to Friday' if c.weekdays else 'Every day'} at {c.at}"
        if c.at
        else "Not set: press Collect now on the Runs page, or start soberbull serve --at 07:30"
    )
    limits = ", ".join(f"{display(k)}: {v} requests a day" for k, v in sorted(c.budgets.items()))
    return [
        ("When it runs", when),
        ("World events", ", ".join(display(e) for e in c.events) or "none"),
        ("Economic series", "; ".join(series_info(m).label for m in c.macro) or "none"),
        ("News about industries", "off" if c.industry_news == "none" else display(c.industry_news)),
        ("What others say and trade", ", ".join(display(v) for v in c.voices) or "none"),
        ("Daily limits (free plans)", limits or "none"),
        ("Morning picture on Telegram", "on" if telegram_brief else "off"),
    ]


def summary_sentences(
    watching: int,
    lists: int,
    own: int,
    default_provider: str | None,
    c: Collect,
    store_on: bool,
) -> list[str]:
    out = []
    if watching:
        out.append(
            f"You watch {watching} symbol{'s' if watching != 1 else ''} on "
            f"{lists} list{'s' if lists != 1 else ''}."
        )
        if own:
            out.append(
                f"{own} of them {'has' if own == 1 else 'have'} settings of "
                f"{'its' if own == 1 else 'their'} own; the others use your defaults"
                + (f" (prices from {display(default_provider)})." if default_provider else ".")
            )
        else:
            out.append("All of them use your defaults.")
    else:
        out.append("You watch nothing yet: add a symbol below, or a ticker on the Portfolio page.")
    out.append(
        f"It is collected {'every day' if not c.weekdays else 'on weekdays'} at {c.at}."
        if c.at
        else "Nothing collects by itself yet."
    )
    out.append(
        "The local store is on: it remembers when it first saw each price, headline and filing."
        if store_on
        else "The local store is off: nothing is remembered between runs."
    )
    return out
