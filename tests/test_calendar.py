"""The economic calendar: dates of the big releases, read from FRED, kept, shown, never guessed.

The fixture is hand-made from FRED's documented answer (see its `_note`); no real answer was read.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from soberbull import ask, collector, profile, today
from soberbull.connectors import ConnectorError
from soberbull.connectors import econ_calendar as cal
from soberbull.connectors.econ_calendar import FredCalendar, Release, parse_releases, plain_name
from soberbull.providers import Providers
from soberbull.store import Store

from .test_dashboard import vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 16, 9, 0, tzinfo=UTC)
KEY = "k3y-s3cret-value"


def answer() -> dict:
    return json.loads((FIX / "fred_release_dates_documented_shape.json").read_text("utf-8"))


def rel(day: str, rid: int, plain: str = "Jobs report (unemployment and payrolls)") -> Release:
    return Release(date.fromisoformat(day), plain, "Employment Situation", rid)


def test_only_the_big_releases_are_kept_under_plain_names():
    found, total = parse_releases(answer())
    assert total == 9
    assert [(r.day.isoformat(), r.plain) for r in sorted(found, key=lambda r: r.day)] == [
        ("2026-12-16", "Fed interest-rate decision"),
        ("2027-01-05", "Job openings report (JOLTS)"),
        ("2027-01-08", "Jobs report (unemployment and payrolls)"),
        ("2027-01-13", "Inflation report (consumer prices)"),
        ("2027-01-15", "Retail sales report"),
        ("2027-01-28", "Economic growth report (GDP)"),
    ]  # weekly claims and interest-rate tables are left out; a row without a date is skipped


def test_names_match_by_their_start_and_anything_else_is_left_out():
    assert plain_name("Consumer Price Index") == "Inflation report (consumer prices)"
    assert plain_name("  consumer price index for all urban consumers") is not None
    assert plain_name("H.15 Selected Interest Rates") is None
    assert plain_name("") is None and plain_name(None) is None  # type: ignore[arg-type]


def test_an_answer_of_another_shape_is_refused_not_guessed():
    for bad in ({}, {"error_code": 400}, []):
        with pytest.raises(ConnectorError, match="no release dates"):
            parse_releases(bad)  # type: ignore[arg-type]


def test_the_connector_needs_a_key_and_never_shows_it(monkeypatch):
    with pytest.raises(ConnectorError, match="FRED_API_KEY"):
        FredCalendar()
    c = FredCalendar(KEY)
    assert KEY not in repr(c)

    def refuse(url, params=None, **kw):
        raise ConnectorError(f"{url}?api_key={params['api_key']}: HTTP 400")

    monkeypatch.setattr(cal, "get_json", refuse)
    with pytest.raises(ConnectorError) as exc:
        c.releases(date(2026, 12, 16), date(2027, 2, 14))
    assert "HTTP 400" in str(exc.value) and KEY not in str(exc.value)

    def down(url, params=None, **kw):
        raise ConnectorError(f"{url}?api_key={params['api_key']}: network error")

    monkeypatch.setattr(cal, "get_json", down)
    with pytest.raises(ConnectorError) as exc2:
        c.releases(date(2026, 12, 16), date(2027, 2, 14))
    assert KEY not in str(exc2.value) and "<key>" in str(exc2.value)


def test_the_request_asks_for_the_future_and_pages_through_a_long_answer(monkeypatch):
    asked = []

    def fake(url, params=None, **kw):
        asked.append(dict(params))
        page = len(asked) - 1
        body = answer()
        body["count"] = 2500  # more than one page holds
        body["release_dates"] = [
            {
                "release_id": 10,
                "release_name": "Consumer Price Index",
                "date": f"2027-01-{13 + page}",
            }
        ]
        return body

    monkeypatch.setattr(cal, "get_json", fake)
    found = FredCalendar(KEY).releases(date(2026, 12, 16), date(2027, 2, 14))
    assert len(asked) == 3  # 2,500 rows are three pages of 1,000
    first = asked[0]
    assert first["realtime_start"] == "2026-12-16" and first["realtime_end"] == "2027-02-14"
    assert first["include_release_dates_with_no_data"] == "true"  # the future has no data yet
    assert [a["offset"] for a in asked] == [0, 1000, 2000]
    assert [r.day.isoformat() for r in found] == ["2027-01-13", "2027-01-14", "2027-01-15"]


def test_the_store_keeps_dates_and_drops_one_that_moved(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    assert not st.calendar_known()
    assert (
        st.save_calendar(
            "fred-calendar", [rel("2027-01-08", 50), rel("2027-01-13", 10)], "2026-12-16"
        )
        == 2
    )
    assert st.calendar_known()
    assert st.save_calendar("fred-calendar", [rel("2027-01-08", 50)], "2026-12-16") == 0
    assert [r["day"] for r in st.calendar_between("2026-12-16", "2027-02-01")] == ["2027-01-08"]
    # the date moved: the old one goes, the new one is added
    assert st.save_calendar("fred-calendar", [rel("2027-01-09", 50)], "2026-12-16") == 1
    assert [r["day"] for r in st.calendar_between("2026-12-16", "2027-02-01")] == ["2027-01-09"]
    # a later collection that starts on a later day leaves earlier days alone
    st.save_calendar("fred-calendar", [rel("2027-02-05", 50)], "2027-01-20")
    assert [r["day"] for r in st.calendar_between("2026-12-16", "2027-03-01")] == [
        "2027-01-09", "2027-02-05",
    ]  # fmt: skip
    assert st.calendar_between("2027-03-01", "2027-04-01") == []


class CalendarProviders(Providers):
    def __init__(self):
        self.asked: list[tuple[date, date]] = []

    def calendar(self, name="fred-calendar"):
        outer = self

        class Fake:
            def releases(self, start, end):
                outer.asked.append((start, end))
                return [rel("2027-01-08", 50)]

        return Fake()


def test_a_fred_key_adds_the_calendar_to_the_plan_on_its_own(monkeypatch):
    prof = profile.parse("")
    assert not [t for t in collector.plan(prof) if t.kind == "calendar"]  # no key, no target
    monkeypatch.setenv("FRED_API_KEY", KEY)
    targets = [t for t in collector.plan(prof) if t.kind == "calendar"]
    assert targets == [collector.Target("calendar", "fred-calendar", "releases")]
    off = profile.parse("[collect]\ncalendar = false\n")
    assert not [t for t in collector.plan(off) if t.kind == "calendar"]


def test_asking_for_the_calendar_without_a_key_fails_with_the_reason(tmp_path):
    prof = profile.parse("[collect]\ncalendar = true\n")
    targets = [t for t in collector.plan(prof) if t.kind == "calendar"]
    assert len(targets) == 1
    st = Store(tmp_path / "s.sqlite")
    rep = collector.run(Providers(), prof, targets, st, NOW)  # the real provider: no key
    assert rep.outcomes[0].status == "failed" and "FRED_API_KEY" in rep.outcomes[0].detail


def test_a_collection_stores_the_next_sixty_days(tmp_path):
    prof = profile.parse("[collect]\ncalendar = true\n")
    st = Store(tmp_path / "s.sqlite")
    fake = CalendarProviders()
    targets = [t for t in collector.plan(prof) if t.kind == "calendar"]
    rep = collector.run(fake, prof, targets, st, NOW)
    assert rep.outcomes[0].status == "ok" and rep.outcomes[0].detail == "1 listed"
    assert fake.asked == [(date(2026, 12, 16), date(2027, 2, 14))]
    assert st.calendar_between("2027-01-01", "2027-01-31")[0]["plain"].startswith("Jobs report")


def test_the_profile_refuses_a_calendar_setting_that_is_not_true_or_false():
    assert profile.parse("[collect]\ncalendar = true\n").collect.calendar is True
    assert profile.parse("").collect.calendar is None
    with pytest.raises(profile.ProfileError, match="collect.calendar"):
        profile.parse('[collect]\ncalendar = "yes"\n')


def test_the_source_works_and_says_when_it_ran_live():
    from soberbull import registry

    spec = registry.get("calendar", "fred-calendar")
    assert spec.status == "works" and spec.needs == ("FRED_API_KEY",)
    assert "Ran live once (2026-12-16" in spec.limits


def test_releases_come_up_beside_reviews_and_estimates_and_in_the_answer(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    st.save_calendar("fred-calendar", [rel("2026-12-18", 101, "Fed interest-rate decision")],
                     "2026-12-16")  # fmt: skip
    prof = profile.parse('[watchlists]\nmine = ["ACME"]\n')
    t = today.build(st, prof, NOW)
    assert [(a.kind, a.text) for a in t.ahead] == [("release", "Fed interest-rate decision")]
    assert "calendar" not in t.gaps  # there is one: the "not stored yet" line is gone
    assert "Fed interest-rate decision" in today.text(t)
    said = ask.answer(st, prof, "what is coming up?", NOW).lines
    assert any("Fed interest-rate decision" in line for line in said)


def test_without_dates_the_page_says_how_to_get_them(tmp_path):
    t = today.build(Store(tmp_path / "s.sqlite"), profile.parse(""), NOW)
    assert "FRED key" in t.gaps["calendar"] and "no economic calendar" in today.text(t)


def test_the_demo_page_lists_the_invented_releases_in_order(client):  # noqa: F811
    page = client.get("/today").text
    assert "Fed interest-rate decision" in page and "Inflation report (consumer prices)" in page
    assert page.index("Fed interest-rate decision") < page.index("Inflation report")
    assert "no economic calendar" not in page
    overview = client.get("/").text
    assert "Fed interest-rate decision" in overview  # the desk's "coming up" shows them too
