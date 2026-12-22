"""The economic calendar: when the big US releases are scheduled (FRED release dates).

FRED lists the date of every release it carries: the jobs report, consumer prices, a growth
estimate, the Fed's statement. This source asks for the next weeks and keeps only the handful that
move markets, each under a plain name. It says *when*; it never says what the number will be.
The key travels in the request address, so errors are rebuilt without it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ..envvars import env_value
from .base import ConnectorError, get_json

FRED_RELEASE_DATES = "https://api.stlouisfed.org/fred/releases/dates"
PAGE = 1000  # what one answer may hold at most
MAX_PAGES = 5

# (what FRED's release name starts with, lower case; the name a person would use)
MAJOR = (
    ("fomc press release", "Fed interest-rate decision"),
    ("employment situation", "Jobs report (unemployment and payrolls)"),
    ("consumer price index", "Inflation report (consumer prices)"),
    ("producer price index", "Wholesale inflation report (producer prices)"),
    ("personal income and outlays", "Spending and the Fed's preferred inflation gauge (PCE)"),
    ("gross domestic product", "Economic growth report (GDP)"),
    ("advance monthly sales for retail", "Retail sales report"),
    ("job openings and labor turnover", "Job openings report (JOLTS)"),
)


@dataclass(frozen=True)
class Release:
    day: date
    plain: str  # "Inflation report (consumer prices)"
    name: str  # FRED's own name for the release
    release_id: int


def plain_name(name: str) -> str | None:
    """The plain name of a release worth listing, or None for the hundreds that are not."""
    low = (name or "").strip().lower()
    return next((plain for start, plain in MAJOR if low.startswith(start)), None)


def parse_releases(payload: dict) -> tuple[list[Release], int]:
    """The big releases of one answer, and how many rows the whole answer holds."""
    if not isinstance(payload, dict) or "release_dates" not in payload:
        raise ConnectorError("fred: the answer has no release dates (unexpected shape)")
    out: list[Release] = []
    for row in payload["release_dates"]:
        plain = plain_name(str(row.get("release_name", "")))
        try:
            day = datetime.strptime(str(row.get("date", "")), "%Y-%m-%d").date()
            rid = int(row.get("release_id", 0))
        except ValueError:
            continue  # a row we cannot read is left out, not guessed
        if plain:
            out.append(Release(day, plain, str(row["release_name"]), rid))
    return out, int(payload.get("count", len(payload["release_dates"])))


class FredCalendar:
    """The release calendar of FRED (own free API key in FRED_API_KEY)."""

    name = "fred-calendar"

    def __init__(self, key: str | None = None):
        resolved = key or env_value("FRED_API_KEY")
        if not resolved:
            raise ConnectorError(
                "fred-calendar: set FRED_API_KEY first (a free key from fred.stlouisfed.org)"
            )
        self._key: str = resolved

    def __repr__(self) -> str:  # never show the key, not even in a traceback
        return "FredCalendar()"

    def releases(self, start: date, end: date) -> list[Release]:
        found: list[Release] = []
        for page in range(MAX_PAGES):
            try:
                payload = get_json(
                    FRED_RELEASE_DATES,
                    {
                        "api_key": self._key,
                        "file_type": "json",
                        "realtime_start": start.isoformat(),
                        "realtime_end": end.isoformat(),
                        "include_release_dates_with_no_data": "true",  # the future has no data yet
                        "order_by": "release_date",
                        "sort_order": "asc",
                        "limit": PAGE,
                        "offset": page * PAGE,
                    },
                )
            except ConnectorError as exc:
                text = str(exc).replace(self._key, "<key>")
                if "HTTP 400" in text:
                    raise ConnectorError(
                        "fred-calendar: the request was refused (HTTP 400): check FRED_API_KEY"
                    ) from None
                raise ConnectorError(text) from None
            rows, total = parse_releases(payload)
            found += rows
            if (page + 1) * PAGE >= total:
                break
        return sorted(
            {(r.day, r.release_id): r for r in found}.values(), key=lambda r: (r.day, r.plain)
        )
