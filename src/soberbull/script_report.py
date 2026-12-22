"""Judge one of your scripts on one stored price history, by the lab's own yardstick.

The script only decides when to hold (see `script_runner.py`). soberbull does the judging, the same
way it judges the six rules: after a cost for every switch, next to buying and holding, with luck
from random timing, with both halves of the period, and with the number of things tried counted.
Every edit of a script is a new thing tried, and so is every script on the same symbol, so the more
you try, the harder it is to pass."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd

from . import lab_scripts
from . import profile as profile_mod
from .analytics import backtest as bt
from .script_runner import Checked, run_checked
from .store import Store

COLUMNS = ["open", "high", "low", "close", "volume"]


@dataclass
class ScriptReport:
    symbol: str
    name: str
    sha: str
    checked: Checked | None = None
    backtest: bt.Backtest | None = None
    trials: int = 1
    gap: str = ""

    @property
    def outcome(self) -> bt.Outcome | None:
        return self.backtest.rules[0] if self.backtest and self.backtest.rules else None

    @property
    def clean(self) -> bool:
        """No sign of peeking or of an answer that changes between runs."""
        c = self.checked
        return c is not None and c.moved == 0 and not c.second_error

    @property
    def holds(self) -> bool:
        o = self.outcome
        return bool(o and o.holds and self.clean)

    @property
    def key(self) -> str:
        return f"lab:script:{self.name}-{self.sha}:{self.symbol}"


def _trials(store: Store, symbol: str, key: str) -> int:
    seen = {
        r["key"]
        for r in store.hypotheses_since("2000-01-01")
        if r["key"].startswith("lab:script:") and r["key"].endswith(f":{symbol}")
    }
    return len(seen | {key})


def judge(store: Store, prof: profile_mod.Profile, symbol: str, name: str) -> ScriptReport | None:
    """The report for script `name` on `symbol`, or None when no price of it is stored. Runs the
    script (a few times, see `run_checked`): this can take a while."""
    code = lab_scripts.read(name)
    r = profile_mod.resolve(prof, symbol)
    bars = store.bars_as_of(r.provider, r.symbol).reindex(columns=COLUMNS)
    frame = bars[bars["close"] > 0].dropna(subset=["close"])
    if frame.empty:
        return None
    rep = ScriptReport(r.symbol, lab_scripts.clean_name(name), lab_scripts.sha(code))
    need = bt.WARMUP + 1 + bt.MIN_DAYS
    if len(frame) < need:
        rep.gap = (
            f"A backtest needs {need} stored days and {r.symbol} has {len(frame)}; a longer "
            "history unlocks it. Your script was not run."
        )
        return rep
    rep.checked = run_checked(code, frame.fillna(0.0))
    if rep.checked.answer.positions is None:
        return rep
    weekend = pd.DatetimeIndex(frame.index).dayofweek >= 5
    rep.trials = _trials(store, r.symbol, rep.key)
    held = rep.checked.answer.positions
    rep.backtest = bt.run(
        frame["close"],
        365 if weekend.mean() > 0.1 else 252,
        own={rep.name: (rep.name, "your script's positions", held)},
        trials=rep.trials,
    )
    if rep.outcome is not None and not rep.clean:
        rep.outcome.holds = False  # a script that peeks never holds up, whatever its numbers
    return rep


def record_look(store: Store, rep: ScriptReport, now: datetime | None = None) -> int:
    """The judged script is a look in the ledger of looks (the same script on the same data counts
    once); returns how many were new."""
    o, b = rep.outcome, rep.backtest
    if o is None or b is None:
        return 0
    row = {
        "key": rep.key, "symbol": rep.symbol,
        "label": f"Lab: does your script '{rep.name}' beat buy and hold", "horizon": 1,
        "n": b.days, "mean": o.total - b.hold.total,
        "p_value": 1.0 if o.luck is None else o.luck,
        "data_through": f"{b.last:%Y-%m-%d}",
    }  # fmt: skip
    stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
    return store.log_hypotheses([row], stamp)
