"""The move report: the numbers behind "Why did it move?", ready to be drawn and listed.

`explain.Brief` answers one question per line. This module adds what makes a move readable at a
glance: the price against its benchmark and peers around the day, how much of the move the
benchmark accounts for, and what everything else you follow did on the same day (was it broad or
specific?). It reads the bars the question has just stored, so it asks no source again and costs
no quota. Everything describes the past; a headline near a move is timing, never a cause.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import profile as profile_mod
from .explain import Brief
from .readable import signed
from .store import Store

BEFORE, AFTER = 30, 14  # bars drawn before and after the day
USUAL = 60  # bars that say what an ordinary day looks like
UNUSUAL_Z = 2.0
BROAD = 0.6  # share of followed names that moved the same way for "broad"
MAX_FOLLOWED = 40


@dataclass
class Mover:
    symbol: str
    ret: float
    z: float | None
    subject: bool = False


@dataclass
class Report:
    symbol: str
    day: pd.Timestamp
    ret: float
    z: float | None
    close: pd.Series
    volume: pd.Series | None = None
    bench_name: str = ""
    bench: pd.Series | None = None
    peers: pd.Series | None = None
    movers: list[Mover] = field(default_factory=list)
    expected: float | None = None  # the part of the move the benchmark accounts for
    beta: float | None = None
    bullets: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)  # what is missing, each with one next step


def _bars(store: Store, provider: str, symbol: str) -> pd.DataFrame:
    df = store.bars_as_of(provider, symbol)
    return df[df["close"] > 0]


def day_move(df: pd.DataFrame, day: pd.Timestamp) -> tuple[float, float | None] | None:
    """A day's return and that return in units of the symbol's usual daily swing (or None when
    the history is too short to say what usual is)."""
    rets = df["close"].pct_change().dropna()
    if day not in rets.index:
        return None
    ret = float(rets.loc[day])
    prior = rets[rets.index < day].tail(USUAL)
    sd = float(prior.std()) if len(prior) >= 20 else 0.0
    return ret, (ret / sd if sd > 0 else None)


def followed(prof: profile_mod.Profile, r: profile_mod.Resolved) -> list[str]:
    """Everything you follow, with the subject's benchmark and peers, each once."""
    names = [*prof.symbols, *(s for m in prof.watchlists.values() for s in m)]
    names += [x for x in (r.benchmark, *r.peers) if x]
    return list(dict.fromkeys(n.upper() for n in names if n.upper() != r.symbol))[:MAX_FOLLOWED]


def _rebased(close: pd.Series, index: pd.Index) -> pd.Series | None:
    aligned = close.reindex(index).ffill().dropna()
    return aligned / float(aligned.iloc[0]) * 100 if len(aligned) >= 2 else None


def _window(df: pd.DataFrame, day: pd.Timestamp) -> pd.DataFrame:
    pos = int(df.index.searchsorted(day))
    return df.iloc[max(0, pos - BEFORE) : pos + AFTER + 1]


def _breadth(movers: list[Mover], ret: float) -> tuple[int, int, int]:
    """(same way, same way and unusual, all) among the others with data that day."""
    others = [m for m in movers if not m.subject]
    same = [m for m in others if m.ret * ret > 0]
    big = [m for m in same if m.z is not None and abs(m.z) >= UNUSUAL_Z]
    return len(same), len(big), len(others)


def _bullets(rep: Report, brief: Brief, history: pd.Series) -> list[str]:
    word = "fell" if rep.ret < 0 else "rose"
    size = f"{rep.symbol} {word} {abs(rep.ret) * 100:.1f}% on {rep.day:%Y-%m-%d}"
    if rep.z is not None:
        kind = "fall" if rep.ret < 0 else "rise"
        extreme = rep.ret <= history.min() if rep.ret < 0 else rep.ret >= history.max()
        size += (
            f" ({abs(rep.z):.1f} typical daily moves {'down' if rep.ret < 0 else 'up'}; "
            f"{'the biggest' if extreme else 'not the biggest'} {kind} in "
            f"{len(history)} stored days)"
        )
    out = [size + "."]
    if rep.expected is not None and rep.bench_name:
        bench = signed(_bench_ret(rep) * 100, 1)
        if abs(rep.expected) < 0.0005:
            out.append(
                f"{rep.bench_name} moved {bench}%, but with beta {rep.beta:.2f} that implies "
                f"hardly any move for {rep.symbol}: the market explains none of this move."
            )
        elif rep.expected * rep.ret <= 0:
            out.append(
                f"{rep.bench_name} moved {bench}%, which with beta {rep.beta:.2f} would normally "
                f"take {rep.symbol} {signed(rep.expected * 100, 1)}%: the other way, so the "
                "market explains none of this move."
            )
        else:
            share = min(rep.expected / rep.ret, 1.0)
            out.append(
                f"{rep.bench_name} moved {bench}%: with beta {rep.beta:.2f} that accounts for "
                f"{share * 100:.0f}% of the move ({signed(rep.expected * 100, 1)} points); "
                f"{signed((rep.ret - rep.expected) * 100, 1)} points are left over."
            )
    same, big, total = _breadth(rep.movers, rep.ret)
    if total >= 3:
        biggest = sorted(
            (m for m in rep.movers if not m.subject and m.ret * rep.ret > 0),
            key=lambda m: abs(m.ret),
            reverse=True,
        )[:3]
        names = ", ".join(f"{m.symbol} {signed(m.ret * 100, 1)}%" for m in biggest)
        kind = "broad" if same / total >= BROAD else "narrow"
        out.append(
            f"Of {total} other names you follow with data that day, {same} moved the same way "
            f"({big} of them unusually): that is {kind}." + (f" Biggest: {names}." if names else "")
        )
    vol = next((f.data.get("volume_ratio") for f in brief.findings if f.kind == "volume"), None)
    if isinstance(vol, float) and np.isfinite(vol):
        out.append(f"Trading was {vol:.1f}× its usual volume.")
    n_news, n_fil = len(brief.news), len(brief.filings)
    if n_news or n_fil:
        out.append(
            f"{n_news} headline{'' if n_news == 1 else 's'} and {n_fil} filing"
            f"{'' if n_fil == 1 else 's'} sit around that day (below). They show timing only: "
            "nothing here says which of them, if any, moved the price."
        )
    return out


def _bench_ret(rep: Report) -> float:
    if rep.bench is None or rep.expected is None or not rep.beta:
        return 0.0
    return rep.expected / rep.beta


def build(
    store: Store, prof: profile_mod.Profile, r: profile_mod.Resolved, brief: Brief
) -> Report | None:
    """The report for the day of `brief`, from the bars stored by the question itself."""
    df = _bars(store, r.provider, r.symbol)
    got = day_move(df, brief.day)
    if got is None:
        return None
    ret, z = got
    win = _window(df, brief.day)
    vol = win["volume"] if (win["volume"].fillna(0) > 0).any() else None
    rep = Report(r.symbol, brief.day, ret, z, win["close"], vol)
    market = next((f.data for f in brief.findings if f.kind == "market"), None)
    if r.benchmark:
        bdf = _bars(store, r.provider, r.benchmark)
        rep.bench_name = r.benchmark
        rep.bench = _rebased(bdf["close"], win.index) if len(bdf) else None
        if market:
            rep.expected, rep.beta = market.get("expected"), market.get("beta")
    else:
        rep.gaps.append(
            "No benchmark is set, so the move cannot be split into market and the rest. "
            'Name one on the Profile page (for example benchmark = "SPY").'
        )
    peer_lines = []
    for p in r.peers:
        pdf = _bars(store, r.provider, p)
        line = _rebased(pdf["close"], win.index) if len(pdf) else None
        if line is not None:
            peer_lines.append(line)
    if peer_lines:
        rep.peers = pd.concat(peer_lines, axis=1).median(axis=1)
    rep.movers = [Mover(r.symbol, ret, z, True)]
    for sym in followed(prof, r):
        provider = profile_mod.resolve(prof, sym).provider
        if sym in (r.benchmark, *r.peers):
            provider = r.provider
        other = day_move(_bars(store, provider, sym), brief.day)
        if other is not None:
            rep.movers.append(Mover(sym, other[0], other[1]))
    if len(rep.movers) < 4:
        rep.gaps.append(
            "Too few of the names you follow have prices for that day to say whether the move "
            "was broad. Add symbols or a watchlist on the Profile page and fetch their prices."
        )
    if r.news == "none" and not brief.news:
        rep.gaps.append(
            f"No headline source is set for {r.symbol}, so no headlines are listed. Set "
            'news = "gdelt" (free, no key) for it on the Profile page to see what was published.'
        )
    rep.bullets = _bullets(rep, brief, df["close"].pct_change().dropna())
    return rep
