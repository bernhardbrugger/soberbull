from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from soberbull import collector, scheduler
from soberbull.cli import main
from soberbull.collector import CollectorBusy, Target, collect_lock, plan, run
from soberbull.connectors.base import ConnectorError, Event, NewsItem
from soberbull.connectors.insiders import parse_form4
from soberbull.profile import ProfileError, parse
from soberbull.providers import Providers
from soberbull.store import Store

from .conftest import FixturePrices

NOW = datetime(2026, 11, 3, 8, 0, tzinfo=UTC)
BIG = "alphavantage = 20"
PROFILE = """
[watchlists]
semis = ["MU", "NVDA"]
crypto = ["BTCUSDT"]

[collect]
events = ["usgs"]
macro = ["EXR/D.USD.EUR.SP00.A"]
[collect.budgets]
alphavantage = 2

[defaults]
news = "nasdaq"

[symbols.MU]
benchmark = "SMH"
peers = ["NVDA"]
filings = true

[symbols.BTCUSDT]
provider = "binance"
benchmark = "ETHUSDT"
news = "none"
"""


class FakeNews:
    name = "fake-news"

    def search(self, query, since, until, limit=15):
        return [
            NewsItem(
                "Headline " + query, "x.com", f"https://x.com/{query}", NOW, "fake", publisher="X"
            )
        ]


class FakeEvents:
    name = "fake-events"

    def events(self, since, until, limit=50, min_magnitude=None):
        return [
            Event("e1", "usgs", "earthquake", "M 5", NOW, 1.0, 2.0, 5.0, "mb", "https://x.test")
        ]


class FakeMacro:
    name = "fake-macro"

    def series(self, series_id, days=400):
        return pd.DataFrame(
            {"value": [1.0, 1.1]}, index=pd.to_datetime(["2026-11-01", "2026-11-02"])
        )


class OfflineProviders(Providers):
    def __init__(self, fail: set[str] | None = None):
        self.fail = fail or set()
        self.calls: list[str] = []

    def prices(self, name):
        outer = self

        class P(FixturePrices):
            def daily(self, symbol, days=400):
                outer.calls.append(f"prices/{name}:{symbol}")
                if symbol in outer.fail:
                    raise ConnectorError(f"{name}: no data for {symbol}")
                return super().daily("BTCUSDT" if symbol.endswith("USDT") else "BTCUSDT")

        return P()

    def news(self, name):
        self.calls.append(f"news/{name}")
        return FakeNews()

    def filings(self):
        self.calls.append("filings/sec")
        return FakeNews()

    def insiders(self):
        self.calls.append("insiders/sec")
        asked: list[set] = []

        class FakeInsiders:
            """The Form 4 of a real sale at MU, parsed; the filings already stored are passed on."""

            def trades(self, symbol, since, until, known=(), max_filings=40):
                asked.append(set(known))
                xml = (
                    Path(__file__).parent / "fixtures" / "sec_form4_sale_10b5-1_MU.xml"
                ).read_text(encoding="utf-8")
                return parse_form4(xml, symbol, "0001568238-26-000003", "2026-10-20")

        fake = FakeInsiders()
        fake.asked = asked
        return fake

    def events(self, name):
        self.calls.append(f"events/{name}")
        return FakeEvents()

    def macro(self, name):
        self.calls.append(f"macro/{name}")
        return FakeMacro()


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    yield s
    s.close()


def test_the_plan_follows_the_profile_dedupes_and_orders():
    prof = parse(PROFILE)
    labels = [t.label for t in plan(prof)]
    # your own symbols first, then their benchmarks, then the peers nobody has fetched yet
    assert labels[:5] == [
        "prices/alphavantage:MU",
        "prices/alphavantage:NVDA",
        "prices/binance:BTCUSDT",
        "prices/alphavantage:SMH",
        "prices/binance:ETHUSDT",
    ]
    # every symbol's prices come before any news, filings or insider trades, so a free key's
    # daily budget gives each symbol its prices first
    last_price = max(i for i, x in enumerate(labels) if x.startswith("prices/"))
    first_extra = min(i for i, x in enumerate(labels) if x.startswith(("news/", "filings/")))
    assert last_price < first_extra and labels[first_extra] == "news/nasdaq:MU"
    assert labels.count("prices/alphavantage:NVDA") == 1
    assert "prices/binance:BTCUSDT" in labels and "prices/binance:ETHUSDT" in labels
    assert not any(label.startswith("news/") and "BTCUSDT" in label for label in labels)
    assert labels[-2:] == ["events/usgs:-", "macro/ecb:EXR/D.USD.EUR.SP00.A"]


def test_the_plan_can_be_narrowed_by_symbol_list_and_kind():
    prof = parse(PROFILE)
    only = [t.label for t in plan(prof, symbols=["mu"], what=("filings",))]
    assert only == ["filings/sec:MU"]
    crypto = [t.label for t in plan(prof, lists=["crypto"], what=("prices",))]
    assert crypto == ["prices/binance:BTCUSDT", "prices/binance:ETHUSDT"]
    assert plan(prof, what=("events",)) == [Target("events", "usgs", "-")]
    with pytest.raises(ValueError, match="no watchlist named"):
        plan(prof, lists=["nope"])
    with pytest.raises(ValueError, match="unknown kind"):
        plan(prof, what=("weather",))
    assert plan(parse("")) == []


def test_collect_lists_in_the_profile_choose_the_default_watchlists():
    prof = parse(PROFILE.replace("[collect]", '[collect]\nlists = ["crypto"]'))
    labels = [t.label for t in plan(prof, what=("prices",))]
    assert labels == ["prices/binance:BTCUSDT", "prices/binance:ETHUSDT"]


def test_a_run_stores_everything_and_logs_each_target(store):
    prov = OfflineProviders()
    prof = parse(PROFILE.replace("alphavantage = 2", BIG))
    report = run(prov, prof, plan(prof, symbols=["MU"]), store, NOW)
    assert report.count("ok") == len(report.outcomes) and report.count("failed") == 0
    info = store.info()
    assert info["symbols"] == 3 and info["news"] == 1 and info["filings"] == 1 and info["runs"] == 1
    assert info["insider_trades"] == 1  # the sale of the Form 4 fixture, stored once
    items = store.run_items(report.run_id)
    assert {i["kind"] for i in items} >= {"prices", "news", "filings", "insiders"} and all(
        i["status"] == "ok" for i in items
    )
    again = run(prov, prof, plan(prof, symbols=["MU"]), store, NOW)
    assert all(o.new_rows == 0 for o in again.outcomes)
    assert store.info()["insider_trades"] == 1  # not duplicated by the second run
    assert store.recent_runs(1)[0]["id"] == again.run_id


def test_events_and_macro_are_stored_and_revisions_are_kept(store):
    prov = OfflineProviders()
    prof = parse(PROFILE)
    run(prov, prof, plan(prof, what=("events", "macro")), store, NOW)
    assert store.info()["events"] == 1 and store.info()["macro_observations"] == 2
    assert (
        run(prov, prof, plan(prof, what=("events", "macro")), store, NOW).outcomes[0].new_rows == 0
    )
    revised = pd.DataFrame(
        {"value": [1.0, 1.5]}, index=pd.to_datetime(["2026-11-01", "2026-11-02"])
    )
    assert store.save_macro("ecb", "EXR/D.USD.EUR.SP00.A", revised) == {"new": 0, "revised": 1}


def test_one_failing_source_never_stops_the_others(store):
    prov = OfflineProviders(fail={"SMH"})
    prof = parse(PROFILE.replace("alphavantage = 2", BIG))
    report = run(prov, prof, plan(prof, symbols=["MU"]), store, NOW)
    assert report.count("failed") == 1 and report.count("ok") == len(report.outcomes) - 1
    failed = next(o for o in report.outcomes if o.status == "failed")
    assert "SMH" in failed.detail
    assert "prices/alphavantage:NVDA" in prov.calls and "filings/sec" in prov.calls
    assert report.render().startswith("Collected ")


def test_the_daily_budget_is_respected_and_remembered(store):
    prov = OfflineProviders()
    prof = parse(PROFILE)
    targets = plan(prof, symbols=["MU"], what=("prices",))
    report = run(prov, prof, targets, store, NOW)
    assert [o.status for o in report.outcomes] == ["ok", "ok", "skipped"]
    assert "budget of 2" in report.outcomes[2].detail and store.requests_today("alphavantage") == 2
    assert len([c for c in prov.calls if "alphavantage" in c]) == 2
    again = run(prov, prof, targets, store, NOW)
    assert [o.status for o in again.outcomes] == ["skipped"] * 3
    assert store.requests_today("alphavantage", day="2000-01-01") == 0


def test_the_lock_allows_one_collection_at_a_time_and_reclaims_old_locks(tmp_path):
    path = tmp_path / "collect.lock"
    with collect_lock(path):
        assert path.exists()
        with pytest.raises(CollectorBusy), collect_lock(path):
            pass
    assert not path.exists()
    path.write_text("1 old")
    old = time.time() - 3 * 3600
    os.utime(path, (old, old))
    with collect_lock(path):
        assert path.exists()
    assert not path.exists()


def test_collect_now_plans_locks_and_runs(tmp_path):
    prov = OfflineProviders()
    prov.profile = lambda: parse(PROFILE)
    path = tmp_path / "s.sqlite"
    report = collector.collect_now(prov, symbols=["BTCUSDT"], what=("prices",), store_path=path)
    assert report.count("ok") == 2 and not (tmp_path / "collect.lock").exists()
    empty = OfflineProviders()
    empty.profile = lambda: parse("")
    assert collector.collect_now(empty, store_path=tmp_path / "t.sqlite").outcomes == []
    assert not (tmp_path / "t.sqlite").exists()


def test_profile_collect_section_is_validated():
    bad = """
[watchlists]
a = ["MU"]
[collect]
lists = ["nope"]
events = ["nowhere"]
macro = ["../etc"]
extra = 1
[collect.budgets]
alphavantage = -5
"""
    with pytest.raises(ProfileError) as exc:
        parse(bad)
    msg = str(exc.value)
    for part in (
        "collect.lists",
        "collect.events",
        "collect.macro",
        "collect.extra",
        "collect.budgets.alphavantage",
    ):
        assert part in msg
    assert parse("").collect.budgets == {
        "alphavantage": 20,
        "twelvedata": 300,
        "google-trends": 10,
        "x": 20,
    }


def test_cli_collect_dry_run_and_real_run_and_runs(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text(PROFILE, encoding="utf-8")
    base = ["--config", str(cfg)]
    assert main([*base, "collect", "--dry-run", "--symbols", "MU", "--what", "filings,news"]) == 0
    out = capsys.readouterr().out
    assert "Would fetch 2 target(s)" in out and "filings/sec:MU" in out
    assert main([*base, "collect", "--dry-run", "--json", "--what", "events"]) == 0
    assert json.loads(capsys.readouterr().out) == ["events/usgs:-"]
    prof_none = tmp_path / "none.toml"
    assert main(["--config", str(prof_none), "collect", "--dry-run"]) == 0
    assert "Nothing to collect" in capsys.readouterr().out
    seen = {}

    class FromConfig(OfflineProviders):
        """Offline sources, but the profile is read from the path the command was given."""

        def __init__(self, config=None):
            super().__init__()
            seen["config"] = config
            self.config = config

        def profile(self):
            from soberbull import profile as profile_mod

            return profile_mod.load(self.config)

    monkeypatch.setattr("soberbull.providers.Providers", FromConfig)
    assert main([*base, "collect", "--what", "events,macro"]) == 0
    assert "2 ok" in capsys.readouterr().out and seen["config"] == str(cfg)
    assert main(["runs", "--store", os.environ["SOBERBULL_STORE"]]) == 0
    assert "events,macro" in capsys.readouterr().out
    assert main(["runs", "--store", str(tmp_path / "missing.sqlite")]) == 0
    assert "Nothing collected yet" in capsys.readouterr().out


class Result:
    def __init__(self, code=0, out="ok", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


def test_the_schedule_command_is_built_from_this_python_and_the_time_is_checked():
    args = scheduler.create_args("07:30", weekdays=True)
    assert args[:4] == ["schtasks", "/Create", "/TN", "soberbull-collect"]
    assert args[args.index("/TR") + 1].endswith("-m soberbull.cli collect")
    assert "WEEKLY" in args and "MON,TUE,WED,THU,FRI" in args
    assert "DAILY" in scheduler.create_args("06:05")
    for bad in ("7:30", "24:00", "07:60", "", "07:30; calc"):
        with pytest.raises(scheduler.ScheduleError, match="time must look like"):
            scheduler.check_time(bad)
    assert "30 7 * * 1-5" in scheduler.cron_line("07:30", weekdays=True)


def test_the_scheduler_only_talks_to_the_runner_it_is_given(monkeypatch):
    monkeypatch.setattr(scheduler.sys, "platform", "win32")
    seen = []

    def fake(args, **kwargs):
        seen.append(args)
        return Result()

    scheduler.install("07:30", runner=fake)
    scheduler.status(runner=fake)
    scheduler.uninstall(runner=fake)
    assert [a[1] for a in seen] == ["/Create", "/Query", "/Delete"]
    with pytest.raises(scheduler.ScheduleError, match="access denied"):
        scheduler.install("07:30", runner=lambda a, **k: Result(1, "", "access denied"))
    assert "no task named" in scheduler.status(runner=lambda a, **k: Result(1, "", "not found"))
    monkeypatch.setattr(scheduler.sys, "platform", "linux")
    with pytest.raises(scheduler.ScheduleError, match="cron"):
        scheduler.install("07:30", runner=fake)
    assert len(seen) == 3


def test_the_schedule_commands_need_confirmation_and_never_run_a_process(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(
        scheduler, "install", lambda at, weekdays=False: called.append(("install", at))
    )
    monkeypatch.setattr(scheduler, "uninstall", lambda: called.append(("uninstall",)))
    monkeypatch.setattr(scheduler, "status", lambda: "no task")
    assert main(["schedule", "install", "--at", "07:30"]) == 0
    assert "Nothing was set up" in capsys.readouterr().out and called == []
    assert main(["schedule", "install", "--at", "06:15", "--weekdays", "--yes"]) == 0
    assert called == [("install", "06:15")]
    assert main(["schedule", "status"]) == 0 and "no task" in capsys.readouterr().out
    assert main(["schedule", "uninstall"]) == 0 and called[-1] == ("uninstall",)
    assert main(["schedule", "install", "--at", "99:99", "--yes"]) == 2
    assert "time must look like" in capsys.readouterr().err
    monkeypatch.setattr(scheduler.sys, "platform", "linux")
    assert main(["schedule", "print", "--at", "07:30"]) == 0
    assert "crontab" in capsys.readouterr().out
