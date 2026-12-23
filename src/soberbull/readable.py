"""Plain words for what the hub shows: a label, a unit and one sentence of meaning for every data
series, and a plain reading of what a filing is.

The data underneath are exact and carry their sources. This module only decides how they are
*named* for a person: `nyfed:EFFR_TARGET_UPPER` becomes "Fed target range, upper bound", and a
13F filing that a company files about its own investments is not presented as news about the
company. Everything here is a description; nothing is a signal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TENOR_NAMES = {"M": "month", "Y": "year"}


@dataclass(frozen=True)
class SeriesInfo:
    label: str
    unit: str  # "%", "points", "contracts", ...; "" when the number speaks for itself
    group: str
    meaning: str = ""
    banded: bool = False  # the value is a 0 to 100 mood gauge whose bands have names


GROUP_ORDER = (
    "Interest rates",
    "Economy",
    "Currencies",
    "Positioning",
    "Mood and attention",
    "Prediction markets",
    "Other",
)

NYFED = {
    "SOFR": SeriesInfo(
        "SOFR, the overnight US borrowing rate", "%", "Interest rates",
        "What banks pay to borrow cash overnight against Treasuries. It follows the Fed's target.",
    ),
    "SOFR_VOLUME": SeriesInfo(
        "SOFR trading volume", "billion $", "Interest rates", "How much was lent overnight."
    ),
    "EFFR": SeriesInfo(
        "Effective federal funds rate", "%", "Interest rates",
        "What banks actually pay each other overnight; the rate the Fed steers.",
    ),
    "EFFR_TARGET_LOWER": SeriesInfo(
        "Fed target range, lower bound", "%", "Interest rates",
        "The range the Federal Reserve aims for. A step up is a rate hike, down a cut.",
    ),
    "EFFR_TARGET_UPPER": SeriesInfo(
        "Fed target range, upper bound", "%", "Interest rates",
        "The range the Federal Reserve aims for. A step up is a rate hike, down a cut.",
    ),
}  # fmt: skip

CFTC_MARKETS = {
    "ES": "S&P 500 futures", "NQ": "Nasdaq-100 futures", "RTY": "Russell 2000 futures",
    "GOLD": "Gold futures", "SILVER": "Silver futures", "COPPER": "Copper futures",
    "CRUDE": "Crude oil futures", "NATGAS": "Natural gas futures", "BTC": "Bitcoin futures",
    "EUR": "Euro futures", "JPY": "Yen futures", "GBP": "Pound futures",
    "T10": "10-year Treasury futures", "T2": "2-year Treasury futures", "VIX": "VIX futures",
}  # fmt: skip
CFTC_MEASURES = {
    "net_noncomm": ("net position of large speculators", "contracts"),
    "net_comm": ("net position of commercial hedgers", "contracts"),
    "open_interest": ("open contracts", "contracts"),
    "net_noncomm_pct": ("large speculators' net position, share of open contracts", "%"),
}
CFTC_MEANING = (
    "Weekly, as of Tuesday. Above zero: more long than short contracts. It says who holds what, "
    "not where prices go."
)

FRED = {
    "UNRATE": ("US unemployment rate", "%"),
    "CPIAUCSL": ("US consumer price index", "index points"),
    "T10Y2Y": ("US yield curve, 10 years minus 2 years", "points"),
    "DGS10": ("US 10-year Treasury yield", "%"),
    "ICSA": ("US new jobless claims, weekly", "claims"),
    "M2SL": ("US M2 money supply", "billion $"),
    "WALCL": ("Federal Reserve balance sheet", "million $"),
}
EUROSTAT_KIND = {
    "INFL": ("Inflation", "annual rate"),
    "CORE": ("Core inflation, without energy and food", "annual rate"),
    "UNEMP": ("Unemployment rate", ""),
    "GDP": ("Economic growth on the previous quarter", ""),
}
GEO = {"AT": "Austria", "DE": "Germany", "EA": "euro area"}


def _tenor(text: str) -> str:
    m = re.match(r"^(\d{1,2})([MY])$", text.upper())
    if not m:
        return text
    n = int(m.group(1))
    unit = TENOR_NAMES[m.group(2)]
    return f"{n} {unit}{'' if n == 1 else 's'}"


def _pretty(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("_", " ").replace("-", " ")).strip()


def series_info(series_id: str) -> SeriesInfo:
    """The label, unit, group and meaning of a series id such as `nyfed:SOFR`, `treasury:10Y-2Y`,
    `cftc:GOLD.net_comm`, `fng:crypto`, `wikipedia:Micron_Technology` or an ECB id. An id nobody
    described gets its own name, in the group "Other"."""
    source, sep, name = series_id.partition(":")
    if not sep:
        m = re.match(r"^EXR/D\.([A-Z]{3})\.EUR\.SP00\.A$", series_id)
        if m:
            return SeriesInfo(
                f"{m.group(1)} per euro (ECB reference rate)", "", "Currencies",
                "How many units of that currency one euro buys, fixed once a day by the ECB.",
            )  # fmt: skip
        return SeriesInfo(f"ECB series {series_id.split('/')[-1]}", "", "Other")
    source, name = source.lower(), name
    if source == "nyfed" and name.upper() in NYFED:
        return NYFED[name.upper()]
    if source == "treasury":
        if "-" in name:
            a, _, b = name.partition("-")
            return SeriesInfo(
                f"Yield curve: {_tenor(a)} minus {_tenor(b)}", "points", "Interest rates",
                "Below zero the curve is inverted (short rates above long rates), which has "
                "often come before slowdowns. A description, not a forecast.",
            )  # fmt: skip
        return SeriesInfo(
            f"US Treasury yield, {_tenor(name)}",
            "%",
            "Interest rates",
            "What the US government pays to borrow for that long. Yields rise when bond "
            "prices fall.",
        )
    if source == "fng":
        return SeriesInfo(
            "Crypto fear and greed index",
            "of 100",
            "Mood and attention",
            "A mood gauge: 0 is extreme fear, 100 extreme greed. Not a signal.",
            True,
        )
    if source == "wikipedia":
        return SeriesInfo(
            f"Wikipedia readers: {_pretty(name)}", "views a day", "Mood and attention",
            "People who read the article that day (no bots): a rough gauge of public attention.",
        )  # fmt: skip
    if source == "google-trends":
        return SeriesInfo(
            f"Google searches: {_pretty(name)}", "of 100", "Mood and attention",
            "How much people search for the term, relative to its own busiest day in the last "
            "three months (100). Not a count, and not comparable with another term.",
        )  # fmt: skip
    if source == "cftc":
        market, _, measure = name.partition(".")
        what, unit = CFTC_MEASURES.get(measure or "net_noncomm", CFTC_MEASURES["net_noncomm"])
        return SeriesInfo(
            f"{CFTC_MARKETS.get(market.upper(), market.upper())}: {what}", unit, "Positioning",
            CFTC_MEANING,
        )  # fmt: skip
    if source == "fred":
        label, unit = FRED.get(name.upper(), (f"FRED series {name}", ""))
        return SeriesInfo(label, unit, "Economy", "From the St. Louis Fed.")
    if source == "eurostat":
        kind, _, geo = name.upper().partition("_")
        if kind in EUROSTAT_KIND and geo in GEO:
            label, how = EUROSTAT_KIND[kind]
            suffix = f", {how}" if how else ""
            return SeriesInfo(f"{label}, {GEO[geo]}{suffix}", "%", "Economy", "From Eurostat.")
    if source in ("polymarket", "kalshi"):
        return SeriesInfo(
            f"Prediction market: {_pretty(name)[:50]}", "% chance of Yes", "Prediction markets",
            "What traders pay for the event, read as a probability. Thin markets say little.",
        )  # fmt: skip
    return SeriesInfo(_pretty(series_id)[:60], "", "Other")


def signed(value: float, digits: int = 1) -> str:
    """A number with its sign, `+1.2` or `-0.4`; one that rounds to zero has none (`0.0`, never
    `-0.0` or `+0.0`, which read as a direction there is not)."""
    text = f"{value:+.{digits}f}"
    return f"{0:.{digits}f}" if float(text) == 0 else text


def _number(value: float) -> str:
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return text or "0"


FNG_BANDS = (
    (25, "extreme fear"),
    (45, "fear"),
    (55, "neutral"),
    (75, "greed"),
    (101, "extreme greed"),
)


def format_value(info: SeriesInfo, value: float) -> str:
    """The value with its unit: `3.93%`, `-138,634 contracts`, `11 of 100 (extreme fear)`."""
    text = _number(value).replace("-", "−")
    if info.group == "Currencies":  # an exchange rate needs its decimals
        return f"{value:.4f}".rstrip("0").rstrip(".")
    if info.unit == "%":
        return f"{text}%"
    if info.unit == "% chance of Yes":
        return f"{text}% chance of Yes"
    out = f"{text} {info.unit}".strip()
    if info.banded:
        band = next(word for limit, word in FNG_BANDS if value < limit)
        out += f" ({band})"
    return out


def format_change(change_text: str | None) -> str:
    """`+0.03 points vs 2026-11-14` -> `+0.03 points since the reading before`."""
    if not change_text:
        return ""
    return f"{change_short(change_text)} since the previous reading"


def change_short(change_text: str | None) -> str:
    """`+0.03 points vs 2026-11-14` -> `+0.03 points` (for a table that says what it is against)."""
    return (change_text or "").partition(" vs ")[0]


# ── filings ─────────────────────────────────────────────────────────────────────────────────

ATTENTION_ITEMS = (
    ("non-reliance", "says earlier financial statements should no longer be relied on"),
    ("results of operations", "reported quarterly results (earnings)"),
    ("departure or appointment", "reported that a director or officer joined or left"),
)
INFO_ITEMS = (
    ("acquisition or disposition", "reported a completed purchase or sale of a business or assets"),
    ("termination of a material agreement", "reported the end of a major agreement"),
    ("material agreement", "reported a major new agreement"),
    ("financial obligation", "reported new debt or a similar obligation"),
    ("unregistered sales", "reported a share sale outside a public offering"),
    ("shareholder vote", "published shareholder vote results"),
)


@dataclass(frozen=True)
class FilingNote:
    tier: str  # "attention", "info" or "routine"
    plain: str  # a phrase that continues "NVDA ..."
    form: str  # a short form name for the end of a line


def is_officer(text: str) -> bool:
    """Does a role or a sentence name the chief executive or the chief financial officer?"""
    low = (text or "").lower()
    return any(t in low for t in ("chief executive", "ceo", "chief financial", "cfo"))


def classify_filing(title: str) -> FilingNote:
    """What a filing is, in plain words, from the title the SEC connector wrote."""
    t = (title or "").strip()
    low = t.lower()
    if low.startswith("form 4"):
        return FilingNote("routine", "insider report", "Form 4")
    if low.startswith("form 144"):
        return FilingNote("info", "a notice that an insider may sell shares", "Form 144")
    if low.startswith("8-k"):
        for needle, phrase in ATTENTION_ITEMS:
            if needle in low:
                return FilingNote("attention", phrase, "8-K")
        for needle, phrase in INFO_ITEMS:
            if needle in low:
                return FilingNote("info", phrase, "8-K")
        items = low.split(":", 1)[1] if ":" in low else ""
        known = ("regulation fd", "other events", "exhibits")
        if items and all(any(k in part for k in known) for part in items.split(";")):
            return FilingNote("routine", "a routine disclosure", "8-K")
        return FilingNote("info", "a current report", "8-K")
    if low.startswith("10-k"):
        return FilingNote("info", "its annual report", "10-K")
    if low.startswith("10-q"):
        return FilingNote("info", "its quarterly report", "10-Q")
    if low.startswith("13f"):
        return FilingNote(
            "routine", "its own investment holdings report (13F), not news about the company", "13F"
        )
    if re.match(r"^(sc )?13[dg]", low):
        return FilingNote("info", "an ownership stake report (check who filed it)", "13D/G")
    if re.match(r"^(s-[0-9]|424|fwp)", low) and not low.startswith("s-8"):
        return FilingNote("info", "paperwork for offering shares", t.split(" ")[0].upper())
    if re.match(r"^(s-8|def ?14a|defa14a|pre ?14a|3\b|5\b|4/a)", low):
        return FilingNote("routine", "a routine filing", t.split(" ")[0].upper())
    return FilingNote("info", t or "a filing", "")


# ── a symbol's own page ─────────────────────────────────────────────────────────────────────


def move_words(z: float | None) -> tuple[str, str]:
    """A day's move against the symbol's own 60-day volatility, in words, with the tooltip that
    carries the number: `(a much larger move than usual, "z = -3.2: ...")`."""
    if z is None:
        return "no judgement yet", "Too little history to compare today's move with the usual."
    size = abs(z)
    if size < 1.5:
        words = "an ordinary day"
    elif size < 2:
        words = "a little larger than usual"
    elif size < 3:
        words = "a much larger move than usual"
    else:
        words = "an extremely large move for this stock"
    tip = (
        f"z = {z:+.1f}: today's move measured in typical daily moves of this stock over the "
        "last 60 days. Beyond 2 is unusual; it is a description, not a signal."
    )
    return words, tip


def check_plain(check, bench: str = "") -> str:
    """A statistical check as one plain sentence. The technical wording stays available."""
    d = check.data or {}
    if check.id == "change_point":
        return (
            "The average daily return has shifted lately"
            if check.notable
            else "No clear shift in the average daily return"
        )
    if check.id == "correlation_break":
        name = bench or "its benchmark"
        r1, r2 = d.get("recent"), d.get("base")
        tail = (
            f" (correlation {r1:.2f} over the last 20 days, {r2:.2f} before)"
            if isinstance(r1, float) and isinstance(r2, float)
            else ""
        )
        if check.notable:
            return f"Moves differently from {name} than it used to{tail}"
        return f"Still moves with {name} as before{tail}"
    if check.id == "volatility_regime":
        a, p = d.get("annualised"), d.get("percentile")
        if not isinstance(a, float) or not isinstance(p, float):
            return check.title
        if check.notable:
            kind = "large" if p >= 0.5 else "small"
            more = "more" if p >= 0.5 else "less"
            return (
                f"Its swings are unusually {kind}: {a:.0f}% a year, {more} than "
                f"{max(p, 1 - p) * 100:.0f}% of its earlier 20-day periods"
            )
        return f"Its swings are normal for this stock ({a:.0f}% a year)"
    if check.id == "range_profile":
        return "Daily moves over the past year"
    return check.title


def insider_summary_sentence(rows: list[dict], days: int = 90) -> str:
    """Open-market purchases and sales as one sentence: how many, how much, how many planned."""
    buys = [r for r in rows if r["code"] == "P"]
    sells = [r for r in rows if r["code"] == "S"]
    if not buys and not sells:
        return f"No open-market purchases or sales by insiders in the last {days} days."
    parts = []
    if buys:
        total = sum(r["value"] or 0 for r in buys)
        word = "purchase" if len(buys) == 1 else "purchases"
        parts.append(f"{len(buys)} {word} (${total:,.0f})")
    if sells:
        total = sum(r["value"] or 0 for r in sells)
        planned = sum(1 for r in sells if r["planned"])
        word = "sale" if len(sells) == 1 else "sales"
        tail = (
            ", all pre-arranged"
            if planned == len(sells)
            else f", {planned} of them pre-arranged"
            if planned
            else ""
        )
        parts.append(f"{len(sells)} {word} (${total:,.0f}{tail})")
    return f"In the last {days} days insiders made " + " and ".join(parts) + "."


PLAN_TIP = (
    "Sold under a Rule 10b5-1 plan: scheduled in advance, so it says little about what the "
    "person thinks today."
)


# ── failures, collection runs and the store ─────────────────────────────────────────────────

SOURCE_NAMES = {
    "alphavantage": "Alpha Vantage", "alphavantage-news": "Alpha Vantage",
    "twelvedata": "Twelve Data", "binance": "Binance", "sec": "SEC EDGAR", "nasdaq": "Nasdaq",
    "gdelt": "GDELT", "usgs": "USGS", "eonet": "NASA EONET", "fred": "FRED",
    "fred-calendar": "FRED", "ecb": "the ECB",
    "nyfed": "the New York Fed",
    "treasury": "the US Treasury", "fng": "the Fear and Greed Index", "wikipedia": "Wikipedia",
    "google-trends": "Google Trends",
    "hackernews": "Hacker News", "cftc": "the CFTC", "eurostat": "Eurostat",
    "polymarket": "Polymarket", "kalshi": "Kalshi", "x": "X",
    "alphavantage-overview": "Alpha Vantage",
    "alphavantage-search": "Alpha Vantage",
    "capitol-street-bets": "Capitol Street Bets",
    "coingecko": "CoinGecko", "csv": "your CSV files", "telegram": "Telegram",
}  # fmt: skip

KIND_NAMES = {
    "prices": "daily prices", "news": "news", "filings": "filings", "insiders": "insider trades",
    "events": "world events", "macro": "economic series", "scan": "the market-wide insider scan",
    "attention": "what retail is talking about", "social": "posts on X",
    "fundamentals": "company fundamentals", "lookup": "finding a stock by name",
    "calendar": "the dates of the big economic releases",
    "industry": "companies of the same industry", "industries": "news about your industries",
    "ideas": "the ideas list", "voices": "what others say and trade",
}  # fmt: skip

HTTP_REASONS = {
    400: "it did not accept the question (check the name)",
    401: "it wants a key, or the key is wrong",
    403: "it refused the request (a key may be missing or not allowed)",
    404: "it does not know that item (check the name)",
    429: "it says we asked too often (a daily or per-minute limit); try again later",
}


def source_name(source: str) -> str:
    return SOURCE_NAMES.get(source, source)


def target_words(kind: str, source: str, key: str) -> str:
    """A collection target as a phrase: `news for HOOLI from Alpha Vantage`."""
    who = source_name(source)
    if kind == "macro":
        return f"{series_info(f'{source}:{key}').label} from {who}"
    if kind == "ideas":
        return "the prices the ideas list needs" if key == "prices" else "the ideas list"
    if kind == "scan":
        return f"the market-wide insider scan from {who}"
    if kind == "events":
        return f"world events from {who}"
    if kind == "voices":
        return f"what others say and trade from {who}"
    if kind == "calendar":
        return f"the dates of the big economic releases from {who}"
    noun = {"prices": "prices for", "news": "news for", "filings": "filings of",
            "insiders": "insider trades of"}.get(kind, f"{kind} for")  # fmt: skip
    return f"{noun} {key} from {who}"


def failure_words(detail: str) -> str:
    """Why a request failed, in a sentence. Technical texts from a connector ("https://...: HTTP
    429", "gave up after 3 tries (network error: ...)") become a reason; a message that already
    reads as a sentence ("sec: no US-listed company with ticker X") is left as it is."""
    text = (detail or "").strip()
    if not text:
        return "no reason was given"
    host = ""
    found = re.search(r"https?://([^/\s:]+)", text)
    if found:
        host = found.group(1)
    status = re.search(r"HTTP (\d{3})", text)
    where = f" from {host}" if host else ""
    named = re.match(r"([a-z][a-z-]*): HTTP \d{3}", text)
    if named and named.group(1) in SOURCE_NAMES:
        where = f" from {source_name(named.group(1))}"
    if status:
        code = int(status.group(1))
        reason = HTTP_REASONS.get(code) or (
            "its server had a problem; try again later" if code >= 500 else f"it answered {code}"
        )
        extra = re.search(r"HTTP \d{3} \(([^)]+)\)", text)
        tail = f" ({extra.group(1)})" if extra else ""
        return f"No answer{where}: {reason}{tail}."
    low = text.lower()
    if "network error" in low or "gave up after" in low:
        if "timed out" in low or "timeout" in low:
            why = "it did not answer in time"
        elif any(w in low for w in ("getaddrinfo", "name or service", "resolution", "nodename")):
            why = "the address could not be found (are you offline?)"
        elif any(w in low for w in ("forbidden", "proxy", "refused", "tunnel")):
            why = "something between you and the site (a proxy or firewall) refused the connection"
        else:
            why = "the connection failed"
        return f"No answer{where}: {why}."
    if "answer was not" in low:
        return f"The answer{where} did not look the way it should; the source may have changed."
    if re.fullmatch(r"[A-Za-z]+(Error|Exception)", text):
        return f"An unexpected error happened ({text}); the run log has no more detail."
    return text if text.endswith((".", "!", "?")) else text + "."


def ago(then: str, now) -> str:
    """`2026-11-19T11:15:29+00:00` -> `3 hours ago`; the date for anything older than a week."""
    from datetime import UTC, datetime

    try:
        when = datetime.fromisoformat(then)
    except ValueError:
        return then
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    seconds = (now - when).total_seconds()
    if seconds < 90:
        return "just now"
    if seconds < 3600 * 1.5:
        return f"{round(seconds / 60)} minutes ago"
    if seconds < 3600 * 36:
        return f"{round(seconds / 3600)} hours ago"
    if seconds < 86400 * 7:
        return f"{round(seconds / 86400)} days ago"
    return f"on {when:%d %b %Y}"


def run_story(run: dict | None, problems: list[dict], now) -> str:
    """One sentence about the last collection: when, how much worked, what did not."""
    if not run:
        return "Nothing has been collected yet. Press Collect now to fill the local store."
    total = run["ok"] + run["failed"] + run["skipped"]
    when = ago(run["started"], now)
    if total == 0:
        return f"The last collection ({when}) had nothing to fetch: add symbols to your profile."
    if run["failed"] == 0 and run["skipped"] == 0:
        return f"The last collection ran {when}: all {total} requests worked."
    parts = [f"The last collection ran {when}: {run['ok']} of {total} requests worked"]
    if run["failed"]:
        parts.append(f"{run['failed']} failed")
    if run["skipped"]:
        parts.append(f"{run['skipped']} were left out to stay inside a daily limit")
    return ", ".join(parts) + "."


def store_rows(info: dict) -> list[tuple[str, str]]:
    """What the local store holds, as labelled lines. Things that are empty are left out."""

    def n(key: str) -> int:
        return int(info.get(key) or 0)

    def count(value: int, one: str, many: str) -> str:
        return f"{value:,} {one if value == 1 else many}"

    rows = []
    if n("price_observations"):
        rows.append(
            ("Daily prices", f"{n('price_observations'):,} bars for "
             f"{count(n('symbols'), 'symbol', 'symbols')}")
        )  # fmt: skip
    for key, label, one, many in (
        ("news", "News", "headline", "headlines"),
        ("filings", "Filings", "filing", "filings"),
        ("insider_trades", "Insider trades", "trade", "trades"),
        ("events", "World events", "event", "events"),
        ("macro_observations", "Economic series", "reading", "readings"),
    ):
        if n(key):
            rows.append((label, count(n(key), one, many)))
    if n("scan_filings_read"):
        rows.append(
            ("Insider scan", f"{n('scan_filings_read'):,} filings read, "
             f"{count(n('scan_trades'), 'trade', 'trades')} found")
        )  # fmt: skip
    if n("theses"):
        rows.append(("Journal", count(n("theses"), "thesis", "theses")))
    if n("hypotheses_logged"):
        rows.append(("Ledger", count(n("hypotheses_logged"), "look logged", "looks logged")))
    rows.append(("Collections so far", f"{n('runs'):,}"))
    return rows
