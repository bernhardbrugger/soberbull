"""What the widgets draw from: everything the Overview needs, read once per request.

The store is opened, the digest, the verdicts, what is coming up and the portfolio are worked out,
and the store is closed again. A widget only formats these; none of them opens the store itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from ... import commands, glance, journal, morning, readable, registry
from ... import profile as profile_mod
from ...analytics.compare import Compared, rebase
from ...store import Store
from ...store import default_path as store_path
from ..guard import PREFS

SIDE_MAX = 5  # lines in one chart that can still be told apart
SIDE_DAYS = 63  # about three months
MACRO_POINTS = 40


@dataclass
class DeskData:
    ctx: Any
    now: datetime
    prefs: dict
    specs: list
    ready: list
    prof: Any = None
    problem: str = ""  # a profile error, in words
    digest: Any = None
    info: str = ""
    glances: list = field(default_factory=list)
    ahead: list = field(default_factory=list)
    near: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # why the last collection failed, in words
    pview: Any = None
    attention: dict = field(default_factory=dict)  # source -> its newest stored board
    trends: list = field(default_factory=list)  # search interest per tracked term
    trend_terms: list = field(default_factory=list)  # the terms the profile tracks
    posts: list = field(default_factory=list)  # newest stored posts of the followed X accounts
    x_accounts: list = field(default_factory=list)  # the accounts the profile follows
    side: Compared | None = None  # your stocks on one scale, each 100 on the same day
    side_bench: str = ""  # the benchmark among those lines, if one is
    macro_lines: dict[str, list[float]] = field(default_factory=dict)  # series id -> values
    schedule: Any = None
    extra: dict = field(default_factory=dict)  # room for widgets that load their own data

    @property
    def rows(self) -> list:
        return self.digest.rows if self.digest else []

    @property
    def watched(self) -> list[str]:
        if self.prof is None:
            return []
        members = [s for m in self.prof.watchlists.values() for s in m]
        return list(dict.fromkeys(members + list(self.prof.symbols)))

    @property
    def hours_old(self) -> float | None:
        if self.digest and self.digest.last_run:
            return (self.now - datetime.fromisoformat(self.digest.last_run)).total_seconds() / 3600
        return None


def _side_by_side(st: Store, data: DeskData) -> None:
    """Up to five of your stocks (what you hold first) and the benchmark on one scale."""
    held = [h.symbol for h in data.pview.holdings] if data.pview else []
    listed = [r["symbol"] for r in data.rows]
    chosen = [s for s in dict.fromkeys(held + listed) if s in listed][:SIDE_MAX]
    if len(chosen) < 2:
        return
    lines = {}
    for sym in sorted(chosen, key=listed.index):  # a line keeps its colour when a price moves
        close, _, _ = morning.symbol_closes(st, data.prof, sym, data.now)
        if close is not None:
            lines[sym] = close
    bench = profile_mod.resolve(data.prof, chosen[0]).benchmark
    if bench and bench not in lines:
        close, _, _ = morning.symbol_closes(st, data.prof, bench, data.now)
        if close is not None:
            lines[bench] = close
            data.side_bench = bench
    if len(lines) >= 2:
        data.side = rebase(next(iter(lines)), lines, SIDE_DAYS)


def load(ctx) -> DeskData:
    """Read the store once and gather what the Overview's widgets show."""
    specs = registry.specs()
    data = DeskData(
        ctx=ctx,
        now=datetime.now(UTC),
        prefs=PREFS.get(),
        specs=specs,
        ready=[s for s in specs if not registry.missing_settings(s)],
        schedule=getattr(ctx.app.state, "schedule", None),
    )
    try:
        data.prof = ctx.prov.profile()
    except ValueError as exc:
        data.problem = f"Your profile has errors: {exc}"
    if not store_path().exists():
        return data
    st = Store(store_path())
    try:
        data.info = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in st.info().items())
        if data.prof is None:
            return data
        data.digest = morning.build(st, data.prof)
        data.glances = glance.glances(data.digest)
        for run in st.recent_runs(1):
            data.problems = [
                f"{readable.target_words(i['kind'], i['source'], i['target'])}: "
                f"{readable.failure_words(i['detail'])}"
                for i in st.run_items(run["id"])
                if i["status"] == "failed"
            ]
        views = journal.views(st, data.prof, data.now, "open")
        data.ahead = glance.coming_up(st, data.prof, views, data.now, data.schedule)
        data.near = glance.watch(views)
        if data.prof.portfolio.positions:
            data.pview, _ = commands.portfolio_state(st, data.prof, data.now)
        _side_by_side(st, data)
        for m in data.digest.macro:
            points = st.macro_latest(*registry.split_series(m["series"]), MACRO_POINTS)
            data.macro_lines[m["series"]] = [v for _, v in reversed(points)]
        data.trend_terms = [
            sid.partition(":")[2]
            for sid in data.prof.collect.macro
            if sid.startswith("google-trends:")
        ]
        for name in data.trend_terms:
            points = st.macro_latest("google-trends", name, 90)
            if points:
                values = [v for _, v in reversed(points)]  # oldest first
                week = values[-8] if len(values) >= 8 else None
                data.trends.append(
                    {
                        "id": name,
                        "term": name.replace("_", " "),
                        "values": values,
                        "date": points[0][0],
                        "latest": values[-1],
                        "week": week,
                    }
                )
        data.x_accounts = list(data.prof.collect.x)
        since = (data.now - timedelta(days=14)).isoformat(timespec="seconds")
        data.posts = st.posts_latest(12, since)
        for source in st.attention_sources():
            board = st.attention_latest(source, 10)
            if board:
                data.attention[source] = board
    finally:
        st.close()
    return data
