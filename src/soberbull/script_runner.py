"""Run one of your scripts in a process of its own and read what it answers.

What this does limit: the script gets a fresh empty folder with one file of prices (`prices.csv`),
a stripped environment (no key, no setting of soberbull), no input, a time limit, a cap on what it
may write on a system that has limits for it, and the interpreter's isolated mode (no user site
packages, no PYTHON* variables). What it does NOT limit: it still runs as you, so it can read your
files and use the network. Only run code you wrote or trust.

The contract: the script reads `prices.csv` (columns date, open, high, low, close, volume, one row
per stored day, oldest first) and prints one JSON object, `{"positions": [...]}`, with a 1 (hold) or
a 0 (stay out) for every row: the position it takes at that day's close. Optional: `"note"`, a short
text. Pictures and other output are ignored: soberbull judges the positions itself."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

TIMEOUT = 60  # seconds for one run
MAX_OUT = 5_000_000  # bytes of answer read
MAX_FILE = 20_000_000  # bytes a script may write, where the system can say so
CUTS = (15, 30, 60, 120)  # days removed for the runs that look for peeking
NOTE = 300

# Runs inside the child before the script: limits first (where the system has them), then it.
BOOT = (
    "import runpy, sys\n"
    "try:\n"
    "    import resource\n"
    f"    for k, v in ((resource.RLIMIT_FSIZE, {MAX_FILE}), (resource.RLIMIT_CORE, 0),"
    " (resource.RLIMIT_CPU, int(sys.argv[2]))):\n"
    "        resource.setrlimit(k, (v, v))\n"
    "except (ImportError, ValueError, OSError):\n"
    "    pass\n"
    "sys.argv = ['script.py', 'prices.csv']\n"
    "runpy.run_path('script.py', run_name='__main__')\n"
)


@dataclass
class Answer:
    positions: np.ndarray | None = None
    note: str = ""
    error: str = ""
    seconds: float = 0.0


@dataclass
class Checked:
    answer: Answer
    moved: int = 0  # days whose answer changed when the last days were taken away
    cuts: tuple[int, ...] = ()  # the cuts that were run
    second_error: str = ""


def _env(work: Path) -> dict[str, str]:
    keep = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    keep |= {k: str(work) for k in ("TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE")}
    keep |= {"PYTHONHASHSEED": "0", "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8"}
    return {k: v for k, v in keep.items() if v}


def _stop(proc: subprocess.Popen) -> None:
    try:
        if sys.platform != "win32":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except (OSError, ProcessLookupError):
        pass
    proc.wait()


def _positions(raw: object, rows: int) -> np.ndarray:
    if not isinstance(raw, list) or len(raw) != rows:
        got = len(raw) if isinstance(raw, list) else "no list"
        raise ValueError(f"'positions' must be a list with one entry per day ({rows}); got {got}.")
    out = np.zeros(rows)
    for i, v in enumerate(raw):
        if v is None or v is False:
            continue
        if v is True or (isinstance(v, int | float) and v == 1):
            out[i] = 1.0
        elif not (isinstance(v, int | float) and v == 0):
            raise ValueError(f"Each position must be 1 or 0; day {i + 1} says {str(v)[:20]!r}.")
    return out


def run_once(code: str, frame: pd.DataFrame, timeout: int = TIMEOUT) -> Answer:
    """One run of `code` on `frame` (open, high, low, close, volume by date). Never raises: the
    answer carries an error in words instead."""
    started = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="soberbull-script-"))
    try:
        (work / "script.py").write_text(code, encoding="utf-8")
        frame.to_csv(work / "prices.csv", index_label="date", float_format="%.10g")
        kwargs: dict = {"start_new_session": True} if sys.platform != "win32" else {}
        with open(work / "out.txt", "wb") as out, open(work / "err.txt", "wb") as err:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-X", "utf8", "-c", BOOT, "x", str(timeout + 5)],
                cwd=work,
                env=_env(work),
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                **kwargs,
            )
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                _stop(proc)
                return Answer(error=f"It ran longer than {timeout} seconds and was stopped.")
            finally:
                if proc.poll() is None:
                    _stop(proc)
        seconds = time.monotonic() - started
        if proc.returncode != 0:
            tail = (work / "err.txt").read_bytes()[-500:].decode("utf-8", "replace").strip()
            return Answer(
                error=f"The script stopped with an error: {tail or proc.returncode}",
                seconds=seconds,
            )
        size = (work / "out.txt").stat().st_size
        if size > MAX_OUT:
            return Answer(error=f"It printed more than {MAX_OUT // 1_000_000} MB.", seconds=seconds)
        try:
            text = (work / "out.txt").read_text(encoding="utf-8", errors="replace").strip()
            try:
                data = json.loads(text)
            except ValueError:  # a script that also prints a progress line: the last line counts
                data = json.loads(text.splitlines()[-1]) if text else None
            if not isinstance(data, dict) or "positions" not in data:
                raise ValueError("Print one JSON object with a 'positions' list.")
            positions = _positions(data["positions"], len(frame))
        except ValueError as exc:
            return Answer(error=f"The answer could not be read: {exc}", seconds=seconds)
        note = data.get("note")
        return Answer(positions, note[:NOTE] if isinstance(note, str) else "", "", seconds)
    except OSError as exc:
        return Answer(error=f"The script could not be started: {exc}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_checked(code: str, frame: pd.DataFrame, timeout: int = TIMEOUT) -> Checked:
    """Run it, then run it again with the last 15, 30, 60 and 120 days taken away: a script that
    only uses days up to each close gives the same answer for the days a shorter run shares with
    the full one. Days where it did not are `moved`: it looked ahead, or it is not repeatable (a
    random number without a seed). Several cuts, because a one-day peek changes only the day at
    each cut. Finding nothing is not proof; finding something is."""
    started = time.monotonic()
    first = run_once(code, frame, timeout)
    if first.positions is None:
        return Checked(first)
    moved = 0
    used: list[int] = []
    for cut in CUTS:
        if cut >= len(frame) // 2 or time.monotonic() - started > timeout:
            break
        second = run_once(code, frame.iloc[:-cut], timeout)
        if second.positions is None:
            return Checked(first, moved, tuple(used), second.error)
        moved += int((first.positions[: len(frame) - cut] != second.positions).sum())
        used.append(cut)
    return Checked(first, moved, tuple(used))
