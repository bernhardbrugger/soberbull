"""The lab for one stock: its stored history taken apart and simple guesses tested on the past.

Built from the prices already stored (no request, no quota). Everything describes the past:
what share of the daily movement is slow trend, weekday pattern or noise (against what pure noise
shows), and whether any simple model beats "tomorrow is like today" on days it never saw, with
the luck of shuffled histories and the number of models tried counted. The lab names a model that
beat the baseline only when luck alone rarely reaches its score. It is never a forecast to act on.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

import pandas as pd

from . import profile as profile_mod
from .analytics import backtest as bt
from .analytics import timeseries as ts
from .readable import signed
from .store import Store

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
PLAIN = {
    "drift": "guesses that tomorrow moves like the average of the last 60 days",
    "carry": "guesses that tomorrow follows (or reverses) yesterday's move, as it did over the "
    "last 120 days",
    "habit": "guesses that a weekday moves like the same weekday did over the last 52 weeks",
}
PLAIN_AHEAD = {
    "drift": "guesses that each of the coming days moves like the average of the last 60 days",
    "carry": "guesses that yesterday's pull carries on and fades, as measured over the last "
    "120 days",
    "habit": "guesses that each coming weekday moves like it did over the last 52 weeks",
}


@dataclass
class LabReport:
    symbol: str
    provider: str
    close: pd.Series
    decomposition: ts.Decomposition | None = None
    walk: ts.WalkForward | None = None
    week: ts.WalkForward | None = None  # the same models, guessing the next five days
    backtest: bt.Backtest | None = None
    fan: pd.DataFrame = field(default_factory=pd.DataFrame)
    bullets: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)

    def render(self) -> str:
        out = [f"Lab: {self.symbol} (a description of the past, not a forecast)", ""]
        out += [f"- {b}" for b in self.bullets]
        if self.gaps:
            out += ["", "Missing:"] + [f"- {g}" for g in self.gaps]
        return "\n".join(out)


def _weekday_bullet(d: ts.Decomposition) -> str:
    best = max(d.weekday, key=lambda k: d.weekday[k])
    worst = min(d.weekday, key=lambda k: d.weekday[k])
    verdict = (
        f"unlikely to be luck (p = {d.weekday_p:.3f})"
        if d.weekday_p < 0.05
        else f"not distinguishable from luck (p = {d.weekday_p:.2f})"
    )
    top = f"{DAYS[best]} averaged {signed(d.weekday[best] * 100, 2)}%"
    low = f"{DAYS[worst]} {signed(d.weekday[worst] * 100, 2)}%"
    return f"The weekday pattern is {verdict}: {top} against the overall day, {low}."


def _models_bullets(w: ts.WalkForward, week: ts.WalkForward | None) -> list[str]:
    tests = [w] + ([week] if week else [])
    k = sum(len(t.results) for t in tests)  # every guess that was tried
    scope = f"{w.days} days no model had seen ({w.first:%Y-%m-%d} to {w.last:%Y-%m-%d})"
    ahead = "tomorrow and the next five days" if week else "tomorrow"
    won = [(t, m) for t in tests for m in t.results if m.beats]
    if not won:
        return [
            f"Tested on {scope}, for {ahead}: none of the {k} simple guesses beat "
            "'tomorrow is like today' (no change) once luck is counted. That is the usual "
            "result for prices."
        ]
    out = [f"Tested on {scope}, for {ahead}, {len(won)} of {k} guesses beat the baseline:"]
    for t, m in won:
        when = "tomorrow" if t.horizon == 1 else f"the next {t.horizon} days"
        out.append(
            f"{m.name} for {when}: {m.skill * 100:.1f}% less squared error than the baseline; "
            f"shuffled histories reach that in {m.luck * 100:.1f}% of tries (about "
            f"{m.adjusted * 100:.0f}% counting all {k} guesses). A pattern that held in the past, "
            "not a promise."
        )
    return out


def _backtest_bullets(b: bt.Backtest) -> list[str]:
    k = len(b.rules)
    out = [
        f"Backtested {k} simple rules over {b.days} days "
        f"({b.first:%Y-%m-%d} to {b.last:%Y-%m-%d}), "
        f"after a cost of {b.cost * 100:.1f}% per switch: buying and holding made "
        f"{signed(b.hold.total * 100, 0)}% with a worst fall of {b.hold.worst_fall * 100:.0f}%."
    ]
    held_up = [o for o in b.rules if o.holds]
    ahead = [o for o in b.rules if o.total > b.hold.total]
    if held_up:
        names = ", ".join(o.name for o in held_up)
        out.append(
            f"{len(held_up)} of {k} held up ({names}): ahead of buying and holding, ahead in both "
            "halves of the period, and random timing with the same days in and out rarely does "
            f"as well, counting all {k} rules. That was one history, once; it is not a promise."
        )
    elif ahead:
        out.append(
            f"{len(ahead)} of {k} earned more than buying and holding, but none passed all three "
            "tests (ahead in both halves; random timing rarely as good; counting all "
            f"{k} rules). Luck is not ruled out."
        )
    else:
        out.append(f"None of the {k} rules earned more than buying and holding after costs.")
    falls = [o.worst_fall for o in b.rules]
    out.append(
        f"Staying out part of the time gave the rules worst falls from {min(falls) * 100:.0f}% to "
        f"{max(falls) * 100:.0f}%, against {b.hold.worst_fall * 100:.0f}% for holding; whether "
        "a smaller fall is worth a lower return is yours to judge."
    )
    return out


def build(store: Store, prof: profile_mod.Profile, symbol: str) -> LabReport | None:
    """The report from stored prices, or None when no price of the symbol is stored at all."""
    r = profile_mod.resolve(prof, symbol)
    bars = store.bars_as_of(r.provider, r.symbol)
    close = bars["close"][bars["close"] > 0].dropna()
    if close.empty:
        return None
    rep = LabReport(r.symbol, r.provider, close)
    first, last = close.index[0], close.index[-1]
    rep.bullets.append(
        f"{len(close)} stored days of {r.symbol}, {first:%Y-%m-%d} to {last:%Y-%m-%d} "
        f"({r.provider})."
    )
    if len(close) < ts.MIN_BARS:
        rep.gaps.append(
            f"Only {len(close)} days of prices are stored; the lab needs {ts.MIN_BARS} to say "
            "anything that is not noise. Fetch a longer history (Refresh data) and come back."
        )
        return rep
    d = rep.decomposition = ts.decompose(close)
    if d.shares:
        rep.bullets.append(
            f"Of the daily ups and downs, about {d.shares['trend'] * 100:.0f}% is a slow trend "
            f"(pure noise shows about {d.noise_trend_share * 100:.0f}% too), "
            f"{d.shares['weekday'] * 100:.0f}% a weekday pattern and "
            f"{d.shares['noise'] * 100:.0f}% noise."
        )
    if d.weekday:
        rep.bullets.append(_weekday_bullet(d))
    week = ts.walk_forward(close, horizon=ts.HORIZON, tried=ts.TRIES)  # every guess is counted
    rep.walk = ts.walk_forward(close, tried=ts.TRIES if week else len(ts.MODELS))
    rep.week = week if rep.walk else None
    if rep.walk is None:
        rep.gaps.append(
            f"Fewer than {ts.MIN_TEST} days are left to test the models on after they have had "
            "their start-up history; a longer history unlocks the test."
        )
    else:
        rep.bullets += _models_bullets(rep.walk, rep.week)
    rep.backtest = bt.run(close, 365 if d.period == 7 else 252)
    if rep.backtest is None:
        rep.gaps.append(
            f"A backtest needs {bt.WARMUP + 1 + bt.MIN_DAYS} stored days ({bt.WARMUP + 1} for the "
            f"rules to get started and {bt.MIN_DAYS} to judge them); a longer history unlocks it."
        )
    else:
        rep.bullets += _backtest_bullets(rep.backtest)
    rep.fan = ts.fan(close)
    if not rep.fan.empty:
        row = rep.fan.iloc[-1]
        rep.bullets.append(
            f"In {ts.HORIZON} days the middle 80% of this stock's own past changes would put it "
            f"between {row['lo']:,.2f} and {row['hi']:,.2f}, around today's {row['mid']:,.2f}: "
            "the spread history shows, not a forecast."
        )
    return rep


def record_looks(store: Store, rep: LabReport, now: datetime | None = None) -> int:
    """Every question the lab answered is a look; put them into the ledger of looks."""
    if rep.decomposition is None:
        return 0
    through = f"{rep.close.index[-1]:%Y-%m-%d}"
    rows = [
        {
            "key": f"lab:weekday:{rep.symbol}", "symbol": rep.symbol,
            "label": "Lab: is there a weekday pattern", "horizon": 1,
            "n": len(rep.close) - 1, "mean": max(rep.decomposition.weekday.values(), default=0.0),
            "p_value": rep.decomposition.weekday_p, "data_through": through,
        }
    ]  # fmt: skip
    if rep.walk is not None:
        rows += [
            {
                "key": f"lab:{m.key}:{rep.symbol}", "symbol": rep.symbol,
                "label": f"Lab: does '{m.name}' beat tomorrow-is-like-today", "horizon": 1,
                "n": rep.walk.days, "mean": m.skill, "p_value": m.luck, "data_through": through,
            }
            for m in rep.walk.results
        ]  # fmt: skip
    if rep.week is not None:
        rows += [
            {
                "key": f"lab:{m.key}:week:{rep.symbol}", "symbol": rep.symbol,
                "label": f"Lab: does '{m.name}' beat no-change over {ts.HORIZON} days",
                "horizon": ts.HORIZON, "n": rep.week.days, "mean": m.skill, "p_value": m.luck,
                "data_through": through,
            }
            for m in rep.week.results
        ]  # fmt: skip
    if rep.backtest is not None:
        rows += [
            {
                "key": f"lab:rule:{o.key}:{rep.symbol}", "symbol": rep.symbol,
                "label": f"Lab: does '{o.name}' beat buy and hold", "horizon": 1,
                "n": rep.backtest.days, "mean": o.total - rep.backtest.hold.total,
                "p_value": 1.0 if o.luck is None else o.luck, "data_through": through,
            }
            for o in rep.backtest.rules
        ]  # fmt: skip
    stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
    return store.log_hypotheses(rows, stamp)
