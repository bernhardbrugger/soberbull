from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable

TASK = "soberbull-collect"
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ScheduleError(RuntimeError):
    pass


def command_line() -> str:
    """What the scheduler runs: the Python of this environment, no shell, no extra arguments."""
    return f'"{sys.executable}" -m soberbull.cli collect'


def check_time(at: str) -> str:
    if not TIME.match(at or ""):
        raise ScheduleError(f"time must look like 07:30, got {at!r}")
    return at


def create_args(at: str, weekdays: bool = False) -> list[str]:
    args = ["schtasks", "/Create", "/TN", TASK, "/TR", command_line(), "/ST", check_time(at), "/F"]
    return args + (["/SC", "WEEKLY", "/D", "MON,TUE,WED,THU,FRI"] if weekdays else ["/SC", "DAILY"])


def cron_line(at: str, weekdays: bool = False) -> str:
    h, m = check_time(at).split(":")
    days = "1-5" if weekdays else "*"
    return f"{int(m)} {int(h)} * * {days} {sys.executable} -m soberbull.cli collect"


def describe(at: str, weekdays: bool = False) -> str:
    when = f"{'on weekdays' if weekdays else 'every day'} at {check_time(at)}"
    if sys.platform == "win32":
        return f"Windows Task Scheduler task {TASK!r}, {when}:\n  {command_line()}"
    return f"Add this line to your crontab (crontab -e), {when}:\n  {cron_line(at, weekdays)}"


def _run(args: list[str], runner: Callable) -> str:
    res = runner(args, capture_output=True, text=True, timeout=30)
    if res.returncode != 0:
        raise ScheduleError((res.stderr or res.stdout or "schtasks failed").strip()[:300])
    return (res.stdout or "").strip()


def install(at: str, weekdays: bool = False, runner: Callable = subprocess.run) -> str:
    if sys.platform != "win32":
        raise ScheduleError(
            "automatic setup is for the Windows Task Scheduler; use cron:\n"
            + describe(at, weekdays)
        )
    return _run(create_args(at, weekdays), runner)


def uninstall(runner: Callable = subprocess.run) -> str:
    if sys.platform != "win32":
        raise ScheduleError("remove the line from your crontab (crontab -e)")
    return _run(["schtasks", "/Delete", "/TN", TASK, "/F"], runner)


def status(runner: Callable = subprocess.run) -> str:
    if sys.platform != "win32":
        return "check your crontab (crontab -l)"
    try:
        return _run(["schtasks", "/Query", "/TN", TASK], runner)
    except ScheduleError:
        return f"no task named {TASK!r}"
