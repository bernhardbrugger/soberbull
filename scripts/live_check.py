"""Ask the sources that have never run live one real question each, and say what came back.

Several sources were built from their documentation and tested on hand-made samples. This script
is the first real contact: for each one it makes the smallest honest request, checks that the
answer can be read, and saves the raw answer so you can look at it and turn it into a fixture.
It changes nothing in the program: statuses in the README and in `connectors/builtin.py` stay as
they are until you have read the answer and decided.

    python scripts/live_check.py                    # the keyless sources
    python scripts/live_check.py --only coingecko   # one of them
    python scripts/live_check.py --include twelvedata,fred,fred-calendar   # your own free key
    python scripts/live_check.py --only sec --include sec   # who shares Micron's industry (free,
                                                             # needs your SOBERBULL_CONTACT)
    python scripts/live_check.py --only gdelt --include gdelt   # news of an industry (free)
    python scripts/live_check.py --include alphavantage-overview   # one request of your key
    python scripts/live_check.py --include x,google-trends   # BILLED: one request each

Billed sources (X, Google Trends through SerpApi) and keyed ones are never asked unless named
in --include; a keyed one without its key is listed as skipped. Raw answers go to `live-check/`
(git-ignored). Keys are read from the environment or the vault, never printed or recorded. Run it
on your own machine: the sandbox this program is built in cannot reach most of these hosts.
Exit code 1 when a source failed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from soberbull import readable, registry  # noqa: E402
from soberbull.connectors import base, gdelt  # noqa: E402
from soberbull.connectors.base import ConnectorError  # noqa: E402
from soberbull.providers import Providers  # noqa: E402

KEY_WORDS = ("key", "token", "secret", "password", "auth")
MAX_BODY = 200_000


@dataclass(frozen=True)
class Check:
    id: str  # the connector id
    kind: str
    ask: Callable[[Providers], str]  # makes the request; returns a one-line summary, or raises
    include_only: bool = False  # keyed or billed: asked only when named in --include
    billed: bool = False


def _boards(name: str) -> Callable[[Providers], str]:
    def ask(p: Providers) -> str:
        snaps = p.attention(name).snapshots()
        rows = [r for s in snaps for r in s.rows]
        if not rows:
            raise ConnectorError(f"{name}: the answer held no rows")
        return f"{len(rows)} rows, first: {', '.join(r.symbol for r in rows[:4])}"

    return ask


def _series(source: str, name: str) -> Callable[[Providers], str]:
    def ask(p: Providers) -> str:
        frame = p.macro(source).series(name)
        if len(frame) == 0:
            raise ConnectorError(f"{source}: the answer held no points")
        return f"{len(frame)} points, last {frame.index[-1]:%Y-%m-%d} = {frame['value'].iloc[-1]:g}"

    return ask


def _bars(p: Providers) -> str:
    frame = p.prices("twelvedata").daily("AAPL", 5)
    if len(frame) == 0:
        raise ConnectorError("twelvedata: the answer held no bars")
    last = frame.index[-1]
    return f"{len(frame)} bars, last close {frame['close'].iloc[-1]:,.2f} on {last:%Y-%m-%d}"


def _overview(p: Providers) -> str:
    data = p.fundamentals().overview("IBM")
    if data.get("pe") is None and data.get("market_cap") is None:
        raise ConnectorError("alphavantage-overview: the answer held no ratios")
    return f"{data['symbol']}: market value {data['market_cap']}, target {data['target_price']}"


def _calendar(p: Providers) -> str:
    now = datetime.now(UTC).date()
    found = p.calendar().releases(now, now + timedelta(days=60))
    if not found:
        raise ConnectorError("fred-calendar: no big release in the next 60 days (names changed?)")
    return f"{len(found)} releases, next: {found[0].day} {found[0].plain}"


def _industry(p: Providers) -> str:
    found = p.industry().industry("MU")
    symbols = [m.symbol for m in found.members]
    if "NVDA" not in symbols:  # both are filed under 3674: without it the list was misread
        raise ConnectorError("sec: the industry list of MU does not hold NVDA (layout changed?)")
    cut = "" if found.complete else " (list cut)"
    return f"{found.name}: {len(symbols)} listed{cut}, first: {', '.join(symbols[:4])}"


def _industry_news(p: Providers) -> str:
    now = datetime.now(UTC)
    question = gdelt.any_of(("semiconductor", "chip", "chipmaker"))
    items = p.news("gdelt").search(question, now - timedelta(days=7), now, 250)
    if not items:
        raise ConnectorError("gdelt: no article about semiconductors in a week (layout changed?)")
    days = len({i.published.date() for i in items})
    return f"{len(items)} articles on {days} days from {len({i.source for i in items})} outlets"


def _voices(name: str) -> Callable[[Providers], str]:
    def ask(p: Providers) -> str:
        found = p.voices(name).voices()
        if not found:
            raise ConnectorError(f"{name}: the answer held nothing about a listed stock")
        return f"{len(found)} entries, newest {max(v.day for v in found)}"

    return ask


def _posts(p: Providers) -> str:
    posts = p.social("x").posts(["XDevelopers"], per_account=5)
    if not posts:
        raise ConnectorError("x: no posts in the answer")
    return f"{len(posts)} posts, newest {posts[0].created:%Y-%m-%d %H:%M}"


CHECKS = (
    Check("apewisdom", "attention", _boards("apewisdom")),
    Check("reddit-board", "attention", _boards("reddit-board")),
    Check("coingecko", "attention", _boards("coingecko")),
    Check("capitol-street-bets", "voices", _voices("capitol-street-bets"), True),
    Check("twelvedata", "prices", _bars, include_only=True),
    Check("alphavantage-overview", "fundamentals", _overview, include_only=True),
    Check("fred", "macro", _series("fred", "DGS10"), include_only=True),
    Check("fred-calendar", "calendar", _calendar, include_only=True),
    Check("sec", "industry", _industry, include_only=True),
    Check("gdelt", "news", _industry_news, include_only=True),  # it may slow you down: on request
    Check("google-trends", "macro", _series("google-trends", "Bitcoin"), True, billed=True),
    Check("x", "social", _posts, True, billed=True),
)


def clean_params(params: dict | None) -> dict:
    """Request parameters without anything that looks like a key."""
    return {
        k: v for k, v in (params or {}).items() if not any(w in str(k).lower() for w in KEY_WORDS)
    }


class Recorder:
    """Remembers each answer the connectors get (address without secrets, status, body)."""

    def __init__(self) -> None:
        self.answers: list[dict] = []

    def wrap(self, real: Callable) -> Callable:
        def get(url, *args, **kwargs):
            response = real(url, *args, **kwargs)
            self.answers.append(
                {
                    "url": str(url),
                    "params": clean_params(kwargs.get("params")),
                    "status": response.status_code,
                    "body": response.text[:MAX_BODY],
                }
            )
            return response

        return get


def run_check(check: Check, providers: Providers, out: Path | None) -> tuple[str, str]:
    """Run one check. Returns ("ok" | "FAIL", the line to show)."""
    recorder = Recorder()
    real = base.httpx.get
    base.httpx.get = recorder.wrap(real)
    try:
        summary = check.ask(providers)
        status = "ok"
    except (ConnectorError, ValueError) as exc:
        summary, status = readable.failure_words(str(exc)), "FAIL"
    except Exception as exc:  # a check must never stop the others
        summary, status = f"{type(exc).__name__}: {str(exc)[:120]}", "FAIL"
    finally:
        base.httpx.get = real
    if out is not None and recorder.answers:
        out.mkdir(parents=True, exist_ok=True)
        record = {
            "checked": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": check.id,
            "result": status,
            "answers": recorder.answers,
        }
        (out / f"{check.id}.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    return status, summary


def select(only: set[str], include: set[str]) -> list[Check]:
    chosen = []
    for check in CHECKS:
        if only and check.id not in only:
            continue
        if check.include_only and check.id not in include:
            continue
        chosen.append(check)
    return chosen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One real request to each source that never ran live.")
    ap.add_argument("--only", help="comma separated source ids to check (default: all keyless)")
    ap.add_argument("--include", help="also ask these keyed or billed sources, named by id")
    ap.add_argument("--out", default="live-check", help="where the raw answers are written")
    args = ap.parse_args(argv)
    only = set(filter(None, (args.only or "").split(",")))
    include = set(filter(None, (args.include or "").split(",")))
    known = {c.id for c in CHECKS}
    unknown = (only | include) - known
    if unknown:
        print(f"error: unknown source(s) {sorted(unknown)}; known: {', '.join(sorted(known))}")
        return 2
    providers = Providers()
    failed = ok = skipped = 0
    for check in select(only, include):
        spec = registry.get(check.kind, check.id)
        missing = registry.missing_settings(spec)
        if missing:
            skipped += 1
            print(f"skip  {check.id:<13} needs {', '.join(missing)}")
            continue
        if check.billed:
            print(f"note  {check.id:<13} billed: this makes real, paid requests")
        status, line = run_check(check, providers, Path(args.out))
        ok, failed = ok + (status == "ok"), failed + (status != "ok")
        print(f"{status:<5} {check.id:<13} {line}")
    print(f"\n{ok} ok, {failed} failed, {skipped} skipped. Raw answers: {args.out}/")
    if ok:
        print(
            "Next, for each source that is ok: read its file in live-check/, copy the answer "
            "into tests/fixtures/ if it differs from the sample, then lift its status in "
            "connectors/builtin.py and the README row from experimental to works (live-tested)."
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
