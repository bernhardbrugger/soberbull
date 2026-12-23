from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib import metadata

from .connectors.base import ConnectorError
from .envvars import env_value, source_of

KINDS = (
    "prices", "news", "filings", "insiders", "scan", "events", "macro", "markets", "attention",
    "social", "fundamentals", "lookup", "channels", "calendar", "industry", "voices",
)  # fmt: skip
STATUSES = ("works", "experimental")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ENTRY_POINT_GROUP = "soberbull.connectors"
CALL_METHOD = {
    "prices": "daily",
    "news": "search",
    "filings": "search",
    "insiders": "trades",
    "scan": "filings_on",
    "events": "events",
    "macro": "series",
    "markets": "search",
    "attention": "snapshots",
    "social": "posts",
    "fundamentals": "overview",
    "lookup": "find",
    "channels": "send",
    "calendar": "releases",
    "industry": "industry",
    "voices": "voices",
}


@dataclass(frozen=True)
class ConnectorSpec:
    """What a source is, what it needs and what you agree to when you use it."""

    id: str
    kind: str
    title: str
    factory: Callable[[], object]
    terms: str
    needs: tuple[str, ...] = ()
    wants: tuple[str, ...] = ()  # used when set, but it works without
    limits: str = ""
    status: str = "works"
    homepage: str = ""
    change_as: str = "percent"  # macro series: show a change as "percent" or in "points"


_REGISTRY: dict[tuple[str, str], ConnectorSpec] = {}
_plugin_errors: list[str] = []
_loaded = False


def validate(spec: ConnectorSpec) -> None:
    if spec.kind not in KINDS:
        raise ValueError(f"connector {spec.id!r}: kind must be one of {', '.join(KINDS)}")
    if not ID_PATTERN.match(spec.id):
        raise ValueError(f"connector id {spec.id!r}: lowercase letters, digits and '-', max 40")
    if not spec.title.strip() or not spec.terms.strip():
        raise ValueError(f"connector {spec.id!r}: title and terms are required")
    if spec.status not in STATUSES:
        raise ValueError(f"connector {spec.id!r}: status must be one of {', '.join(STATUSES)}")
    if not callable(spec.factory):
        raise ValueError(f"connector {spec.id!r}: factory must be callable")


def register(spec: ConnectorSpec) -> None:
    validate(spec)
    key = (spec.kind, spec.id)
    if key in _REGISTRY:
        raise ValueError(f"{spec.kind} connector {spec.id!r} is already registered")
    _REGISTRY[key] = spec


def reset() -> None:
    """Forget everything (for tests)."""
    global _loaded
    _REGISTRY.clear()
    _plugin_errors.clear()
    _loaded = False


def load_plugins() -> None:
    """Add connectors from installed packages that declare the `soberbull.connectors` entry point.
    A plugin that fails to load or register is reported, never fatal."""
    for ep in metadata.entry_points(group=ENTRY_POINT_GROUP):
        try:
            loaded = ep.load()
            found: Iterable[ConnectorSpec] = (
                [loaded] if isinstance(loaded, ConnectorSpec) else loaded
            )
            for spec in found:
                register(spec)
        except Exception as exc:  # a third-party plugin must not break the platform
            _plugin_errors.append(f"{ep.name}: {type(exc).__name__}: {exc}")


def ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from .connectors import builtin

    builtin.register_all()
    load_plugins()


def plugin_errors() -> list[str]:
    ensure_loaded()
    return list(_plugin_errors)


def specs(kind: str | None = None) -> list[ConnectorSpec]:
    ensure_loaded()
    return sorted(
        (s for s in _REGISTRY.values() if kind in (None, s.kind)),
        key=lambda s: (KINDS.index(s.kind), s.id),
    )


def get(kind: str, connector_id: str) -> ConnectorSpec:
    ensure_loaded()
    try:
        return _REGISTRY[(kind, connector_id)]
    except KeyError:
        known = ", ".join(s.id for s in specs(kind)) or "none"
        raise ConnectorError(
            f"unknown {kind} connector {connector_id!r} (known: {known})"
        ) from None


DEFAULT_MACRO_SOURCE = "ecb"
SERIES_NAME = re.compile(r"^[A-Za-z0-9_./()'+&,-]{1,200}$")
# FRED series that are rates, spreads or percentages: their changes read better in points
POINT_SERIES = re.compile(
    r"^(DGS\w+|DTB\w+|T\d+Y\w*|DFF|DFEDTAR\w+|FEDFUNDS|IORB|UNRATE|BAML\w+|MORTGAGE\d+US|NFCI|"
    r"TB3MS|GS\d+|DAAA|DBAA|CIVPART|EMRATIO)$"
)


def change_as(source: str, name: str) -> str:
    """How a change of this series is shown: "points" for rates, spreads and indices, else
    "percent". A source may say "auto" and let the series name decide."""
    for s in specs("macro"):
        if s.id == source:
            if s.change_as == "auto":
                return "points" if POINT_SERIES.match(name.upper()) else "percent"
            return s.change_as
    return "percent"


def split_series(series_id: str) -> tuple[str, str]:
    """A macro series id is "source:series" (nyfed:SOFR, treasury:10Y-2Y, fng:crypto,
    wikipedia:Micron_Technology); without a source it is an ECB series (EXR/D.USD.EUR.SP00.A)."""
    head, sep, rest = series_id.partition(":")
    if sep and ID_PATTERN.match(head):
        return head, rest
    return DEFAULT_MACRO_SOURCE, series_id


def series_id_problem(series_id: object) -> str | None:
    """Why a macro series id from a profile or a command is not usable, or None."""
    from .connectors.osint import SERIES_ID

    if not isinstance(series_id, str):
        return "must be text"
    source, name = split_series(series_id)
    known = {s.id for s in specs("macro")}
    if source not in known:
        return f"unknown source {source!r} (known: {', '.join(sorted(known))})"
    if source == DEFAULT_MACRO_SOURCE and ":" not in series_id:
        return None if SERIES_ID.match(name) else "an ECB series looks like EXR/D.USD.EUR.SP00.A"
    if source == "google-trends":
        from .connectors.trends import TERM

        return (
            None
            if TERM.match(name)
            else (
                "a search term like Micron_Technology (letters and digits, underscores for spaces, "
                "no commas)"
            )
        )
    return None if SERIES_NAME.match(name) else "the series name has unusual characters"


def missing_settings(spec: ConnectorSpec) -> list[str]:
    return [name for name in spec.needs if not env_value(name)]


def create(kind: str, connector_id: str):
    spec = get(kind, connector_id)
    missing = missing_settings(spec)
    if missing:
        raise ConnectorError(f"{kind}/{connector_id}: set {', '.join(missing)} first")
    return spec.factory()


def check_instance(spec: ConnectorSpec, instance: object) -> list[str]:
    """Problems with a connector object, for the conformance test and for plugin authors."""
    problems = []
    if not getattr(instance, "name", ""):
        problems.append("object has no `name`")
    if not callable(getattr(instance, CALL_METHOD[spec.kind], None)):
        problems.append(f"{spec.kind} connectors need a `{CALL_METHOD[spec.kind]}` method")
    return problems


def format_connectors(items: list[ConnectorSpec], verbose: bool = False) -> str:
    if not items:
        return "No connectors."
    lines: list[str] = []
    kind = None
    for s in items:
        if s.kind != kind:
            kind = s.kind
            lines += ["", f"{kind}:"] if lines else [f"{kind}:"]
        miss = missing_settings(s)
        where = sorted({source_of(n) or "" for n in s.needs} - {""})
        state = (
            f"needs {', '.join(miss)}"
            if miss
            else "ready" + (f" ({', '.join(where)})" if where else "")
        )
        flag = " [experimental]" if s.status != "works" else ""
        lines.append(f"  {s.id:<14} {state:<30} {s.title}{flag}")
        if verbose:
            lines.append(f"      terms:  {s.terms}")
            if s.limits:
                lines.append(f"      limits: {s.limits}")
    return "\n".join(lines)
