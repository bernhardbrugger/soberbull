from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from starlette.testclient import TestClient

from soberbull import cli, collector, profile
from soberbull.dashboard import create_app
from soberbull.scheduler import ScheduleError
from soberbull.serve import Schedule, next_due, previous_due

from .test_dashboard import BASE, TOKEN, OfflineProviders, vault  # noqa: F401

TUE = datetime(2026, 11, 3, 10, 0)  # a Tuesday, after 07:30
FRI = datetime(2026, 11, 6, 8, 0)
SAT = datetime(2026, 11, 7, 10, 0)


def test_next_and_previous_due_every_day():
    assert previous_due(TUE, "07:30") == datetime(2026, 11, 3, 7, 30)
    assert next_due(TUE, "07:30") == datetime(2026, 11, 4, 7, 30)
    early = datetime(2026, 11, 3, 6, 0)
    assert previous_due(early, "07:30") == datetime(2026, 11, 2, 7, 30)
    assert next_due(early, "07:30") == datetime(2026, 11, 3, 7, 30)


def test_weekdays_skip_the_weekend():
    assert next_due(FRI, "07:30", weekdays=True) == datetime(2026, 11, 9, 7, 30)
    assert previous_due(SAT, "07:30", weekdays=True) == datetime(2026, 11, 6, 7, 30)
    assert next_due(SAT, "07:30", weekdays=True) == datetime(2026, 11, 9, 7, 30)


def test_a_bad_time_is_refused():
    for bad in ("7:30", "24:00", "07:60", "noon"):
        with pytest.raises(ScheduleError):
            Schedule(bad, lambda: "x")


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


def make(now, last=None, job=None, weekdays=False):
    log: list[str] = []
    clock = Clock(now)
    calls: list[int] = []

    def default_job():
        calls.append(1)
        return "3 ok, 0 failed, 0 skipped"

    sched = Schedule(
        "07:30",
        job or default_job,
        weekdays,
        last_run=lambda: last,
        clock=clock,
        log=log.append,
    )
    return sched, clock, calls, log


def test_nothing_runs_before_the_time_and_one_run_happens_after_it():
    sched, clock, calls, log = make(datetime(2026, 11, 3, 8, 0), last=datetime(2026, 11, 3, 7, 31))
    assert sched.tick() is False and calls == []
    assert sched.next_run() == datetime(2026, 11, 4, 7, 30)
    clock.now = datetime(2026, 11, 4, 7, 29, 59)
    assert sched.tick() is False
    clock.now = datetime(2026, 11, 4, 7, 30, 1)
    assert sched.tick() is True and len(calls) == 1
    assert sched.tick() is False and len(calls) == 1
    assert sched.next_run() == datetime(2026, 11, 5, 7, 30)
    assert "3 ok" in sched.last_result and "scheduled collection" in log[0]


def test_a_missed_run_is_caught_up_once_when_the_process_starts():
    # The computer was off at 07:30: the last collection is from yesterday.
    sched, clock, calls, _ = make(TUE, last=datetime(2026, 11, 2, 7, 31))
    assert sched.tick() is True and len(calls) == 1
    assert sched.tick() is False
    assert sched.next_run() == datetime(2026, 11, 4, 7, 30)


def test_several_missed_days_still_mean_one_run():
    sched, clock, calls, _ = make(TUE, last=TUE - timedelta(days=5))
    assert sched.tick() is True and sched.tick() is False and len(calls) == 1


def test_a_collection_started_by_hand_counts_as_the_days_run():
    sched, _, calls, _ = make(TUE, last=datetime(2026, 11, 3, 9, 0))
    assert sched.tick() is False and calls == []


def test_a_first_start_with_no_history_collects_at_once():
    sched, _, calls, _ = make(TUE, last=None)
    assert sched.tick() is True and len(calls) == 1


def test_a_weekend_start_does_not_catch_up_a_weekday_schedule_that_ran_on_friday():
    sched, _, calls, _ = make(SAT, last=datetime(2026, 11, 6, 7, 40), weekdays=True)
    assert sched.tick() is False and calls == []
    assert sched.next_run() == datetime(2026, 11, 9, 7, 30)


def test_a_failing_or_busy_job_never_kills_the_schedule():
    def boom():
        raise RuntimeError("secret detail that must not be shown")

    sched, clock, _, log = make(TUE, last=None, job=boom)
    assert sched.tick() is True
    assert sched.last_result == "failed: RuntimeError" and "secret" not in log[0]
    assert sched.next_run() == datetime(2026, 11, 4, 7, 30)

    def busy():
        raise collector.CollectorBusy("lock")

    sched, *_ = make(TUE, last=None, job=busy)
    assert sched.tick() is True and sched.last_result.startswith("skipped")


def test_the_profile_holds_the_schedule_and_checks_it():
    prof = profile.parse('[collect]\nat = "07:30"\nweekdays = true\n')
    assert prof.collect.at == "07:30" and prof.collect.weekdays is True
    assert profile.parse("").collect.at is None
    for bad in ('at = "7:30"', "at = 730", 'weekdays = "yes"'):
        with pytest.raises(profile.ProfileError):
            profile.parse(f"[collect]\n{bad}\n")
    assert "schedule=weekdays at 07:30" in profile.render(prof)


def test_a_profile_saved_with_a_byte_order_mark_still_loads(tmp_path):
    # Notepad and Windows PowerShell write one; it used to read as "not valid TOML".
    path = tmp_path / "config.toml"
    path.write_bytes(b"\xef\xbb\xbf" + b'[collect]\nat = "06:45"\n')
    assert profile.load(path).collect.at == "06:45"


def test_the_serve_command_exists_and_refuses_a_bad_time(capsys):
    assert cli.main(["serve", "--at", "25:00", "--no-open"]) == 2
    assert "time must look like" in capsys.readouterr().err


def test_the_runs_page_shows_the_schedule(tmp_path, vault):  # noqa: F811
    app = create_app(TOKEN, 8765, OfflineProviders(tmp_path))
    sched, _, _, _ = make(TUE, last=datetime(2026, 11, 3, 9, 0))
    app.state.schedule = sched
    c = TestClient(app, base_url=BASE, follow_redirects=False)
    c.get(f"/?token={TOKEN}")
    page = c.get("/runs").text
    assert (
        "Collecting by itself: every day at 07:30 (local time). Next run Wed 04 Nov, 07:30." in page
    )
    app.state.schedule = None
    assert "Nothing collects by itself" in c.get("/runs").text
