"""Daily questions: your own yes or no about the next close, and how often you were right.

The question is always the same: "Will it close higher on the next trading day than on its last
stored close?" You answer yes or no; the answer is kept with that close and never changed. It is
settled later from the stored prices, so nothing here predicts anything: the program asks, you
guess, the prices decide. A flat close counts as "not higher".

The score is shown with what chance alone would give: a coin flip is right half of the time, and
saying Yes every time scores the share of days the price went up. With few answers a rate
means very little, so the page says how many are needed before it says anything.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pandas as pd

from . import morning
from . import profile as profile_mod
from .analytics.timeseries import binomial_two_sided
from .store import Store

STALE_DAYS = 4  # a last close older than this (a long weekend) is no question for today
MIN_ANSWERS = 20  # below this a hit rate is not worth reading
MAX_SYMBOLS = 20
ANSWERS = ("yes", "no")


@dataclass(frozen=True)
class Question:
    """What can be answered now for one stock, or why not."""

    symbol: str
    day: str = ""  # the last stored complete close
    close: float | None = None
    answered: str = ""  # your answer when it is already given
    reason: str = ""  # why it cannot be asked (no prices, stale prices)

    @property
    def open(self) -> bool:
        return bool(self.day) and not self.answered and not self.reason


@dataclass(frozen=True)
class Call:
    """One kept answer and what the prices did afterwards."""

    id: int
    symbol: str
    asked_day: str
    close: float
    answer: str
    next_day: str = ""
    next_close: float | None = None

    @property
    def settled(self) -> bool:
        return self.next_close is not None

    @property
    def went_up(self) -> bool | None:
        return None if self.next_close is None else self.next_close > self.close

    @property
    def hit(self) -> bool | None:
        up = self.went_up
        return None if up is None else up == (self.answer == "yes")

    @property
    def change(self) -> float | None:
        return None if self.next_close is None else self.next_close / self.close - 1


@dataclass(frozen=True)
class Score:
    settled: int
    hits: int
    open: int
    up_share: float  # of the settled ones, how many went up
    p_value: float | None  # chance of a score at least this far from half, by luck alone

    @property
    def rate(self) -> float | None:
        return self.hits / self.settled if self.settled else None

    @property
    def enough(self) -> bool:
        return self.settled >= MIN_ANSWERS


def score(calls: list[Call]) -> Score:
    done = [c for c in calls if c.settled]
    hits = sum(bool(c.hit) for c in done)
    ups = sum(bool(c.went_up) for c in done)
    return Score(
        settled=len(done),
        hits=hits,
        open=len(calls) - len(done),
        up_share=ups / len(done) if done else 0.0,
        p_value=binomial_two_sided(hits, len(done)) if done else None,
    )


def symbols_of(prof: profile_mod.Profile) -> list[str]:
    """The stocks that get a question: what you hold, then what you watch."""
    seen = dict.fromkeys(prof.portfolio.positions)
    for members in prof.watchlists.values():
        seen.update(dict.fromkeys(m.upper() for m in members))
    return list(seen)[:MAX_SYMBOLS]


def _closes(store: Store, prof: profile_mod.Profile, sym: str, now: datetime) -> pd.Series | None:
    close, _, _ = morning.symbol_closes(store, prof, sym, now)
    return close


def questions(store: Store, prof: profile_mod.Profile, now: datetime) -> list[Question]:
    out = []
    answered = {(c["symbol"], c["asked_day"]): c["answer"] for c in store.daily_for()}
    for sym in symbols_of(prof):
        close = _closes(store, prof, sym, now)
        if close is None or len(close) < 2:
            out.append(Question(sym, reason="no prices stored yet"))
            continue
        day = close.index[-1]
        age = (now.date() - day.date()).days
        if age > STALE_DAYS:
            out.append(Question(sym, reason=f"its last close is {age} days old: collect first"))
            continue
        key = f"{day:%Y-%m-%d}"
        out.append(Question(sym, key, float(close.iloc[-1]), answered.get((sym, key), "")))
    return out


def answer(
    store: Store, prof: profile_mod.Profile, symbol: str, choice: str, now: datetime
) -> Question:
    """Keep your answer to today's question for one stock. ValueError says why it cannot be kept."""
    sym = symbol.upper()
    if choice not in ANSWERS:
        raise ValueError("Answer yes or no.")
    if sym not in symbols_of(prof):
        raise ValueError(f"{sym} is not in your portfolio or on a watchlist.")
    q = next(q for q in questions(store, prof, now) if q.symbol == sym)
    if q.reason:
        raise ValueError(f"{sym}: {q.reason}.")
    if q.answered:
        raise ValueError(f"{sym}: you already answered {q.answered.upper()} for {q.day}.")
    store.daily_add(
        sym, q.day, q.close or 0.0, choice, now.astimezone(UTC).isoformat(timespec="seconds")
    )
    return Question(sym, q.day, q.close, choice)


def calls(
    store: Store, prof: profile_mod.Profile, now: datetime, symbol: str | None = None
) -> list[Call]:
    """The kept answers, newest first, each settled against the first close after its day."""
    out, cache = [], {}
    for row in store.daily_for(symbol):
        sym = row["symbol"]
        if sym not in cache:
            cache[sym] = _closes(store, prof, sym, now)
        series = cache[sym]
        later = None if series is None else series[series.index > pd.Timestamp(row["asked_day"])]
        nxt = (
            (f"{later.index[0]:%Y-%m-%d}", float(later.iloc[0]))
            if later is not None and len(later)
            else ("", None)
        )
        out.append(Call(row["id"], sym, row["asked_day"], row["close"], row["answer"], *nxt))
    return out


def score_words(s: Score) -> list[str]:
    """What the score says and does not say, in plain sentences."""
    if not s.settled:
        return ["Nothing settled yet: an answer is settled by the next close that is stored."]
    lines = [
        f"{s.hits} of {s.settled} settled answers were right ({s.hits / s.settled:.0%})"
        + (f"; {s.open} still waiting." if s.open else ".")
    ]
    lines.append(
        f"A coin flip is right half of the time. Saying Yes every time would have scored "
        f"{s.up_share:.0%} on these days, saying No every time {1 - s.up_share:.0%}."
    )
    if not s.enough:
        lines.append(
            f"Too few answers to say anything: from {MIN_ANSWERS} settled answers on, the page "
            "shows how often luck alone would do this well."
        )
    elif s.p_value is not None:
        lines.append(
            f"Guessing at random lands this far from half in {s.p_value:.0%} of runs of "
            f"{s.settled} answers. That is a description of luck, not a forecast, and it counts "
            "all your stocks together."
        )
    return lines


def daily_text(store: Store, prof: profile_mod.Profile, now: datetime, limit: int = 15) -> str:
    qs = questions(store, prof, now)
    done = calls(store, prof, now)
    lines = ["Daily question: will it close higher on the next trading day than its last close?"]
    for q in qs:
        if q.reason:
            lines.append(f"  {q.symbol:<8} not asked: {q.reason}")
        elif q.answered:
            lines.append(
                f"  {q.symbol:<8} {q.answered.upper():<3} kept for {q.day} (close {q.close:,.2f})"
            )
        else:
            lines.append(
                f"  {q.symbol:<8} open: close {q.close:,.2f} on {q.day}"
                f" -> `soberbull daily {q.symbol} yes|no`"
            )
    if not qs:
        lines.append("  No stocks yet: add a position or a watchlist to your profile.")
    lines += ["", *score_words(score(done))]
    for c in done[:limit]:
        result = "waiting" if not c.settled else ("right" if c.hit else "wrong")
        move = f" ({c.change * 100:+.1f}% on {c.next_day})" if c.change is not None else ""
        lines.append(f"  {c.asked_day} {c.symbol:<8} {c.answer.upper():<3} {result}{move}")
    lines.append("(your own guesses, settled by stored prices; not a forecast and not advice)")
    return "\n".join(lines)
