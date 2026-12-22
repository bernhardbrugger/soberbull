from __future__ import annotations

import io
import re
from datetime import UTC, datetime

import pandas as pd

from .base import ConnectorError, Event, get_json, get_text

USGS_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/{flow}/{key}"
SERIES_ID = re.compile(r"^[A-Z0-9_]{2,20}/[A-Za-z0-9_.+]{1,80}$")


def _utc_ms(ms: int | float) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def parse_usgs(payload: dict) -> list[Event]:
    out: list[Event] = []
    for f in payload.get("features", []) or []:
        props = f.get("properties") or {}
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        if props.get("time") is None:
            continue
        out.append(
            Event(
                id=str(f.get("id", "")),
                provider="usgs",
                kind=str(props.get("type") or "earthquake"),
                title=str(props.get("title") or props.get("place") or "").strip(),
                time=_utc_ms(props["time"]),
                lat=coords[1] if len(coords) > 1 else None,
                lon=coords[0],
                magnitude=props.get("mag"),
                magnitude_unit=str(props.get("magType") or "M"),
                url=str(props.get("url") or ""),
            )
        )
    return out


class UsgsEarthquakes:
    """USGS earthquake catalogue (FDSN event service, keyless, US government work)."""

    name = "usgs"

    def events(
        self,
        since: datetime,
        until: datetime,
        limit: int = 50,
        min_magnitude: float | None = None,
    ) -> list[Event]:
        payload = get_json(
            USGS_URL,
            {
                "format": "geojson",
                "starttime": since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
                "endtime": until.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
                "minmagnitude": 4.5 if min_magnitude is None else min_magnitude,
                "orderby": "time",
                "limit": max(1, min(limit, 200)),
            },
        )
        if not isinstance(payload, dict):
            raise ConnectorError("usgs: unexpected answer")
        return parse_usgs(payload)


def _eonet_point(geometry: dict) -> tuple[float | None, float | None]:
    coords = geometry.get("coordinates")
    if geometry.get("type") == "Point" and isinstance(coords, list) and len(coords) >= 2:
        return float(coords[1]), float(coords[0])
    return None, None


def parse_eonet(payload: dict, since: datetime, until: datetime) -> list[Event]:
    """One event per EONET event, placed at its most recent geometry inside the window."""
    out: list[Event] = []
    for e in payload.get("events", []) or []:
        best = None
        for g in e.get("geometry", []) or []:
            try:
                when = datetime.strptime(g["date"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            except (KeyError, ValueError):
                continue
            if since <= when < until and (best is None or when > best[0]):
                best = (when, g)
        if best is None:
            continue
        when, g = best
        lat, lon = _eonet_point(g)
        cats = e.get("categories") or [{}]
        sources = e.get("sources") or [{}]
        out.append(
            Event(
                id=str(e.get("id", "")),
                provider="eonet",
                kind=str(cats[0].get("id") or "event"),
                title=str(e.get("title") or "").strip(),
                time=when,
                lat=lat,
                lon=lon,
                magnitude=g.get("magnitudeValue"),
                magnitude_unit=str(g.get("magnitudeUnit") or ""),
                url=str(e.get("link") or sources[0].get("url") or ""),
            )
        )
    return out


class NasaEonet:
    """NASA EONET natural events: storms, wildfires, volcanoes, floods (keyless)."""

    name = "eonet"

    def events(
        self,
        since: datetime,
        until: datetime,
        limit: int = 50,
        min_magnitude: float | None = None,
    ) -> list[Event]:
        payload = get_json(
            EONET_URL,
            {
                "status": "all",
                "start": since.astimezone(UTC).strftime("%Y-%m-%d"),
                "end": until.astimezone(UTC).strftime("%Y-%m-%d"),
                "limit": max(1, min(limit, 200)),
            },
        )
        if not isinstance(payload, dict):
            raise ConnectorError("eonet: unexpected answer")
        found = parse_eonet(payload, since, until)
        if min_magnitude is not None:
            found = [e for e in found if e.magnitude is not None and e.magnitude >= min_magnitude]
        return sorted(found, key=lambda e: e.time, reverse=True)[:limit]


def parse_sdmx_csv(text: str, series_id: str) -> pd.DataFrame:
    """ECB data portal CSV (`format=csvdata`) -> one value per period, oldest first."""
    try:
        raw = pd.read_csv(io.StringIO(text), usecols=["TIME_PERIOD", "OBS_VALUE"])
    except (ValueError, pd.errors.ParserError) as exc:
        raise ConnectorError(f"ecb: {series_id}: answer is not the expected CSV ({exc})") from exc
    if raw.empty:
        raise ConnectorError(f"ecb: {series_id}: no observations")
    try:
        index = [pd.Period(str(p)).to_timestamp() for p in raw["TIME_PERIOD"]]
    except (ValueError, TypeError) as exc:
        raise ConnectorError(f"ecb: {series_id}: unreadable period in the answer") from exc
    df = pd.DataFrame(
        {"value": pd.to_numeric(raw["OBS_VALUE"], errors="coerce").to_numpy()}, index=index
    )
    df.index.name = "date"
    return df.dropna().sort_index()


class EcbData:
    """ECB data portal (SDMX, keyless). A series id is "<dataflow>/<key>", for example
    EXR/D.USD.EUR.SP00.A (EUR/USD reference rate), FM/B.U2.EUR.4F.KR.MRR_FR.LEV (main
    refinancing rate), ICP/M.U2.N.000000.4.ANR (euro area inflation, annual rate)."""

    name = "ecb"

    def series(self, series_id: str, days: int = 400) -> pd.DataFrame:
        if not SERIES_ID.match(series_id or ""):
            raise ConnectorError(f"ecb: {series_id!r} is not a series id like EXR/D.USD.EUR.SP00.A")
        flow, key = series_id.split("/", 1)
        text = get_text(
            ECB_URL.format(flow=flow, key=key),
            {"lastNObservations": max(1, min(days, 5000)), "format": "csvdata"},
        )
        return parse_sdmx_csv(text, series_id)
