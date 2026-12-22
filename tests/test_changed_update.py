"""What changed as cards, the Update button, and pages that reload themselves while fetching."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from soberbull import demo, glance
from soberbull.dashboard import create_app
from soberbull.dashboard.glance_view import changes_html, describe

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of


def item(kind: str, text: str, short: str = "", tier: str = "attention", why: bool = False):
    sym = text.split(":")[0].split(" ")[0]
    return {
        "tier": tier,
        "symbol": sym,
        "text": text,
        "short": short or text,
        "why": why,
        "kind": kind,
    }


def test_each_kind_of_item_becomes_a_title_and_a_detail_in_plain_words():
    trip = describe(item("tripwire", "MU: tripwire of your thesis #2 fired: closes at or below 75"))
    assert (
        trip["title"] == "Your tripwire fired"
        and trip["detail"] == "Closes at or below 75 (thesis #2)"
    )
    assert trip["links"] == [("Open the journal", "/journal")]
    move = describe(
        item(
            "move",
            "MU fell 5.2% on 2026-11-18, a much bigger move than usual (z = -2.9 against its "
            "60-day volatility).",
            "MU fell 5.2%",
            why=True,
        )
    )
    assert (
        move["title"] == "Fell 5.2%"
        and move["detail"] == "On 2026-11-18, a much bigger move than usual."
    )
    assert "z = -2.9" in move["tip"] and "z =" not in move["detail"]
    filing = describe(
        item("filing", "MU filed 8-K on 2026-11-19: reported quarterly results (earnings)")
    )
    assert (
        filing["title"] == "Reported quarterly results (earnings)"
        and filing["detail"] == "8-K filed 2026-11-19"
    )
    buy = describe(
        item("insider", "MU: Chief Financial Officer (A B) bought 1,200 shares at $76.40")
    )
    assert buy["title"] == "Insider purchase"
    review = describe(item("review", "MU: your review of thesis #1 was due on 2026-11-01"))
    assert review["title"] == "Thesis review is due" and "Due 2026-11-01" in review["detail"]
    other = describe(item("", "MU: something else", "MU: something else"))
    assert other["title"] == "Something else" and other["detail"] == "something else"


def digest_with(items: list[dict]):
    from soberbull import morning

    d = morning.Digest(generated="2026-11-19T08:00:00+00:00")
    d.rows = [{"symbol": "MU", "close": 71.4, "ret1": -0.052, "ret5": -0.01}]
    d.items = items
    return d


def test_the_cards_group_by_symbol_put_attention_first_and_fold_routine_away():
    d = digest_with(
        [
            item("filing", "MU filed 8-K on 2026-11-19: a routine disclosure", tier="info"),
            item("tripwire", "MU: tripwire of your thesis #1 fired: below 75"),
            item("insider", "MU: 4 insider reports, all routine", tier="routine"),
        ]
    )
    d.checks = {"MU": ["Change in the average return: shifted"]}
    html = changes_html(d, glance.glances(d))
    assert "3 things across 1 symbol; 1 routine item(s) set aside." in html
    assert html.index("Your tripwire fired") < html.index("A routine disclosure")  # attention first
    assert 'class="crow attention"' in html and 'class="crow info"' in html
    assert "Unusual against its own history" in html and "Routine, set aside (1)" in html
    assert 'class="chg look"' in html and "/s/MU" in html
    quiet = changes_html(digest_with([]), [])
    assert "Nothing new needs your attention" in quiet


@pytest.fixture
def desk(tmp_path, monkeypatch):
    folder = tmp_path / "demo"
    demo.build(folder)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (folder / "config.toml").read_text()
    app = create_app(TOKEN, 8765, prov)
    c = TestClient(app, base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    c.app_ = app
    return c


def test_the_overview_offers_to_update_the_data_and_reloads_itself_while_it_runs(desk, monkeypatch):
    page = desk.get("/").text
    assert 'action="/runs/start"' in page and 'name="next" value="/"' in page
    assert "Update data now" in page and 'http-equiv="refresh"' not in page
    from soberbull.dashboard.desk import catalog
    from soberbull.dashboard.pages import overview

    monkeypatch.setattr(overview, "is_working", lambda app: True)
    monkeypatch.setattr(catalog, "is_working", lambda app: True)
    busy = desk.get("/").text
    assert 'http-equiv="refresh" content="4;url=/?live=1"' in busy and "updating…" in busy
    assert "Update data now" not in busy


def test_the_update_button_returns_to_the_page_it_was_pressed_on_and_only_there(desk, monkeypatch):
    token = csrf_of(desk)
    monkeypatch.setenv("SOBERBULL_DEMO", "1")
    r = desk.post("/runs/start", data={"csrf": token, "next": "/"}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/?msg=demo-off"
    r = desk.post("/runs/start", data={"csrf": token, "next": "//evil.example"}, headers=ORIGIN)
    assert r.headers["location"] == "/runs?msg=demo-off"  # an unknown target means the Runs page
    r = desk.post("/runs/start", data={"csrf": token}, headers=ORIGIN)
    assert r.headers["location"] == "/runs?msg=demo-off"
    assert "Demo: live collection is switched off" in desk.get("/?msg=demo-off").text


def test_portfolio_and_runs_reload_while_a_ticker_is_being_fetched(desk):
    assert 'http-equiv="refresh"' not in desk.get("/portfolio").text
    desk.app_.state.ticker_jobs = [
        {"symbol": "MU", "state": "fetching", "setup": "s", "outcomes": [], "missing": []}
    ]
    page = desk.get("/portfolio").text
    assert 'http-equiv="refresh" content="4;url=/portfolio?live=1"' in page
    assert "updates itself every few seconds" in page
    assert "Reload this page (F5)" not in page
    assert 'http-equiv="refresh" content="4;url=/runs?live=1"' in desk.get("/runs").text
    desk.app_.state.ticker_jobs = [
        {"symbol": "MU", "state": "done", "setup": "s", "outcomes": [], "missing": []}
    ]
    assert 'http-equiv="refresh"' not in desk.get("/portfolio").text


def test_an_old_collection_is_flagged_next_to_the_button(desk, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from soberbull.store import Store

    st = Store(__import__("os").environ["SOBERBULL_STORE"])
    old = (datetime.now(UTC) - timedelta(hours=30)).isoformat(timespec="seconds")
    st.db.execute("UPDATE runs SET started=?, finished=?", (old, old))
    st.db.commit()
    st.close()
    page = desk.get("/").text
    assert "30 h old" in page and "Update data now" in page
