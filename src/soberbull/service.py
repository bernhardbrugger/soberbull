from __future__ import annotations

from . import profile as profile_mod
from .connectors import ConnectorError
from .explain import Brief, explain_move
from .providers import Providers


def explain_for(
    providers: Providers,
    symbol: str,
    date: str | None = None,
) -> tuple[profile_mod.Resolved, Brief]:
    """The brief for one symbol and day, using the profile for everything not given.

    Optional pieces that cannot be built (a missing key, say) become warnings in the brief."""
    prof = providers.profile()
    r = profile_mod.resolve(prof, symbol)
    warnings: list[str] = []
    news = None
    if r.news != "none":
        try:
            news = providers.news(r.news)
        except ConnectorError as exc:
            warnings.append(f"news disabled: {exc}")
    filings = None
    if r.filings:
        try:
            filings = providers.filings()
        except ConnectorError as exc:
            warnings.append(f"filings disabled: {exc}")
    store = providers.store() if prof.store is not False else None
    try:
        brief = explain_move(
            r.symbol,
            providers.prices(r.provider),
            day=date,
            benchmark=r.benchmark,
            peers=list(r.peers),
            news=news,
            query=r.query or r.symbol,
            filings=filings,
            store=store,
        )
    finally:
        if store is not None:
            store.close()
    brief.warnings = warnings + brief.warnings
    return r, brief
