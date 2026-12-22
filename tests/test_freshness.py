"""The line at the top of every page: how old the data are, and the button to refresh them."""

from __future__ import annotations

# ruff: noqa: F401, F811  (the `desk` fixture is imported, then used by name)
import os
import re
from datetime import UTC, datetime, timedelta

import pytest

from soberbull import collector
from soberbull.dashboard import freshness
from soberbull.store import Store

from .test_changed_update import desk
from .test_dashboard import ORIGIN, csrf_of

NOW = datetime(2026, 12, 3, 14, 0, tzinfo=UTC)


# ── the pieces ───────────────────────────────────────────────────────────────────────────────


def test_the_time_is_local_clock_text_and_a_time_without_zone_counts_as_utc():
    shown = freshness.when_text("2026-12-03T13:32:00+00:00")
    assert re.fullmatch(r"[A-Z][a-z]{2} \d\d [A-Z][a-z]{2}, \d\d:\d\d", shown)
    assert freshness.when_text("2026-12-03T13:32:00") == shown
    assert freshness.hours_since("2026-12-03T12:00:00", NOW) == pytest.approx(2.0)


@pytest.mark.parametrize(
    "raw",
    ["//evil.example", "http://evil.example/x", "/\\evil.example", "javascript:alert(1)",
     "evil", "", "/a\nb", "/" + "x" * 400],
)  # fmt: skip
def test_the_button_never_returns_to_an_outside_address(raw):
    assert freshness.local_target(raw, "/runs") == "/runs"


def test_a_path_on_this_server_is_kept_and_the_message_is_added_to_its_query():
    assert freshness.local_target("/s/MU?range=1y", "/runs") == "/s/MU?range=1y"
    assert freshness.with_message("/s/MU?range=1y", "started") == "/s/MU?range=1y&msg=started"
    assert freshness.with_message("/portfolio?msg=busy", "started") == "/portfolio?msg=started"
    assert freshness.with_message("/runs", "empty") == "/runs?msg=empty"


def test_the_return_address_is_the_page_itself_without_the_live_and_message_parts():
    get = ("GET", "/s/MU", (("range", "1y"), ("live", "1"), ("msg", "started")))
    assert freshness.back_target(get, "/") == "/s/MU?range=1y"
    assert freshness.back_target(("GET", "/runs", ()), "/runs") == "/runs"
    assert freshness.back_target(("POST", "/assistant/ask", ()), "/assistant") == "/assistant"
    assert freshness.back_target(None, "/") == "/"


def line(started, working=False, demo=False, msg="", back="/portfolio"):
    return freshness.strip('<input name="csrf">', back, started, working, demo, NOW, msg)


def test_the_line_says_how_old_the_data_are_and_flags_old_ones():
    fresh = line("2026-12-03T12:00:00+00:00")
    assert 'data-live="fresh"' in fresh and "Data from <b>" in fresh and "2 hours ago" in fresh
    assert 'action="/runs/start"' in fresh and 'name="next" value="/portfolio"' in fresh
    assert ">Refresh data</button>" in fresh and "disabled" not in fresh and "old" not in fresh
    stale = line("2026-12-02T12:00:00+00:00")
    assert 'class="chip bad"' in stale and ">old<" in stale


def test_without_a_collection_the_line_offers_to_fetch_and_a_running_one_is_said():
    first = line(None)
    assert "No data yet" in first and ">Fetch data</button>" in first
    busy = line("2026-12-03T12:00:00+00:00", working=True)
    assert "Updating…" in busy and "<progress" in busy and "disabled" in busy
    assert "Data from" not in busy  # the old time would only mislead while it runs


def test_the_demo_line_says_the_data_are_invented_and_cannot_fetch():
    demo_line = line("2026-12-03T12:00:00+00:00", demo=True)
    assert "demo: invented data" in demo_line and "disabled" in demo_line
    assert "Nothing to fetch yet" in line(None, msg="empty")


# ── on the pages ─────────────────────────────────────────────────────────────────────────────


def test_every_page_carries_the_line_and_the_button_returns_to_that_page(desk):
    for path in ("/", "/portfolio", "/assistant", "/search?q=acme", "/s/ACMEX?range=1y", "/runs"):
        page = desk.get(path).text
        main = page.split('<main id="main">')[1]
        assert main.startswith('<div class="fresh" data-live="fresh"'), path
        assert "Data from <b>" in main and ">Refresh data</button>" in main, path
    page = desk.get("/s/ACMEX?range=1y&live=1&msg=started").text
    assert 'name="next" value="/s/ACMEX?range=1y"' in page  # live and msg are not the page
    assert 'name="next" value="/portfolio"' in desk.get("/portfolio").text.split("<main")[1]


def test_the_edit_page_is_left_alone(desk):
    assert 'class="fresh"' not in desk.get("/?edit=1").text


def test_a_page_without_a_collection_says_there_is_no_data_yet(desk, tmp_path):
    st = Store(os.environ["SOBERBULL_STORE"])
    st.db.execute("DELETE FROM run_items")
    st.db.execute("DELETE FROM runs")
    st.db.commit()
    st.close()
    page = desk.get("/portfolio").text.split('<main id="main">')[1]
    assert "No data yet" in page and ">Fetch data</button>" in page


def test_an_old_collection_is_flagged_at_the_top_of_every_page(desk):
    st = Store(os.environ["SOBERBULL_STORE"])
    old = (datetime.now(UTC) - timedelta(hours=30)).isoformat(timespec="seconds")
    st.db.execute("UPDATE runs SET started=?, finished=?", (old, old))
    st.db.commit()
    st.close()
    fresh = desk.get("/assistant").text.split('<main id="main">')[1].split("</div>")[0]
    assert 'class="chip bad"' in fresh and ">old<" in fresh and "ago)" in fresh


def test_the_button_starts_a_collection_and_comes_back_to_the_page(desk, monkeypatch):
    started = []
    monkeypatch.setattr(collector, "plan", lambda prof: ["x"])
    monkeypatch.setattr(collector, "collect_now", lambda prov: started.append(1))
    monkeypatch.setattr(collector, "is_running", lambda path=None: False)
    r = desk.post(
        "/runs/start",
        data={"csrf": csrf_of(desk), "next": "/s/ACMEX?range=1y"},
        headers=ORIGIN,
    )
    assert r.status_code == 303 and r.headers["location"] == "/s/ACMEX?range=1y&msg=started"
    for _ in range(100):
        if started:
            break
        import time

        time.sleep(0.02)
    assert started == [1]
    outside = desk.post(
        "/runs/start", data={"csrf": csrf_of(desk), "next": "//evil.example"}, headers=ORIGIN
    )
    assert outside.headers["location"] == "/runs?msg=started"
    monkeypatch.setattr(collector, "is_running", lambda path=None: True)
    busy = desk.post(
        "/runs/start", data={"csrf": csrf_of(desk), "next": "/portfolio?x=1"}, headers=ORIGIN
    )
    assert busy.headers["location"] == "/portfolio?x=1&msg=busy"


def test_nothing_to_collect_is_said_on_the_page_you_pressed_it_on(desk, monkeypatch):
    monkeypatch.setattr(collector, "plan", lambda prof: [])
    monkeypatch.setattr(collector, "is_running", lambda path=None: False)
    r = desk.post("/runs/start", data={"csrf": csrf_of(desk), "next": "/assistant"}, headers=ORIGIN)
    assert r.headers["location"] == "/assistant?msg=empty"
    assert "Nothing to fetch yet" in desk.get("/assistant?msg=empty").text


def test_while_a_collection_runs_every_page_keeps_the_line_current_without_reloading(
    desk,
    monkeypatch,
):
    monkeypatch.setattr("soberbull.dashboard.context.is_working", lambda app: True)
    r = desk.get("/assistant")
    page = r.text
    assert "Updating…" in page and "<progress" in page.split('<main id="main">')[1][:400]
    body_tag = page.split("<body ")[1].split(">")[0]
    assert "data-working" in body_tag and "data-live-stay" in body_tag
    assert 'data-live-url="/assistant?live=1"' in body_tag
    assert '<script src="/static/live.js" defer></script>' in page
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert 'http-equiv="refresh"' not in page  # nothing reloads what you may be typing
    monkeypatch.setattr("soberbull.dashboard.context.is_working", lambda app: False)
    quiet = desk.get("/assistant")
    assert "<script" not in quiet.text.lower() and "data-working" not in quiet.text
    assert "script-src" not in quiet.headers["content-security-policy"]


def test_a_page_that_reloads_itself_while_waiting_does_not_get_the_stay_mark(
    desk,
    monkeypatch,
):
    monkeypatch.setattr("soberbull.dashboard.context.is_working", lambda app: True)
    monkeypatch.setattr("soberbull.dashboard.pages.portfolio.is_working", lambda app: True)
    page = desk.get("/portfolio").text
    assert "data-working" in page and "data-live-stay" not in page  # it reloads when done
