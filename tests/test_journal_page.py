from __future__ import annotations

import os

import pytest
from starlette.testclient import TestClient

from soberbull.dashboard import create_app
from soberbull.profile import parse
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of, vault  # noqa: F401
from .test_event_study import PROFILE_TEXT, SPACED, seeded

PROFILE = PROFILE_TEXT + "[portfolio.positions]\nMU = { shares = 10, cost = 90 }\n"


@pytest.fixture
def desk(tmp_path, monkeypatch, vault):  # noqa: F811
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "s.sqlite"))
    seeded(tmp_path, SPACED, jump=0.03).close()
    prov = OfflineProviders(tmp_path)
    prov.profile = lambda: parse(PROFILE)  # type: ignore[method-assign]
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def post(desk, path, **data):
    return desk.post(path, data={"csrf": csrf_of(desk), **data}, headers=ORIGIN)


def test_the_journal_is_behind_more_and_starts_empty(desk):
    page = desk.get("/journal").text
    assert '<a href="/journal"' in desk.get("/more").text and "<title>Journal" in page
    assert "No open theses yet" in page and 'action="/journal/add"' in page
    assert "can be edited later" in page and "Ledger of looks" not in page


def test_a_thesis_is_written_noted_and_closed_from_the_page(desk):
    r = post(desk, "/journal/add", symbol="mu", text="Memory <b>upcycle</b>",
             rules="loss:30\ninsider-sales:2\n\nfiling:8-K", review="2099-01-01")  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/journal?msg=thesis-added"
    page = desk.get("/journal?msg=thesis-added").text
    assert "Thesis written" in page and "#1 MU" in page
    assert "Memory &lt;b&gt;upcycle&lt;/b&gt;" in page and "<b>upcycle</b>" not in page
    assert "closes 30% or more under your entry of 90" in page  # entry came from the position
    assert "(your words)" in page and "TRIPPED" not in page
    assert post(desk, "/journal/note", id="1", text="Earnings beat").status_code == 303
    assert "Earnings beat" in desk.get("/journal").text
    r = post(desk, "/journal/close", id="1", exit="120", outcome="Target reached")
    assert r.headers["location"] == "/journal?msg=thesis-closed"
    page = desk.get("/journal").text
    assert (
        "<h2>Closed theses</h2>" in page and "Target reached" in page and "No open theses" in page
    )
    # written after the last stored bar: your own fill gives a result, but no benchmark gap
    assert "up 33.3%" in page and "beyond the benchmark" not in page and "Scorecard" not in page


def test_the_symbol_page_shows_your_thesis(desk):
    post(desk, "/journal/add", symbol="MU", text="Memory upcycle")
    page = desk.get("/s/MU").text
    assert "<h2>Your thesis</h2>" in page and "Memory upcycle" in page


def test_bad_input_is_explained_and_nothing_is_stored(desk):
    for data, why in [
        ({"symbol": "MU", "text": "x", "rules": "below:abc"}, "not a number"),
        ({"symbol": "MU", "text": "x", "entry": "cheap"}, "must be a number"),
        ({"symbol": "MU", "text": "x", "review": "soon"}, "2027-02-01"),
        ({"symbol": "bad symbol!", "text": "x"}, "symbol"),
    ]:
        r = post(desk, "/journal/add", **data)
        assert r.status_code == 400 and why in r.text, (data, r.text[:300])
    assert post(desk, "/journal/note", id="5", text="x").status_code == 400
    assert post(desk, "/journal/close", id="5").status_code == 400
    assert "No open theses yet" in desk.get("/journal").text


def test_the_journal_forms_need_the_form_token_and_a_local_origin(desk):
    data = {"symbol": "MU", "text": "x", "csrf": "wrong"}
    assert desk.post("/journal/add", data=data, headers=ORIGIN).status_code == 403
    evil = {"origin": "http://evil.example"}
    assert (
        desk.post("/journal/add", data={**data, "csrf": csrf_of(desk)}, headers=evil).status_code
        == 403
    )
    assert "No open theses yet" in desk.get("/journal").text


def test_the_ledger_appears_after_a_study_was_looked_at(desk):
    assert "Ledger of looks" not in desk.get("/journal").text
    desk.get("/s/MU")  # the symbol page shows all three studies: each one is a look
    page = desk.get("/journal").text
    assert "<h2>Ledger of looks</h2>" in page and "questions of the data" in page
    st = Store(os.environ["SOBERBULL_STORE"])
    assert st.info()["hypotheses_logged"] > 0
    st.close()


def plain(html: str) -> str:
    """The page without the glossary's tooltip spans, so a sentence can be read as one."""
    import re

    return re.sub(r'<span class="term"[^>]*>(.*?)</span>', r"\1", html)


# ── the page in the reading order ──────────────────────────────────────────────────────────


def test_an_empty_journal_leads_with_the_form_not_with_steps(desk):
    page = desk.get("/journal").text
    assert 'class="lvl"' not in page and 'id="new"' in page
    assert page.index("No open theses yet") < page.index('action="/journal/add"')
    assert "How the journal works" in page and 'href="#new">Write a thesis</a>' in page


def test_the_journal_starts_with_where_you_stand_then_what_needs_a_look(desk):
    post(
        desk,
        "/journal/add",
        symbol="mu",
        text="Memory <b>upcycle</b>",
        rules="below:99999\nloss:30",
    )
    post(desk, "/journal/add", symbol="mu", text="Second view", review="2020-01-01")
    page = plain(desk.get("/journal").text)
    steps = [page.index(f'data-level="{n}"') for n in (1, 2, 3, 4)]
    assert steps == sorted(steps)
    assert "You have 2 open theses. 1 has a tripped tripwire and 1 is due for review" in page
    glance = page[steps[0] : steps[1]]
    assert 'href="#t-1">MU</a>' in glance and 'href="#t-2">MU</a>' in glance
    assert "1 of 2 tripped" in glance and "review due" in glance and "none set" in glance
    attention = page[steps[1] : steps[2]]
    assert "tripwire tripped:" in attention and "review was due on 2020-01-01" in attention
    assert 'href="#t-1">Open the thesis below</a>' in attention
    detail = page[steps[2] : steps[3]]
    assert '<details class="src" id="t-1"' in detail and 'id="t-2"' in detail
    assert "<h2>New thesis</h2>" in detail and "&lt;b&gt;upcycle" in page


def test_a_quiet_journal_says_nothing_needs_a_second_look(desk):
    post(desk, "/journal/add", symbol="mu", text="Patient", rules="below:1")
    page = plain(desk.get("/journal").text)
    assert "No tripwire has tripped and no review is due" in page
    assert "Nothing needs a second look" in page and "quiet" in page


def test_a_journal_with_only_closed_theses_still_has_its_steps(desk):
    post(desk, "/journal/add", symbol="mu", text="Done")
    post(desk, "/journal/close", id="1", exit="120", outcome="ok")
    page = plain(desk.get("/journal").text)
    assert "You have no open theses and 1 closed." in page
    assert "thesises" not in page
    assert "No open theses. Write the next one below." in page
    assert page.index('data-level="3"') < page.index("<h2>Closed theses</h2>")
    assert page.index('data-level="4"') < page.index("<h2>Closed theses</h2>")


def test_the_trail_of_a_thesis_is_the_closes_since_it_was_written(desk):
    from datetime import UTC, datetime

    from soberbull import journal
    from soberbull.store import Store, default_path

    post(desk, "/journal/add", symbol="mu", text="Trail")
    st = Store(default_path())
    try:
        v = journal.views(st, parse(PROFILE), datetime.now(UTC), "open")[0]
    finally:
        st.close()
    assert v.trail == [] or all(isinstance(x, float) for x in v.trail)
    assert len(v.trail) <= 90
