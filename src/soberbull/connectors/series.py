"""Keyless numeric time series: policy rates, the US yield curve, a crypto sentiment index and
how many people read a Wikipedia article. All return one `value` column indexed by date, oldest
first, like the ECB source, so they share storage, collection, the brief and the tools."""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pandas as pd

from ..envvars import env_value
from .base import ConnectorError, get_json, get_text

NYFED_URL = "https://markets.newyorkfed.org/api/rates/{path}/last/{n}.json"
TREASURY_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
    "&field_tdr_date_value={year}&page&_format=csv"
)
FNG_URL = "https://api.alternative.me/fng/"
WIKI_URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/"
    "all-access/user/{article}/daily/{start}/{end}"
)
ARTICLE = re.compile(r"^[A-Za-z0-9_.()'+&,-]{1,100}$")
TENOR = re.compile(r"^(\d{1,2}[MY])(?:-(\d{1,2}[MY]))?$")

NYFED_SERIES = {
    "SOFR": ("secured/sofr", "percentRate"),
    "SOFR_VOLUME": ("secured/sofr", "volumeInBillions"),
    "EFFR": ("unsecured/effr", "percentRate"),
    "EFFR_TARGET_LOWER": ("unsecured/effr", "targetRateFrom"),
    "EFFR_TARGET_UPPER": ("unsecured/effr", "targetRateTo"),
}
TENOR_COLUMNS = {
    "1M": "1 Mo",
    "2M": "2 Mo",
    "3M": "3 Mo",
    "4M": "4 Mo",
    "6M": "6 Mo",
    "1Y": "1 Yr",
    "2Y": "2 Yr",
    "3Y": "3 Yr",
    "5Y": "5 Yr",
    "7Y": "7 Yr",
    "10Y": "10 Yr",
    "20Y": "20 Yr",
    "30Y": "30 Yr",
}


def _frame(values: dict) -> pd.DataFrame:
    df = pd.DataFrame({"value": pd.Series(values, dtype=float)})
    df.index = pd.to_datetime(df.index)
    df.index.name = "date"
    return df.dropna().sort_index()


def parse_nyfed(payload: dict, field: str, series_id: str) -> pd.DataFrame:
    rows = payload.get("refRates") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ConnectorError(f"nyfed: {series_id}: no observations in the answer")
    values = {r["effectiveDate"]: r[field] for r in rows if r.get(field) is not None}
    if not values:
        raise ConnectorError(f"nyfed: {series_id}: no values for this series")
    return _frame(values)


class NyFedRates:
    """New York Fed reference rates (keyless): SOFR, the effective federal funds rate (EFFR)
    and the Fed's target range, which moves only when the FOMC decides."""

    name = "nyfed"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if series_id not in NYFED_SERIES:
            raise ConnectorError(f"nyfed: {series_id!r} is not one of {', '.join(NYFED_SERIES)}")
        path, field = NYFED_SERIES[series_id]
        payload = get_json(NYFED_URL.format(path=path, n=max(5, min(days, 1000))))
        return parse_nyfed(payload, field, series_id)


def parse_treasury(text: str, series_id: str) -> pd.DataFrame:
    """Daily par yield curve CSV -> one tenor, or the spread of two tenors (percentage points)."""
    match = TENOR.match(series_id or "")
    if not match or any(t not in TENOR_COLUMNS for t in match.groups() if t):
        raise ConnectorError(
            f"treasury: {series_id!r} is not a tenor like 10Y or a spread like 10Y-2Y "
            f"(tenors: {', '.join(TENOR_COLUMNS)})"
        )
    first, second = match.group(1), match.group(2)
    try:
        raw = pd.read_csv(io.StringIO(text))
        dates = pd.to_datetime(raw["Date"], format="%m/%d/%Y")
        level = pd.to_numeric(raw[TENOR_COLUMNS[first]], errors="coerce")
        if second:
            level = level - pd.to_numeric(raw[TENOR_COLUMNS[second]], errors="coerce")
    except (KeyError, ValueError, pd.errors.ParserError) as exc:
        raise ConnectorError(f"treasury: {series_id}: answer is not the expected CSV") from exc
    df = pd.DataFrame({"value": level.to_numpy()}, index=dates)
    df.index.name = "date"
    df = df.dropna().sort_index()
    if df.empty:
        raise ConnectorError(f"treasury: {series_id}: no observations")
    return df


class UsTreasury:
    """US Treasury daily par yield curve (keyless): any tenor, or a spread such as 10Y-2Y."""

    name = "treasury"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if not TENOR.match(series_id or ""):
            raise ConnectorError(f"treasury: {series_id!r} is not a tenor like 10Y or 10Y-2Y")
        year = datetime.now(UTC).year
        frames = []
        for y in (year - 1, year) if days > 200 else (year,):
            frames.append(parse_treasury(get_text(TREASURY_URL.format(year=y)), series_id))
        out = pd.concat(frames).sort_index()
        return out[~out.index.duplicated(keep="last")].tail(max(1, days))


def parse_fng(payload: dict) -> pd.DataFrame:
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ConnectorError("fng: no observations in the answer")
    values = {}
    for r in rows:
        try:
            day = datetime.fromtimestamp(int(r["timestamp"]), tz=UTC).strftime("%Y-%m-%d")
            values[day] = float(r["value"])
        except (KeyError, TypeError, ValueError):
            continue
    if not values:
        raise ConnectorError("fng: the answer held no readable values")
    return _frame(values)


class FearGreed:
    """The Crypto Fear and Greed Index (alternative.me, keyless): 0 is extreme fear, 100 is
    extreme greed, one value a day. Series id: crypto."""

    name = "fng"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if series_id != "crypto":
            raise ConnectorError("fng: the only series is 'crypto'")
        payload = get_json(FNG_URL, {"limit": max(2, min(days, 1000)), "format": "json"})
        return parse_fng(payload)


EUROSTAT_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{dataset}"
EUROSTAT_SERIES = {  # alias -> (dataset, filters that make the answer exactly one series)
    # Consumer prices, annual rate of change. The dataset of the old classification ended in
    # December 2025; the new one (ECOICOP version 2, prc_hicp_minr) runs on.
    "INFL_AT": ("prc_hicp_minr", {"geo": "AT", "unit": "RCH_A", "coicop18": "TOTAL"}),
    "INFL_DE": ("prc_hicp_minr", {"geo": "DE", "unit": "RCH_A", "coicop18": "TOTAL"}),
    "INFL_EA": ("prc_hicp_minr", {"geo": "EA", "unit": "RCH_A", "coicop18": "TOTAL"}),
    "CORE_AT": ("prc_hicp_minr", {"geo": "AT", "unit": "RCH_A", "coicop18": "TOT_X_NRG_FOOD"}),
    "CORE_EA": ("prc_hicp_minr", {"geo": "EA", "unit": "RCH_A", "coicop18": "TOT_X_NRG_FOOD"}),
    # Unemployment rate, seasonally adjusted, percent of the labour force
    "UNEMP_AT": (
        "une_rt_m",
        {"geo": "AT", "s_adj": "SA", "age": "TOTAL", "unit": "PC_ACT", "sex": "T"},
    ),
    "UNEMP_DE": (
        "une_rt_m",
        {"geo": "DE", "s_adj": "SA", "age": "TOTAL", "unit": "PC_ACT", "sex": "T"},
    ),
    "UNEMP_EA": (
        "une_rt_m",
        # the unemployment dataset knows the euro area only as its 21 current members
        {"geo": "EA21", "s_adj": "SA", "age": "TOTAL", "unit": "PC_ACT", "sex": "T"},
    ),
    # Gross domestic product, change on the previous quarter, price-adjusted
    "GDP_AT": (
        "namq_10_gdp",
        {"geo": "AT", "na_item": "B1GQ", "unit": "CLV_PCH_PRE", "s_adj": "SCA"},
    ),
    "GDP_DE": (
        "namq_10_gdp",
        {"geo": "DE", "na_item": "B1GQ", "unit": "CLV_PCH_PRE", "s_adj": "SCA"},
    ),
    "GDP_EA": (
        "namq_10_gdp",
        {"geo": "EA", "na_item": "B1GQ", "unit": "CLV_PCH_PRE", "s_adj": "SCA"},
    ),
}


def parse_jsonstat(doc: dict, series_id: str) -> pd.DataFrame:
    """A Eurostat JSON-stat answer that holds exactly one series over time -> one value per
    period, oldest first. Monthly ("2026-10"), quarterly ("2026-Q3") and yearly labels work; a
    period without a value is skipped."""
    try:
        ids, sizes = doc["id"], doc["size"]
        time = doc["dimension"]["time"]["category"].get("index") or {}
        values = doc.get("value") or {}
    except (KeyError, TypeError, AttributeError) as exc:
        raise ConnectorError(f"eurostat: {series_id}: the answer is not JSON-stat") from exc
    if not time or not values:
        raise ConnectorError(
            f"eurostat: {series_id}: no observations (the series may have ended or been replaced "
            "by a newer dataset)"
        )
    others = [s for i, s in zip(ids, sizes, strict=True) if i != "time"]
    if any(s != 1 for s in others):
        raise ConnectorError(f"eurostat: {series_id}: the filters do not select a single series")
    stride = 1
    for i, s in zip(reversed(ids), reversed(sizes), strict=True):
        if i == "time":
            break
        stride *= s
    out = {}
    for label, pos in time.items():
        v = values.get(str(pos * stride))
        if v is None:
            continue
        try:
            when = pd.Period(label.replace("-Q", "Q")).to_timestamp()
        except (ValueError, TypeError):
            continue
        out[when] = float(v)
    if not out:
        raise ConnectorError(f"eurostat: {series_id}: the answer held no readable values")
    df = pd.DataFrame({"value": pd.Series(out, dtype=float)})
    df.index.name = "date"
    return df.sort_index()


class EurostatSeries:
    """Eurostat (European Commission statistics, keyless): inflation, unemployment and economic
    growth for Austria, Germany and the euro area. Series ids are aliases such as INFL_AT,
    UNEMP_AT, GDP_EA (see the list in `soberbull connectors --verbose`). Monthly and quarterly,
    published with a delay; each answer carries the date of its latest value."""

    name = "eurostat"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        alias = (series_id or "").upper()
        if alias not in EUROSTAT_SERIES:
            raise ConnectorError(
                f"eurostat: {series_id!r} is not one of {', '.join(EUROSTAT_SERIES)}"
            )
        dataset, filters = EUROSTAT_SERIES[alias]
        since = (datetime.now(UTC) - timedelta(days=max(60, min(days, 3650)))).year
        try:
            doc = get_json(
                EUROSTAT_URL.format(dataset=dataset),
                {"format": "JSON", "lang": "EN", "sinceTimePeriod": since, **filters},
            )
        except ConnectorError as exc:
            if "HTTP 404" in str(exc):
                raise ConnectorError(f"eurostat: dataset {dataset} is not available") from None
            raise
        return parse_jsonstat(doc, alias)


FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
FRED_ID = re.compile(r"^[A-Za-z0-9_]{1,25}$")


def parse_fred(payload: dict, series_id: str) -> pd.DataFrame:
    """FRED observations (newest first or not) -> one value per date, oldest first. A "." is how
    FRED says there was no value that day."""
    rows = payload.get("observations") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ConnectorError(f"fred: {series_id}: no observations in the answer")
    values = {}
    for r in rows:
        try:
            values[str(r["date"])[:10]] = float(r["value"])
        except (KeyError, TypeError, ValueError):
            continue  # "." and anything else unreadable
    if not values:
        raise ConnectorError(f"fred: {series_id}: the series has no values")
    return _frame(values)


class FredSeries:
    """FRED, the Federal Reserve Bank of St. Louis economic data (own free API key in
    FRED_API_KEY): hundreds of thousands of series such as UNRATE, CPIAUCSL, T10Y2Y, DGS10, ICSA,
    M2SL, WALCL, BAMLH0A0HYM2. The key travels in the request address, so errors are rebuilt
    without it. Series id: the FRED series id, for example fred:UNRATE."""

    name = "fred"

    def __init__(self, key: str | None = None):
        resolved = key or env_value("FRED_API_KEY")
        if not resolved:
            raise ConnectorError(
                "fred: set FRED_API_KEY first (a free key from fred.stlouisfed.org)"
            )
        self._key: str = resolved

    def __repr__(self) -> str:  # never show the key, not even in a traceback
        return "FredSeries()"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if not FRED_ID.match(series_id or ""):
            raise ConnectorError(f"fred: {series_id!r} is not a FRED series id like UNRATE")
        try:
            payload = get_json(
                FRED_URL,
                {
                    "series_id": series_id.upper(),
                    "api_key": self._key,
                    "file_type": "json",
                    "sort_order": "desc",
                    "limit": max(2, min(days, 1000)),
                },
            )
        except ConnectorError as exc:
            text = str(exc).replace(self._key, "<key>")
            if "HTTP 400" in text:
                raise ConnectorError(
                    f"fred: the request was refused (HTTP 400): check FRED_API_KEY and that "
                    f"{series_id.upper()} exists"
                ) from None
            raise ConnectorError(text) from None
        return parse_fred(payload, series_id)


COT_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
COT_MARKETS = {  # alias -> CFTC contract market code
    "ES": "13874A",  # E-mini S&P 500
    "NQ": "209742",  # E-mini Nasdaq-100
    "RTY": "239742",  # E-mini Russell 2000
    "GOLD": "088691",
    "SILVER": "084691",
    "COPPER": "085692",
    "CRUDE": "067651",  # WTI crude oil
    "NATGAS": "023651",
    "BTC": "133741",  # Bitcoin futures at the CME
    "EUR": "099741",
    "JPY": "097741",
    "GBP": "096742",
    "T10": "043602",  # 10-year Treasury note
    "T2": "042601",  # 2-year Treasury note
    "VIX": "1170E1",
}
COT_MEASURES = {
    "net_noncomm": "large speculators: long minus short contracts",
    "net_comm": "commercial hedgers: long minus short contracts",
    "open_interest": "all open contracts",
    "net_noncomm_pct": "large speculators' net position as a percent of open interest",
}
COT_CODE = re.compile(r"^[A-Z0-9]{5,6}$")
COT_FIELDS = (
    "report_date_as_yyyy_mm_dd,open_interest_all,noncomm_positions_long_all,"
    "noncomm_positions_short_all,comm_positions_long_all,comm_positions_short_all"
)


def cot_market(series_id: str) -> tuple[str, str]:
    """`GOLD`, `GOLD.net_comm` or a raw contract code -> (code, measure)."""
    name, _, measure = (series_id or "").partition(".")
    code = COT_MARKETS.get(name.upper()) or (name.upper() if COT_CODE.match(name.upper()) else "")
    if not code or (measure or "net_noncomm") not in COT_MEASURES:
        raise ConnectorError(
            f"cftc: {series_id!r} is not a market like GOLD or GOLD.net_comm "
            f"(markets: {', '.join(COT_MARKETS)}; measures: {', '.join(COT_MEASURES)})"
        )
    return code, measure or "net_noncomm"


def parse_cot(rows: list, series_id: str) -> pd.DataFrame:
    """CFTC Commitments of Traders (legacy, futures only) rows -> one measure, oldest first."""
    if not isinstance(rows, list) or not rows:
        raise ConnectorError(f"cftc: {series_id}: no reports in the answer")
    _, measure = cot_market(series_id)
    values = {}
    for r in rows:
        try:
            day = str(r["report_date_as_yyyy_mm_dd"])[:10]
            oi = float(r["open_interest_all"])
            nc = float(r["noncomm_positions_long_all"]) - float(r["noncomm_positions_short_all"])
            cm = float(r["comm_positions_long_all"]) - float(r["comm_positions_short_all"])
        except (KeyError, TypeError, ValueError):
            continue
        values[day] = {
            "net_noncomm": nc,
            "net_comm": cm,
            "open_interest": oi,
            "net_noncomm_pct": nc / oi * 100 if oi else float("nan"),
        }[measure]
    if not values:
        raise ConnectorError(f"cftc: {series_id}: the answer held no readable reports")
    return _frame(values)


class CftcPositions:
    """CFTC Commitments of Traders, legacy report, futures only (public reporting API, keyless).
    Weekly: positions as of Tuesday, published the following Friday. "Large speculators" are the
    non-commercial traders. Series id: a market alias such as GOLD, ES, BTC or CRUDE, optionally
    with a measure (GOLD.net_comm); a raw contract market code works too."""

    name = "cftc"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        code, _ = cot_market(series_id)
        rows = get_json(
            COT_URL,
            {
                "cftc_contract_market_code": code,
                "$select": COT_FIELDS,
                "$order": "report_date_as_yyyy_mm_dd DESC",
                "$limit": max(2, min(days, 1000)),
            },
        )
        return parse_cot(rows, series_id)


def parse_wikipedia(payload: dict, article: str) -> pd.DataFrame:
    rows = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ConnectorError(f"wikipedia: {article}: no page views in the answer")
    values = {}
    for r in rows:
        try:
            values[datetime.strptime(r["timestamp"][:8], "%Y%m%d").strftime("%Y-%m-%d")] = float(
                r["views"]
            )
        except (KeyError, TypeError, ValueError):
            continue
    if not values:
        raise ConnectorError(f"wikipedia: {article}: the answer held no readable values")
    return _frame(values)


class WikipediaViews:
    """Daily reads of an English Wikipedia article (Wikimedia REST API, keyless, people only):
    a rough measure of public attention. Series id: the article title with underscores."""

    name = "wikipedia"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if not ARTICLE.match(series_id or ""):
            raise ConnectorError(
                f"wikipedia: {series_id!r} is not an article title like Micron_Technology"
            )
        end = datetime.now(UTC) - timedelta(days=1)
        start = end - timedelta(days=max(2, min(days, 800)))
        url = WIKI_URL.format(
            article=quote(series_id, safe=""),
            start=start.strftime("%Y%m%d"),
            end=end.strftime("%Y%m%d"),
        )
        try:
            payload = get_json(url)
        except ConnectorError as exc:
            if "HTTP 404" in str(exc):
                raise ConnectorError(
                    f"wikipedia: no page views for {series_id!r} (check the exact article title)"
                ) from None
            raise
        return parse_wikipedia(payload, series_id)
