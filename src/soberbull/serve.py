"""One process that serves the dashboard and collects on a schedule, on any operating system.

The schedule lives inside the process, so no Windows task, cron line or systemd unit is needed.
Times are local clock times. A computer that was off or asleep at the set time collects as soon
as the process is running again, once, not once per missed day.
"""

from __future__ import annotations

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from . import collector, telegram_bot
from .connectors import ConnectorError
from .envvars import env_value
from .providers import Providers
from .scheduler import check_time
from .store import Store, default_path

CHECK_EVERY_SECONDS = 30


def _at(at: str) -> time:
    hours, minutes = check_time(at).split(":")
    return time(int(hours), int(minutes))


def _days(start: date, weekdays: bool, step: int):
    for i in range(8):
        day = start + timedelta(days=step * i)
        if not weekdays or day.weekday() < 5:
            yield day


def previous_due(now: datetime, at: str, weekdays: bool = False) -> datetime:
    """The latest scheduled moment that is not in the future."""
    for day in _days(now.date(), weekdays, -1):
        due = datetime.combine(day, _at(at))
        if due <= now:
            return due
    raise AssertionError("unreachable: a week always holds a due day")


def next_due(now: datetime, at: str, weekdays: bool = False) -> datetime:
    """The first scheduled moment after now."""
    for day in _days(now.date(), weekdays, 1):
        due = datetime.combine(day, _at(at))
        if due > now:
            return due
    raise AssertionError("unreachable: a week always holds a due day")


def last_run_local(store_path: Path | None = None) -> datetime | None:
    """When the latest collection (scheduled or by hand) started, as local clock time."""
    path = store_path or default_path()
    if not path.exists():
        return None
    store = Store(path)
    try:
        runs = store.recent_runs(1)
    finally:
        store.close()
    if not runs:
        return None
    started = datetime.fromisoformat(runs[0]["started"])
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    return started.astimezone().replace(tzinfo=None)


def collect_job(providers: Providers, after: Callable[[], str] | None = None) -> Callable[[], str]:
    """The scheduled work: one collection from the profile, summed up in a line. `after` runs
    when it finished (for example sending the brief); its failure never fails the collection."""

    def job() -> str:
        report = collector.collect_now(providers)
        if not report.outcomes:
            return "nothing to collect (no symbols in the profile)"
        result = (
            f"{report.count('ok')} ok, {report.count('failed')} failed, "
            f"{report.count('skipped')} skipped"
        )
        if after:
            try:
                result += f"; {after()}"
            except ConnectorError as exc:  # its text never contains a token
                result += f"; brief not sent ({exc})"
            except Exception as exc:
                result += f"; brief not sent ({type(exc).__name__})"
        return result

    return job


@dataclass
class Schedule:
    at: str
    job: Callable[[], str]
    weekdays: bool = False
    last_run: Callable[[], datetime | None] = last_run_local
    clock: Callable[[], datetime] = datetime.now
    log: Callable[[str], None] = print
    last_result: str = ""
    last_finished: datetime | None = None
    running: bool = False
    _next: datetime | None = field(default=None, init=False, repr=False)
    _stop: threading.Event = field(default_factory=threading.Event, init=False, repr=False)
    _thread: threading.Thread | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        check_time(self.at)

    def describe(self) -> str:
        return f"{'weekdays' if self.weekdays else 'every day'} at {self.at} (local time)"

    def next_run(self) -> datetime:
        if self._next is None:
            self._arm()
        return self._next  # type: ignore[return-value]

    def _arm(self) -> None:
        """Run right away if the latest due moment passed without any collection after it."""
        now = self.clock()
        last = self.last_run()
        missed = last is None or last < previous_due(now, self.at, self.weekdays)
        self._next = now if missed else next_due(now, self.at, self.weekdays)

    def tick(self) -> bool:
        """Run the job if it is due. Returns whether it ran. Never raises."""
        if self._next is None:
            self._arm()
        if self.clock() < self._next:  # type: ignore[operator]
            return False
        self.running = True
        try:
            self.last_result = self.job()
        except collector.CollectorBusy:
            self.last_result = "skipped: another collection was running"
        except Exception as exc:  # the schedule must outlive any one failed run
            self.last_result = f"failed: {type(exc).__name__}"
        finally:
            self.running = False
        self.last_finished = self.clock()
        self._next = next_due(self.last_finished, self.at, self.weekdays)
        self.log(f"[{self.last_finished:%Y-%m-%d %H:%M}] scheduled collection: {self.last_result}")
        return True

    def start(self) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._loop, name="soberbull-schedule", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        # Short waits instead of one long sleep: a laptop that slept notices at once.
        delay = 2  # first look soon after start, so a missed run is caught up at once
        while not self._stop.wait(delay):
            self.tick()
            delay = CHECK_EVERY_SECONDS


def run(
    port: int = 8765,
    open_browser: bool = True,
    at: str | None = None,
    weekdays: bool = False,
    schedule: bool = True,
    telegram: bool = True,
) -> None:
    """Dashboard on 127.0.0.1 plus the schedule from `--at` or the profile's [collect] at."""
    import uvicorn

    from . import dashboard

    providers = Providers()
    prof = providers.profile()
    collect = prof.collect
    at = at or collect.at
    weekdays = weekdays or collect.weekdays
    token = secrets.token_urlsafe(32)
    app = dashboard.create_app(token, port, providers)
    channel = _telegram_channel() if telegram else None
    after = None
    if channel and prof.telegram.brief:
        after = lambda: telegram_bot.send_brief(channel, providers)  # noqa: E731
    sched = Schedule(at, collect_job(providers, after), weekdays) if schedule and at else None
    app.state.schedule = sched
    url = f"http://127.0.0.1:{port}/?token={token}"
    print("soberbull serve (this machine only, Ctrl+C to stop)")
    print(url)
    if sched:
        print(f"Collecting {sched.describe()}; next at {sched.next_run():%Y-%m-%d %H:%M}.")
    else:
        print('No schedule. Set at = "07:30" under [collect] in your profile, or pass --at 07:30.')
    if channel:
        extra = " and sending the brief after each scheduled collection" if after else ""
        print(f"Telegram bot answering your chat{extra}.")
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    stop = threading.Event()
    if channel:
        telegram_bot.Bot(channel, providers, sched).start(stop)
    if sched:
        sched.start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
    finally:
        stop.set()
        if sched:
            sched.stop()


def _telegram_channel():
    """The bot's channel when token and chat id are both set; a hint when only one is."""
    from .connectors.telegram import TelegramChannel

    if not env_value("TELEGRAM_BOT_TOKEN"):
        return None
    try:
        channel = TelegramChannel()
    except ConnectorError as exc:
        print(f"Telegram not started: {exc}")
        return None
    if channel.chat_id is None:
        print("Telegram not started: set TELEGRAM_CHAT_ID (`soberbull telegram find-id` shows it).")
        return None
    return channel
