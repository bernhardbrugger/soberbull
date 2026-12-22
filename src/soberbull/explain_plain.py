"""The answer to "Why did it move?" in plain words.

`explain.Brief` carries exact findings (z-scores, beta, DTW paths) with a technical sentence each.
This module reads the numbers in those findings and writes what a person would say instead: a
headline, then one short sentence per question ("Was it big?", "Was it the market?", "Did its
peers follow?"). The technical sentence stays available as the tooltip of each line and as the
text beneath, so nothing is hidden. Everything is a description of the past; nothing here names
a cause or predicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .explain import Brief, Finding
from .readable import move_words


@dataclass
class Point:
    question: str  # "Was it the market?"
    answer: str  # one sentence
    tip: str = ""  # the technical wording of the same finding


@dataclass
class Story:
    headline: str
    points: list[Point] = field(default_factory=list)


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:+.{digits}f}%".replace("-", "−")


def _size(f: Finding, symbol: str, day: str) -> tuple[str, Point]:
    d = f.data
    ret, z, pct = d.get("ret", 0.0), d.get("z"), d.get("percentile")
    verb = "rose" if ret >= 0 else "fell"
    words, _ = move_words(z if isinstance(z, float) and z == z else None)
    headline = f"{symbol} {verb} {abs(ret) * 100:.1f}% on {day}: {words}."
    if isinstance(pct, float):
        rank = (
            "bigger than every one of its earlier daily moves in the window"
            if pct >= 0.995
            else f"bigger than {pct * 100:.0f}% of its earlier daily moves in the window"
        )
        answer = f"Measured against how much it normally swings, this is {words}: {rank}."
    else:
        answer = f"Measured against how much it normally swings, this is {words}."
    return headline, Point("Was it a big move?", answer, f.text)


def _volume(f: Finding) -> Point:
    ratio = f.data.get("volume_ratio", 1.0)
    if ratio < 0.7:
        answer = f"Fewer shares changed hands than usual ({ratio:.1f}× the usual volume)."
    elif ratio < 1.5:
        answer = f"About the usual amount of trading ({ratio:.1f}× the usual volume)."
    elif ratio < 3:
        answer = f"Much more trading than usual ({ratio:.1f}× the usual volume)."
    else:
        answer = f"Far more trading than usual ({ratio:.1f}× the usual volume)."
    return Point("Was there unusual trading?", answer, f.text)


def _market(f: Finding, bench: str, symbol: str, ret: float | None) -> Point:
    d = f.data
    b = bench or "its benchmark"
    moved, expected = d.get("benchmark_ret"), d.get("expected")
    if moved is None or expected is None or ret in (None, 0):
        return Point("Was it the market?", f.text, f.text)
    lead = f"{b} moved {_pct(moved)}, which would normally take {symbol} about {_pct(expected)}."
    if expected * ret <= 0:
        answer = f"{lead} It went the other way, so this move looks specific to {symbol}."
    else:
        share = expected / ret
        if share >= 1.5:
            answer = f"{lead} It moved less than that, so the market does not account for it."
        elif share >= 0.6:
            answer = (
                f"{lead} That is most of what happened: the move is largely in line with the "
                "market."
            )
        elif share >= 0.25:
            answer = f"{lead} That is only part of it; the rest is specific to {symbol}."
        else:
            answer = f"{lead} That is little of it: the move is mostly specific to {symbol}."
    return Point(
        "Was it the market?",
        answer,
        f"{f.text} (Beta is how strongly the stock normally follows its benchmark.)",
    )


def _peers(f: Finding, ret: float | None) -> Point:
    moves: dict = f.data.get("peer_moves") or {}
    med = f.data.get("median")
    listed = ", ".join(f"{k} {_pct(v)}" for k, v in moves.items())
    if med is None or ret in (None, 0):
        return Point("Did similar companies move too?", f.text, f.text)
    alike = (med > 0) == (ret > 0) and abs(med) >= 0.5 * abs(ret)
    if alike:
        answer = (
            f"Yes: {listed}. They moved the same way, so something affecting the whole group is "
            "plausible."
        )
    else:
        answer = (
            f"No: {listed}. They did not follow, so a cause specific to this company is more "
            "likely than one that hit the whole group."
        )
    return Point("Did similar companies move too?", answer, f.text)


def _regime(f: Finding) -> Point:
    vr, dd = f.data.get("vol_ratio"), f.data.get("drawdown_60d")
    if vr is None:
        return Point("Is it unusually jumpy?", f.text, f.text)
    if vr >= 1.5:
        swing = (
            f"Over the last 5 days it swung {vr:.1f}× as much as in the 60 days before: an "
            "unusually jumpy stretch."
        )
    elif vr <= 0.67:
        swing = (
            f"Over the last 5 days it swung only {vr:.1f}× as much as in the 60 days before: a "
            "quiet stretch."
        )
    else:
        swing = f"Over the last 5 days it swung about as much as in the 60 days before ({vr:.1f}×)."
    if isinstance(dd, float):
        place = (
            "It is at its 60-day high."
            if dd > -0.005
            else f"It stands {abs(dd) * 100:.1f}% below its 60-day high."
        )
        swing += f" {place}"
    return Point("Is it unusually jumpy?", swing, f.text)


def _analogs(f: Finding) -> Point:
    found = f.data.get("analogs") or []
    fwd = [a["forward_return"] for a in found]
    if not fwd:
        return Point("What happened after similar stretches?", f.text, f.text)
    ordered = sorted(fwd)
    middle = ordered[len(ordered) // 2]
    answer = (
        f"The {len(fwd)} stretches in its own history that looked most like the last 20 days "
        f"were followed by 5-day returns from {_pct(ordered[0])} to {_pct(ordered[-1])} "
        f"(middle {_pct(middle)}). A tiny sample and a description of the past, not a forecast."
    )
    return Point("What happened after similar stretches?", answer, f.text)


def story(brief: Brief, benchmark: str | None = None) -> Story:
    """The headline and the questions, in the order the brief found them."""
    symbol, day = brief.symbol, str(brief.day.date())
    size = next((f for f in brief.findings if f.kind == "size"), None)
    ret = size.data.get("ret") if size else None
    headline = f"{symbol} on {day}."
    points: list[Point] = []
    for f in brief.findings:
        if f.kind == "size":
            headline, point = _size(f, symbol, day)
        elif f.kind == "volume":
            point = _volume(f)
        elif f.kind == "market":
            point = _market(f, benchmark or "", symbol, ret)
        elif f.kind == "peers":
            point = _peers(f, ret)
        elif f.kind == "regime":
            point = _regime(f)
        elif f.kind == "analogs":
            point = _analogs(f)
        else:
            point = Point("Also", f.text, f.text)
        points.append(point)
    return Story(headline, points)
