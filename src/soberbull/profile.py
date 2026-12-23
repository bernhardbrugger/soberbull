from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import registry

SYMBOL = re.compile(r"^[A-Za-z0-9.\-^=]{1,20}$")
CURRENCY = re.compile(r"^[A-Za-z]{3}$")
MAX_PEERS = 4
MAX_INDUSTRIES = 8
NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")  # of a watchlist or an industry
SETTING_KEYS = {"provider", "benchmark", "peers", "news", "filings", "query"}
TOP_KEYS = {
    "defaults", "watchlists", "symbols", "store", "collect", "telegram", "portfolio", "industries",
}  # fmt: skip
INDUSTRY_SOURCES = ("gdelt", "none")  # the one source that searches the world's news by words
VOICE_SOURCES: tuple[str, ...] = ("capitol-street-bets",)
TERM = re.compile(r"^[^\W_][\w .&'\-]{1,38}\w$")  # one word or phrase of a search text
MAX_TERMS = 6
TELEGRAM_KEYS = {"brief"}
COLLECT_KEYS = {
    "lists", "events", "macro", "budgets", "at", "weekdays", "extra_news", "scan", "attention",
    "calendar", "x", "industry_news", "voices",
}  # fmt: skip
CLOCK_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DEFAULT_BUDGETS = {"alphavantage": 20, "twelvedata": 300, "google-trends": 10, "x": 20}
CRYPTO_SUFFIXES = ("USDT", "USDC")

TEMPLATE = """# soberbull profile. Everything here is optional; see `soberbull config show`.
# Precedence: command-line flags > [symbols.X] > [defaults] > built-in values.

# Remember what is fetched in the local store (first-seen times, as-of reads).
store = true

[defaults]
provider = "alphavantage"   # price source: see `soberbull connectors`
news = "alphavantage"       # a news source, or "none"
filings = false             # add SEC EDGAR filings (US tickers)

[watchlists]
semis = ["MU", "NVDA", "AMD"]
crypto = ["BTCUSDT", "ETHUSDT"]

[collect]
# What `soberbull collect` gathers besides each symbol's own settings.
# lists = ["semis"]                  # watchlists to collect (default: every watchlist and symbol)
events = ["usgs", "eonet"]           # world events (keyless)
macro = ["EXR/D.USD.EUR.SP00.A"]     # ECB series (keyless); also "nyfed:SOFR", "treasury:10Y-2Y",
                                     # "fng:crypto", "wikipedia:Micron_Technology" (all keyless)
# extra_news = ["hackernews"]        # more news sources, asked with each symbol's `query`
# industry_news = "gdelt"           # who is asked about your [industries]; "none" turns it off
# scan = true                        # also read the market-wide Form 4 list for `soberbull scan`
# calendar = false                   # the dates of the big US releases (jobs, inflation, the Fed)
#                                    # come with your FRED key by default; false turns them off
# attention = ["apewisdom", "reddit-board"]   # what Reddit talks about: counts and rank moves
# (more boards: "coingecko" for the coins trending, keyless)
# voices = ["capitol-street-bets"]   # who else is in it: disclosed trades of Congress
# x = ["naval", "unusual_whales"]    # accounts on X to follow; needs X_BEARER_TOKEN, billed by X
# (Google searches: put "google-trends:Micron_Technology" in macro above; needs SERPAPI_API_KEY)
# at = "07:30"                       # `soberbull serve` collects at this local time every day
# weekdays = false                   # true: Monday to Friday only
[collect.budgets]
alphavantage = 20                    # requests per day to spend on this source
# twelvedata = 300                   # default; raise it after reading your plan's limit

# [telegram]                         # needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (README)
# brief = true                       # send the morning picture to your chat after each run

# News about a whole industry, for the stocks it concerns (page "Your industries").
# [industries.semiconductors]
# query = "semiconductor, chip"      # words or phrases; a headline must name one of them
# symbols = ["MU", "NVDA", "AMD"]

[symbols.MU]
benchmark = "SMH"           # sector ETF used for the benchmark check
peers = ["NVDA", "AMD"]     # up to 4
filings = true
query = "Micron"            # search text for sources that need one (gdelt)

[symbols.BTCUSDT]
provider = "binance"
benchmark = "ETHUSDT"
peers = ["SOLUSDT", "BNBUSDT"]
news = "none"

# A [defaults] provider beats the automatic crypto detection, so every crypto pair that
# should use Binance needs its own block like this one.
[symbols.ETHUSDT]
provider = "binance"
benchmark = "BTCUSDT"
peers = ["SOLUSDT", "BNBUSDT"]
news = "none"
"""


class ProfileError(ValueError):
    """The profile is invalid. The message lists every problem found."""


@dataclass(frozen=True)
class Settings:
    provider: str | None = None
    benchmark: str | None = None
    peers: tuple[str, ...] | None = None
    news: str | None = None
    filings: bool | None = None
    query: str | None = None


@dataclass(frozen=True)
class Collect:
    """What `soberbull collect` gathers besides the settings of each symbol."""

    lists: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    macro: tuple[str, ...] = ()
    budgets: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_BUDGETS))
    at: str | None = None
    weekdays: bool = False
    extra_news: tuple[str, ...] = ()
    scan: bool = False  # also read the market-wide Form 4 list (soberbull scan)
    attention: tuple[str, ...] = ()  # chatter boards: "apewisdom", "reddit-board:owner/name"
    x: tuple[str, ...] = ()  # accounts on X whose posts are collected (needs X_BEARER_TOKEN)
    calendar: bool | None = None  # release dates: None = whenever a FRED key is set, False = off
    industry_news: str = "gdelt"  # who is asked about the industries of the profile, or "none"
    voices: tuple[str, ...] = ()  # names of VOICE_SOURCES


@dataclass(frozen=True)
class Telegram:
    """Whether `soberbull serve` sends the morning picture to your Telegram chat after each
    scheduled collection. The bot token and your chat id are settings, not profile entries."""

    brief: bool = False


@dataclass(frozen=True)
class Position:
    """What you hold of one symbol: a number of shares and, if you want gains shown, the
    average price you paid per share. Private, local, never sent anywhere."""

    shares: float
    cost: float | None = None
    currency: str | None = None  # what its price is quoted in; None: guessed from the symbol


@dataclass(frozen=True)
class Portfolio:
    """Your holdings. `currency` is what values and totals are shown in; each position's price is
    converted into it from the currency the symbol is quoted in (see `fx.py`)."""

    positions: dict[str, Position] = field(default_factory=dict)
    cash: float = 0.0
    currency: str = "USD"


@dataclass(frozen=True)
class IndustryWatch:
    """An industry whose news you follow: the words to search for and the stocks it concerns."""

    query: str
    symbols: tuple[str, ...] = ()

    @property
    def terms(self) -> tuple[str, ...]:
        return search_terms(self.query)


@dataclass(frozen=True)
class Profile:
    defaults: Settings = field(default_factory=Settings)
    symbols: dict[str, Settings] = field(default_factory=dict)
    watchlists: dict[str, tuple[str, ...]] = field(default_factory=dict)
    store: bool | None = None
    path: Path | None = None
    collect: Collect = field(default_factory=Collect)
    telegram: Telegram = field(default_factory=Telegram)
    portfolio: Portfolio = field(default_factory=Portfolio)
    industries: dict[str, IndustryWatch] = field(default_factory=dict)


@dataclass(frozen=True)
class Resolved:
    symbol: str
    provider: str
    benchmark: str | None
    peers: tuple[str, ...]
    news: str
    filings: bool
    query: str | None
    sources: dict[str, str]


def default_path() -> Path:
    return Path(os.environ.get("SOBERBULL_CONFIG") or Path.home() / ".soberbull" / "config.toml")


def _symbol(value: object, where: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not SYMBOL.match(value):
        errors.append(f"{where}: not a ticker symbol: {value!r}")
        return None
    return value.upper()


def _settings(raw: object, where: str, errors: list[str]) -> Settings:
    if not isinstance(raw, dict):
        errors.append(f"{where}: must be a table")
        return Settings()
    for key in sorted(set(raw) - SETTING_KEYS):
        errors.append(f"{where}.{key}: unknown setting (known: {', '.join(sorted(SETTING_KEYS))})")
    out: dict[str, Any] = {}
    prices = {s.id for s in registry.specs("prices")}
    news = {s.id for s in registry.specs("news")} | {"none"}
    if "provider" in raw:
        if raw["provider"] in prices:
            out["provider"] = raw["provider"]
        else:
            errors.append(f"{where}.provider: {raw['provider']!r} is not one of {sorted(prices)}")
    if "news" in raw:
        if raw["news"] in news:
            out["news"] = raw["news"]
        else:
            errors.append(f"{where}.news: {raw['news']!r} is not one of {sorted(news)}")
    if "benchmark" in raw:
        out["benchmark"] = _symbol(raw["benchmark"], f"{where}.benchmark", errors)
    if "peers" in raw:
        peers = raw["peers"]
        if not isinstance(peers, list) or len(peers) > MAX_PEERS:
            errors.append(f"{where}.peers: a list of at most {MAX_PEERS} symbols")
        else:
            checked = [_symbol(p, f"{where}.peers", errors) for p in peers]
            out["peers"] = tuple(p for p in checked if p)
    if "filings" in raw:
        if isinstance(raw["filings"], bool):
            out["filings"] = raw["filings"]
        else:
            errors.append(f"{where}.filings: true or false")
    if "query" in raw:
        if isinstance(raw["query"], str) and raw["query"].strip() and len(raw["query"]) <= 80:
            out["query"] = raw["query"].strip()
        else:
            errors.append(f"{where}.query: a short text")
    return Settings(**out)


def attention_problem(entry: object) -> str | None:
    """Why a chatter source id is not usable, or None. Forms: `apewisdom`, `apewisdom:FILTER`,
    `reddit-board`, `reddit-board:owner/name`."""
    from .connectors import attention as att

    if not isinstance(entry, str):
        return "a text like apewisdom or reddit-board:owner/name"
    source, _, arg = entry.partition(":")
    if source == "apewisdom":
        return None if not arg or att.FILTER.match(arg) else "not a filter name"
    if source == "reddit-board":
        return None if not arg or att.REPO.match(arg) else "not a repository like owner/name"
    if source == "coingecko":
        return None if not arg else "takes no argument"
    return "unknown source (known: apewisdom, reddit-board, coingecko)"


def _collect(raw: object, watchlists: dict, errors: list[str]) -> Collect:
    if not isinstance(raw, dict):
        errors.append("collect: must be a table")
        return Collect()
    for key in sorted(set(raw) - COLLECT_KEYS):
        errors.append(f"collect.{key}: unknown setting (known: {', '.join(sorted(COLLECT_KEYS))})")
    lists, events, macro = [], [], []
    for name in raw.get("lists", []) if isinstance(raw.get("lists", []), list) else []:
        if name in watchlists:
            lists.append(name)
        else:
            errors.append(f"collect.lists: no watchlist named {name!r}")
    if "lists" in raw and not isinstance(raw["lists"], list):
        errors.append("collect.lists: a list of watchlist names")
    known_events = {s.id for s in registry.specs("events")}
    if "events" in raw and not isinstance(raw["events"], list):
        errors.append("collect.events: a list of event sources")
    for src in raw.get("events", []) if isinstance(raw.get("events", []), list) else []:
        if src in known_events:
            events.append(src)
        else:
            errors.append(f"collect.events: {src!r} is not one of {sorted(known_events)}")
    if "macro" in raw and not isinstance(raw["macro"], list):
        errors.append('collect.macro: a list of series ids like "nyfed:SOFR"')
    for sid in raw.get("macro", []) if isinstance(raw.get("macro", []), list) else []:
        problem = registry.series_id_problem(sid)
        if problem is None:
            macro.append(sid)
        else:
            errors.append(f"collect.macro: {sid!r}: {problem}")
    extra_news = []
    known_news = {s.id for s in registry.specs("news")}
    if "extra_news" in raw and not isinstance(raw["extra_news"], list):
        errors.append("collect.extra_news: a list of news sources")
    for src in raw.get("extra_news", []) if isinstance(raw.get("extra_news", []), list) else []:
        if src in known_news:
            extra_news.append(src)
        else:
            errors.append(f"collect.extra_news: {src!r} is not one of {sorted(known_news)}")
    budgets = dict(DEFAULT_BUDGETS)
    raw_b = raw.get("budgets", {})
    if not isinstance(raw_b, dict):
        errors.append("collect.budgets: a table of provider = requests per day")
    else:
        for name, n in raw_b.items():
            if isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 10000:
                budgets[str(name)] = n
            else:
                errors.append(f"collect.budgets.{name}: a whole number from 0 to 10000")
    at = raw.get("at")
    if at is not None and not (isinstance(at, str) and CLOCK_TIME.match(at)):
        errors.append(f'collect.at: a time like "07:30", got {at!r}')
        at = None
    weekdays = raw.get("weekdays", False)
    if not isinstance(weekdays, bool):
        errors.append("collect.weekdays: true or false")
        weekdays = False
    scan = raw.get("scan", False)
    if not isinstance(scan, bool):
        errors.append("collect.scan: true or false")
        scan = False
    calendar = raw.get("calendar")
    if calendar is not None and not isinstance(calendar, bool):
        errors.append("collect.calendar: true or false")
        calendar = None
    attention = []
    if "attention" in raw and not isinstance(raw["attention"], list):
        errors.append('collect.attention: a list like ["apewisdom", "reddit-board"]')
    for entry in raw.get("attention", []) if isinstance(raw.get("attention", []), list) else []:
        problem = attention_problem(entry)
        if problem is None:
            attention.append(entry)
        else:
            errors.append(f"collect.attention: {entry!r}: {problem}")
    accounts = []
    if "x" in raw and not isinstance(raw["x"], list):
        errors.append('collect.x: a list of account names like ["naval"]')
    for entry in raw.get("x", []) if isinstance(raw.get("x", []), list) else []:
        name = entry.strip().lstrip("@") if isinstance(entry, str) else ""
        if re.fullmatch(r"[A-Za-z0-9_]{1,15}", name):
            accounts.append(name)
        else:
            errors.append(f"collect.x: {entry!r}: not an X account name (letters, digits, _)")
    industry_news = raw.get("industry_news", "gdelt")
    if industry_news not in INDUSTRY_SOURCES:
        errors.append(f"collect.industry_news: {' or '.join(INDUSTRY_SOURCES)}")
        industry_news = "none"
    voices = raw.get("voices", [])
    if not isinstance(voices, list) or any(v not in VOICE_SOURCES for v in voices):
        errors.append(f"collect.voices: a list of {' and '.join(VOICE_SOURCES)}")
        voices = []
    return Collect(
        tuple(lists), tuple(events), tuple(macro), budgets, at, weekdays, tuple(extra_news), scan,
        tuple(attention), tuple(dict.fromkeys(accounts)), calendar, industry_news,
        tuple(dict.fromkeys(voices)),
    )  # fmt: skip


def _telegram(raw: object, errors: list[str]) -> Telegram:
    if not isinstance(raw, dict):
        errors.append("telegram: must be a table")
        return Telegram()
    for key in sorted(set(raw) - TELEGRAM_KEYS):
        errors.append(
            f"telegram.{key}: unknown setting (known: {', '.join(sorted(TELEGRAM_KEYS))})"
        )
    brief = raw.get("brief", False)
    if not isinstance(brief, bool):
        errors.append("telegram.brief: true or false")
        brief = False
    return Telegram(brief)


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if value == value and abs(value) != float("inf") else None


def _portfolio(raw: object, errors: list[str]) -> Portfolio:
    if not isinstance(raw, dict):
        errors.append("portfolio: must be a table")
        return Portfolio()
    for key in sorted(set(raw) - {"cash", "currency", "positions"}):
        errors.append(f"portfolio.{key}: unknown key (known: cash, currency, positions)")
    cash = 0.0
    if "cash" in raw:
        number = _number(raw["cash"])
        if number is None or number < 0:
            errors.append("portfolio.cash: a number, zero or more")
        else:
            cash = number
    currency = raw.get("currency", "USD")
    if not isinstance(currency, str) or not CURRENCY.match(currency):
        errors.append("portfolio.currency: three letters, for example USD or EUR")
        currency = "USD"
    positions: dict[str, Position] = {}
    pos_raw = raw.get("positions", {})
    if not isinstance(pos_raw, dict):
        errors.append("portfolio.positions: must be a table of symbol = { shares = 10, cost = 85 }")
        pos_raw = {}
    if len(pos_raw) > 200:
        errors.append("portfolio.positions: at most 200 positions")
    for name, body in list(pos_raw.items())[:200]:
        where = f"portfolio.positions.{name}"
        sym = _symbol(name, "portfolio.positions", errors)
        if not isinstance(body, dict):
            errors.append(f"{where}: a table like {{ shares = 10, cost = 85.5 }}")
            continue
        for key in sorted(set(body) - {"shares", "cost", "currency"}):
            errors.append(f"{where}.{key}: unknown key (known: shares, cost, currency)")
        shares = _number(body.get("shares"))
        if shares is None or shares <= 0:
            errors.append(f"{where}.shares: a number above zero")
            continue
        cost = None
        if "cost" in body:
            cost = _number(body["cost"])
            if cost is None or cost <= 0:
                errors.append(f"{where}.cost: the average price paid per share, above zero")
                continue
        quoted = None
        if "currency" in body:
            quoted = body["currency"]
            if not isinstance(quoted, str) or not CURRENCY.match(quoted):
                errors.append(f"{where}.currency: three letters, for example EUR (or GBX)")
                continue
            quoted = quoted.upper()
        if sym:
            positions[sym] = Position(shares, cost, quoted)
    return Portfolio(positions, cash, currency.upper())


def search_terms(query: str) -> tuple[str, ...]:
    """ "semiconductor,  memory chip" -> ("semiconductor", "memory chip")."""
    return tuple(dict.fromkeys(" ".join(t.split()) for t in query.split(",") if t.strip()))


def _industries(raw: object, errors: list[str]) -> dict[str, IndustryWatch]:
    if not isinstance(raw, dict):
        errors.append("industries: must be a table of tables")
        return {}
    if len(raw) > MAX_INDUSTRIES:
        errors.append(f"industries: at most {MAX_INDUSTRIES}")
    out: dict[str, IndustryWatch] = {}
    for name, body in list(raw.items())[:MAX_INDUSTRIES]:
        where = f"industries.{name}"
        if not NAME.match(name) or not isinstance(body, dict):
            errors.append(f"{where}: a name of letters, digits, _ or - with query and symbols")
            continue
        for key in sorted(set(body) - {"query", "symbols"}):
            errors.append(f"{where}.{key}: unknown key (known: query, symbols)")
        query, symbols = body.get("query"), body.get("symbols", [])
        terms = search_terms(query) if isinstance(query, str) else ()
        if not 1 <= len(terms) <= MAX_TERMS or not all(TERM.match(t) for t in terms):
            errors.append(
                f"{where}.query: 1 to {MAX_TERMS} words or phrases with commas between them, "
                "each 3 to 40 letters or digits"
            )
            continue
        if not isinstance(symbols, list):
            errors.append(f"{where}.symbols: a list of ticker symbols")
            continue
        checked = [_symbol(s, f"{where}.symbols", errors) for s in symbols]
        out[name.lower()] = IndustryWatch(
            ", ".join(terms), tuple(dict.fromkeys(s for s in checked if s))
        )
    return out


def parse(text: str, path: Path | None = None) -> Profile:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(f"{path or 'profile'}: not valid TOML ({exc})") from exc
    errors: list[str] = []
    for key in sorted(set(raw) - TOP_KEYS):
        errors.append(f"{key}: unknown section (known: {', '.join(sorted(TOP_KEYS))})")
    defaults = _settings(raw.get("defaults", {}), "defaults", errors)
    symbols: dict[str, Settings] = {}
    symbols_raw = raw.get("symbols", {})
    if not isinstance(symbols_raw, dict):
        errors.append("symbols: must be a table of tables")
        symbols_raw = {}
    for name, body in symbols_raw.items():
        sym = _symbol(name, "symbols", errors)
        if sym:
            symbols[sym] = _settings(body, f"symbols.{name}", errors)
    watchlists: dict[str, tuple[str, ...]] = {}
    wl_raw = raw.get("watchlists", {})
    if not isinstance(wl_raw, dict):
        errors.append("watchlists: must be a table")
        wl_raw = {}
    for name, members in wl_raw.items():
        if not NAME.match(name) or not isinstance(members, list):
            errors.append(f"watchlists.{name}: a name of letters, digits, _ or - and a list")
            continue
        checked = [_symbol(m, f"watchlists.{name}", errors) for m in members]
        watchlists[name] = tuple(m for m in checked if m)
    collect = _collect(raw.get("collect", {}), watchlists, errors)
    telegram = _telegram(raw.get("telegram", {}), errors)
    portfolio = _portfolio(raw.get("portfolio", {}), errors)
    industries = _industries(raw.get("industries", {}), errors)
    store = raw.get("store")
    if store is not None and not isinstance(store, bool):
        errors.append("store: true or false")
        store = None
    if errors:
        header = f"{path}: " if path else ""
        raise ProfileError(header + f"{len(errors)} problem(s):\n- " + "\n- ".join(errors))
    return Profile(
        defaults, symbols, watchlists, store, path, collect, telegram, portfolio, industries
    )


def load(path: str | Path | None = None) -> Profile:
    """The profile, or an empty one when no file exists yet."""
    p = Path(path) if path else default_path()
    if not p.exists():
        return Profile(path=None)
    return parse(p.read_text(encoding="utf-8-sig"), p)


def resolve(
    profile: Profile,
    symbol: str,
    *,
    provider: str | None = None,
    benchmark: str | None = None,
    peers: tuple[str, ...] | list[str] | None = None,
    news: str | None = None,
    filings: bool | None = None,
    query: str | None = None,
) -> Resolved:
    """Settings for one symbol and where each value came from."""
    sym = symbol.upper()
    own = profile.symbols.get(sym, Settings())
    crypto = sym.endswith(CRYPTO_SUFFIXES)
    builtin = Settings(
        provider="binance" if crypto else "alphavantage",
        peers=(),
        news="none" if crypto else "alphavantage",
        filings=False,
    )
    cli = Settings(
        provider, benchmark, tuple(peers) if peers is not None else None, news, filings, query
    )
    chosen: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for key in ("provider", "benchmark", "peers", "news", "filings", "query"):
        for label, layer in (
            ("flag", cli),
            ("symbol", own),
            ("defaults", profile.defaults),
            ("built-in", builtin),
        ):
            value = getattr(layer, key)
            if value is not None:
                chosen[key], sources[key] = value, label
                break
        else:
            chosen[key], sources[key] = None, "unset"
    return Resolved(
        symbol=sym,
        provider=chosen["provider"],
        benchmark=chosen["benchmark"],
        peers=chosen["peers"] or (),
        news=chosen["news"],
        filings=bool(chosen["filings"]),
        query=chosen["query"],
        sources=sources,
    )


def render(profile: Profile) -> str:
    where = str(profile.path) if profile.path else f"{default_path()} (no file yet)"
    lines = [f"Profile: {where}"]
    d = profile.defaults
    lines.append(
        "defaults: "
        + (
            ", ".join(
                f"{k}={getattr(d, k)!r}" for k in sorted(SETTING_KEYS) if getattr(d, k) is not None
            )
            or "none"
        )
    )
    lines.append(f"store: {profile.store if profile.store is not None else 'unset (off)'}")
    c = profile.collect
    lines.append(
        "collect: lists="
        + (", ".join(c.lists) or "all")
        + "; events="
        + (", ".join(c.events) or "none")
        + "; macro="
        + (", ".join(c.macro) or "none")
        + "; extra news="
        + (", ".join(c.extra_news) or "none")
        + "; budgets="
        + ", ".join(f"{k}={v}" for k, v in sorted(c.budgets.items()))
        + "; schedule="
        + (f"{'weekdays' if c.weekdays else 'daily'} at {c.at}" if c.at else "none")
    )
    lines.append(
        "telegram: brief after each scheduled collection = "
        + ("yes" if profile.telegram.brief else "no")
    )
    pf = profile.portfolio
    lines.append(
        f"portfolio: {len(pf.positions)} position(s), cash {pf.cash:g} {pf.currency}"
        if pf.positions or pf.cash
        else "portfolio: none"
    )
    lines.append("watchlists:" + ("" if profile.watchlists else " none"))
    lines += [f"  {n}: {', '.join(m)}" for n, m in sorted(profile.watchlists.items())]
    lines.append(
        "industries:" + (f" (news from {c.industry_news})" if profile.industries else " none")
    )
    lines += [
        f"  {n}: {w.query!r} for {', '.join(w.symbols) or 'no stock yet'}"
        for n, w in sorted(profile.industries.items())
    ]
    lines.append("symbols:" + ("" if profile.symbols else " none"))
    for sym, s in sorted(profile.symbols.items()):
        shown = ", ".join(
            f"{k}={getattr(s, k)!r}" for k in sorted(SETTING_KEYS) if getattr(s, k) is not None
        )
        lines.append(f"  {sym}: {shown or 'no overrides'}")
    return "\n".join(lines)


def render_resolved(r: Resolved) -> str:
    rows = [
        ("provider", r.provider),
        ("benchmark", r.benchmark),
        ("peers", ", ".join(r.peers) or None),
        ("news", r.news),
        ("filings", r.filings),
        ("query", r.query),
    ]
    return f"Settings for {r.symbol}:\n" + "\n".join(
        f"  {k:<10} {'-' if v is None else str(v):<16} ({r.sources[k]})" for k, v in rows
    )


def init(path: str | Path | None = None) -> Path:
    p = Path(path) if path else default_path()
    if p.exists():
        raise ProfileError(f"{p} already exists; edit it by hand or use `config add-symbol`")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(TEMPLATE, encoding="utf-8")
    parse(TEMPLATE, p)
    return p


def add_symbol(
    symbol: str,
    path: str | Path | None = None,
    *,
    provider: str | None = None,
    benchmark: str | None = None,
    peers: list[str] | None = None,
    news: str | None = None,
    filings: bool | None = None,
    query: str | None = None,
) -> Path:
    """Append a [symbols.X] block. Existing text and comments are never rewritten; if the result
    is invalid the file is put back exactly as it was."""
    p = Path(path) if path else default_path()
    sym = symbol.upper()
    if not SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    if sym in (parse(original, p).symbols if original else {}):
        raise ProfileError(f"{sym} already has a [symbols.{sym}] block in {p}")
    body = []
    for key, value in (
        ("provider", provider),
        ("benchmark", benchmark),
        ("peers", peers),
        ("news", news),
        ("filings", filings),
        ("query", query),
    ):
        if value is not None:
            body.append(
                f"{key} = {str(value).lower() if isinstance(value, bool) else json.dumps(value)}"
            )
    block = f"\n[symbols.{toml_key(sym)}]\n" + "\n".join(body) + ("\n" if body else "")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        original + ("" if original.endswith("\n") or not original else "\n") + block,
        encoding="utf-8",
    )
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8") if original else p.unlink()
        raise
    return p


def set_peers(symbol: str, peers: list[str], path: str | Path | None = None) -> Path:
    """Write the `peers` line of a symbol: replaced where it stands, added to its block, or put
    in a new block. Every other line of the file stays as it is; if the result is invalid the
    file is put back exactly as it was."""
    p = Path(path) if path else default_path()
    sym = symbol.upper()
    if not SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    chosen = list(dict.fromkeys(x.upper() for x in peers if x.upper() != sym))
    if len(chosen) > MAX_PEERS:
        raise ProfileError(f"at most {MAX_PEERS} similar companies, {len(chosen)} were chosen")
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    if sym not in (parse(original, p).symbols if original else {}):
        return add_symbol(sym, p, peers=chosen)
    by_hand = ProfileError(
        f"{sym}: edit its peers in {p}; the block is not written in the usual way"
    )
    lines = original.splitlines()
    head = re.compile(rf'^\s*\[symbols\.(?:{re.escape(sym)}|"{re.escape(sym)}")\]', re.IGNORECASE)
    header = next((i for i, line in enumerate(lines) if head.match(line)), None)
    if header is None:
        raise by_hand
    end = next(
        (i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")),
        len(lines),
    )
    entry = f"peers = {json.dumps(chosen)}"
    at = next((i for i in range(header + 1, end) if re.match(r"\s*peers\s*=", lines[i])), None)
    if at is None:
        lines.insert(header + 1, entry)
    else:
        code, mark, comment = lines[at].partition("#")
        if "]" not in code:  # a list over several lines may hold comments: left alone
            raise by_hand
        lines[at] = entry + (f"  #{comment}" if mark else "")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8")
        raise
    return p


def add_to_watchlist(
    symbol: str, name: str = "portfolio", path: str | Path | None = None
) -> tuple[Path, bool]:
    """Put a symbol on a watchlist, creating the list when it does not exist yet.

    Like `add_symbol` this only ever appends text or extends the one list line, so existing
    text and comments survive; if the result does not parse the file is put back as it was.
    Returns the path and whether anything changed (False when already a member)."""
    p = Path(path) if path else default_path()
    sym = symbol.upper()
    if not SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    if not NAME.match(name or ""):
        raise ProfileError(f"not a watchlist name: {name!r} (letters, digits, _ or -, max 40)")
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    if original and sym in parse(original, p).watchlists.get(name, ()):
        return p, False
    lines = original.splitlines()
    header = next((i for i, ln in enumerate(lines) if ln.strip() == "[watchlists]"), None)
    if header is None:
        text = original + ("" if original.endswith("\n") or not original else "\n")
        text += f'\n[watchlists]\n{name} = ["{sym}"]\n'
    else:
        end = next(
            (i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")),
            len(lines),
        )
        key = re.compile(rf"^(\s*{re.escape(name)}\s*=\s*\[)(.*)$")
        at = next((i for i in range(header + 1, end) if key.match(lines[i])), None)
        if at is None:
            lines.insert(header + 1, f'{name} = ["{sym}"]')
        else:
            head, rest = key.match(lines[at]).groups()  # type: ignore[union-attr]
            if "]" in rest:  # a list written on one line: extend it before the bracket
                inner, tail = rest[: rest.index("]")].strip(), rest[rest.index("]") :]
                lines[at] = head + (f'{inner}, "{sym}"' if inner else f'"{sym}"') + tail
            else:  # a list over several lines: add a member line above the closing bracket
                close = next(
                    (i for i in range(at + 1, end) if lines[i].lstrip().startswith("]")), end
                )
                lines.insert(close, f'    "{sym}",')
        text = "\n".join(lines) + "\n"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8") if original else p.unlink()
        raise
    return p, True


def toml_key(sym: str) -> str:
    """A symbol as a TOML key: a dot (`SAP.DEX`, `BRK.B`) would else open a nested table."""
    return f'"{sym}"' if "." in sym else sym


def position_entry(sym: str, shares: float, cost: float | None, currency: str | None = None) -> str:
    """One line of [portfolio.positions]: `MU = { shares = 10, cost = 85.5, currency = "USD" }`."""
    parts = [f"shares = {shares:g}"]
    if cost:
        parts.append(f"cost = {cost:g}")
    if currency:
        parts.append(f'currency = "{currency.upper()}"')
    return f"{toml_key(sym)} = {{ {', '.join(parts)} }}"


def _check_currency(currency: str | None) -> None:
    if currency is not None and not CURRENCY.match(currency):
        raise ProfileError("currency: three letters, for example EUR")


def add_position(
    symbol: str,
    shares: float,
    cost: float | None = None,
    path: str | Path | None = None,
    currency: str | None = None,
) -> Path:
    """Add `SYMBOL = { shares = N, cost = C }` to [portfolio.positions] without rewriting any
    other text; if the result is invalid the file is put back exactly as it was."""
    p = Path(path) if path else default_path()
    sym = symbol.upper()
    if not SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    if _number(shares) is None or shares <= 0:
        raise ProfileError("shares must be a number above zero")
    if cost is not None and (_number(cost) is None or cost <= 0):
        raise ProfileError("cost must be the average price paid per share, above zero")
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    if sym in (parse(original, p).portfolio.positions if original else {}):
        raise ProfileError(f"{sym} is already in [portfolio.positions] of {p}; edit that line")
    _check_currency(currency)
    entry = position_entry(sym, shares, cost, currency)
    lines = original.splitlines()
    header = next((i for i, ln in enumerate(lines) if ln.strip() == "[portfolio.positions]"), None)
    if header is None:
        text = original + ("" if original.endswith("\n") or not original else "\n")
        text += f"\n[portfolio.positions]\n{entry}\n"
    else:  # after the last line that belongs to the table (before the next header)
        end = next(
            (i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")),
            len(lines),
        )
        at = end
        while at > header + 1 and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, entry)
        text = "\n".join(lines) + "\n"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8") if original else p.unlink()
        raise
    return p


def update_position(
    symbol: str,
    shares: float,
    cost: float | None = None,
    path: str | Path | None = None,
    currency: str | None = None,
) -> Path:
    """Update one dashboard-style position line without rewriting the rest of the profile.
    `currency` None means "guess it from the symbol", so an old override is dropped."""
    p = Path(path) if path else default_path()
    sym = symbol.upper()
    if not SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    if _number(shares) is None or shares <= 0:
        raise ProfileError("shares must be a number above zero")
    if cost is not None and (_number(cost) is None or cost <= 0):
        raise ProfileError("cost must be the average price paid per share, above zero")
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    current = parse(original, p) if original else Profile()
    if sym not in current.portfolio.positions:
        raise ProfileError(f"{sym} is not in [portfolio.positions] of {p}")
    lines = original.splitlines()
    header = next(
        (i for i, line in enumerate(lines) if line.strip() == "[portfolio.positions]"), None
    )
    if header is None:
        raise ProfileError(f"{sym}: edit its position in {p}; it is not stored as a simple line")
    end = next(
        (i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")),
        len(lines),
    )
    key = re.compile(rf'^(\s*)(?:{re.escape(sym)}|"{re.escape(sym)}")\s*=')
    at = next((i for i in range(header + 1, end) if key.match(lines[i])), None)
    if at is None:
        raise ProfileError(f"{sym}: edit its position in {p}; it is not stored as a simple line")
    indent = key.match(lines[at]).group(1)  # type: ignore[union-attr]
    comment = ""
    if "#" in lines[at]:
        comment = "  #" + lines[at].split("#", 1)[1]
    _check_currency(currency)
    entry = position_entry(sym, shares, cost, currency)
    lines[at] = indent + entry + comment
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8")
        raise
    return p


def remove_position(symbol: str, path: str | Path | None = None) -> Path:
    """Remove one dashboard-style position line; the symbol stays on its watchlists."""
    p = Path(path) if path else default_path()
    sym = symbol.upper()
    if not SYMBOL.match(sym):
        raise ProfileError(f"not a ticker symbol: {symbol!r}")
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    current = parse(original, p) if original else Profile()
    if sym not in current.portfolio.positions:
        raise ProfileError(f"{sym} is not in [portfolio.positions] of {p}")
    lines = original.splitlines()
    header = next(
        (i for i, line in enumerate(lines) if line.strip() == "[portfolio.positions]"), None
    )
    if header is None:
        raise ProfileError(f"{sym}: edit its position in {p}; it is not stored as a simple line")
    end = next(
        (i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")),
        len(lines),
    )
    key = re.compile(rf'^\s*(?:{re.escape(sym)}|"{re.escape(sym)}")\s*=')
    at = next((i for i in range(header + 1, end) if key.match(lines[i])), None)
    if at is None:
        raise ProfileError(f"{sym}: edit its position in {p}; it is not stored as a simple line")
    lines.pop(at)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8")
        raise
    return p


__all__ = [
    "Portfolio",
    "Position",
    "add_position",
    "add_to_watchlist",
    "remove_position",
    "Profile",
    "ProfileError",
    "Resolved",
    "Settings",
    "add_symbol",
    "default_path",
    "init",
    "load",
    "parse",
    "render",
    "render_resolved",
    "resolve",
    "update_position",
]


def _set_line(table: str, key: str, value: str, path: str | Path | None) -> Path:
    """Set `key = value` in a table of the profile. Only that one line changes (or is added); if
    the result is invalid the file is put back exactly as it was."""
    p = Path(path) if path else default_path()
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    line = f"{key} = {value}"
    lines = original.splitlines()
    header = next((i for i, ln in enumerate(lines) if ln.strip() == f"[{table}]"), None)
    if header is None:
        text = original + ("" if original.endswith("\n") or not original else "\n")
        text += f"\n[{table}]\n{line}\n"
    else:
        end = next(
            (i for i in range(header + 1, len(lines)) if lines[i].lstrip().startswith("[")),
            len(lines),
        )
        old = re.compile(rf"^(\s*){key}\s*=")
        at = next((i for i in range(header + 1, end) if old.match(lines[i])), None)
        if at is None:
            lines.insert(header + 1, line)
        else:
            comment = "  #" + lines[at].split("#", 1)[1] if "#" in lines[at] else ""
            lines[at] = old.match(lines[at]).group(1) + line + comment  # type: ignore[union-attr]
        text = "\n".join(lines) + "\n"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    try:
        parse(p.read_text(encoding="utf-8-sig"), p)
    except ProfileError:
        p.write_text(original, encoding="utf-8") if original else p.unlink()
        raise
    return p


def set_base_currency(currency: str, path: str | Path | None = None) -> Path:
    """Set `currency` under [portfolio]: what values and totals are shown in."""
    _check_currency(currency)
    return _set_line("portfolio", "currency", f'"{currency.upper()}"', path)


def set_scan(on: bool, path: str | Path | None = None) -> Path:
    """Switch the market-wide insider scan (and with it the ideas list) on or off."""
    return _set_line("collect", "scan", "true" if on else "false", path)


def set_voice(source: str, on: bool, path: str | Path | None = None) -> Path:
    """Switch one source of voices on or off."""
    if source not in VOICE_SOURCES:
        raise ProfileError(f"{source!r} is not one of {', '.join(VOICE_SOURCES)}")
    now = load(path).collect.voices
    kept = [s for s in VOICE_SOURCES if (on if s == source else s in now)]
    return _set_line("collect", "voices", "[" + ", ".join(f'"{s}"' for s in kept) + "]", path)
