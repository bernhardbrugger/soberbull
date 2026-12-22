"""The desk builder: the layout file, the editing functions and the edit mode of the Overview."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import pytest
from starlette.testclient import TestClient

from soberbull import demo
from soberbull.connectors import ConnectorError
from soberbull.dashboard import create_app
from soberbull.dashboard.desk import model

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of


@pytest.fixture(autouse=True)
def _layout_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_DESK", str(tmp_path / "desk.json"))


def ids(placed) -> list[str]:
    return [i for i, _ in placed]


def test_with_no_file_the_default_desk_is_used_and_every_default_widget_exists():
    assert model.load() == model.reset()
    assert [i for i, _ in model.DEFAULT if i not in model.REGISTRY] == []
    assert ids(model.load())[:3] == ["portfolio_chart", "coming_up", "glance"]
    assert {w.category for w in model.REGISTRY.values()} <= set(model.CATEGORIES)
    assert all(model.MIN_SPAN <= w.span <= model.MAX_SPAN for w in model.REGISTRY.values())


def test_a_layout_is_cleaned_saved_and_read_back(tmp_path):
    messy = {
        "widgets": [
            {"id": "glance", "span": 99},  # too wide: the most there is
            {"id": "glance", "span": 6},  # a repeat is ignored
            {"id": "gone_widget", "span": 12},  # an unknown id is ignored
            {"id": "context", "span": 1},  # too narrow: the least there is
            {"id": "changes", "size": "half"},  # the first version's words still read
            {"id": "watchlist", "size": "full"},
            {"id": "coming_up"},  # no width: the widget's own
            "nonsense",
        ]
    }
    assert model.clean(messy) == [
        ("glance", 12), ("context", 3), ("changes", 6), ("watchlist", 12), ("coming_up", 12),
    ]  # fmt: skip
    model.save([("context", 6), ("glance", 12)])
    assert model.load() == [("context", 6), ("glance", 12)]
    data = json.loads((tmp_path / "desk.json").read_text())
    assert data["version"] == 4 and data["widgets"][0] == {"id": "context", "span": 6}
    model.save([])  # an empty desk is a choice and stays empty
    assert model.load() == []
    (tmp_path / "desk.json").write_text("not json")
    assert model.load() == model.reset()
    (tmp_path / "desk.json").write_text(  # a file from the first version
        json.dumps(
            {
                "version": 1,
                "widgets": [{"id": "glance", "size": "full"}, {"id": "context", "size": "half"}],
            }
        )
    )
    assert model.load() == [("glance", 12), ("context", 6)]


def test_the_layout_string_from_the_script_is_parsed_defensively():
    assert model.parse_layout("glance:12,context:6,nope:4,glance:3") == [
        ("glance", 12),
        ("context", 6),
    ]
    assert model.parse_layout("glance,context:x") == [
        ("glance", model.REGISTRY["glance"].span),
        ("context", model.REGISTRY["context"].span),
    ]
    assert model.parse_layout("") == [] and model.parse_layout(",,") == []


def test_the_editing_functions_are_plain_and_safe():
    base = [("glance", 12), ("changes", 12), ("context", 6)]
    assert model.add(base, "watchlist") == [*base, ("watchlist", 12)]
    assert model.add(base, "watchlist", 4)[-1] == ("watchlist", 4)
    assert model.add(base, "glance") == base and model.add(base, "nope") == base
    assert model.remove(base, "changes") == [("glance", 12), ("context", 6)]
    assert ids(model.move(base, "changes", "up")) == ["changes", "glance", "context"]
    assert ids(model.move(base, "glance", "up")) == ids(base)  # already first
    assert ids(model.move(base, "context", "down")) == ids(base)  # already last
    # no width given: step through full, two thirds, half, a third, and round again
    assert [model.resize([("glance", w)], "glance")[0][1] for w in (12, 8, 6, 4, 5)] == [
        8,
        6,
        4,
        12,
        12,
    ]
    assert model.resize(base, "glance", 4)[0] == ("glance", 4)
    assert model.resize(base, "glance", "7")[0] == ("glance", 7)
    assert model.resize(base, "glance", 50)[0] == ("glance", 12)
    # reordering: the order given, widths kept, a new one added, an unlisted one dropped
    assert model.reorder(base, ["context", "watchlist", "glance", "x"]) == [
        ("context", 6),
        ("watchlist", 12),
        ("glance", 12),
    ]


@pytest.fixture
def client(tmp_path, monkeypatch):
    folder = tmp_path / "demo"
    demo.build(folder)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (folder / "config.toml").read_text()
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def order_on(page: str) -> list[str]:
    import re

    return re.findall(r'<section class="w(?: editing)?" data-widget="(\w+)"', page)


def test_the_overview_shows_the_widgets_in_your_order_and_no_controls(client):
    page = client.get("/").text
    assert order_on(page)[:2] == ["portfolio_chart", "coming_up"]
    assert 'class="wbar"' not in page.split("</style>")[1] and 'id="toolbox"' not in page
    assert "Edit your desk" in page and 'href="/?edit=1"' in page
    assert '<section class="w" data-widget="watchlist" data-span="12" style="--span:12"' in page
    model.save([("changes", 12), ("glance", 8)])
    page = client.get("/").text
    assert order_on(page) == ["changes", "glance"] and 'data-span="8" style="--span:8"' in page


def test_edit_mode_shows_frames_width_buttons_and_the_searchable_toolbox(client):
    body = client.get("/?edit=1").text.split("</style>")[1]
    assert "Editing your desk" in body and "Done editing" in body and 'id="editbar"' in body
    for needle in (
        'class="wbar"',
        'class="wgrip"',
        'aria-roledescription="draggable widget"',
        'action="/desk/move"',
        'action="/desk/size"',
        'action="/desk/remove"',
        'id="undo"',
        'id="redo"',
        'id="desk-live"',
        'id="toolsearch"',
        'data-min="3" data-max="12"',
    ):
        assert needle in body, needle
    assert 'name="span" value="4"' in body and 'name="span" value="12"' in body  # the presets
    assert 'class="wctl on"' in body  # the current width is marked
    assert 'id="toolbox"' in body and 'data-tool="glance"' in body and "on your desk" in body
    assert 'data-cat="Overview"' in body and 'data-cat="System"' in body
    assert 'data-hay="your stocks' in body  # what the search looks through
    model.save([("glance", 12)])
    body = client.get("/?edit=1").text.split("</style>")[1]
    assert 'action="/desk/add"' in body and "Back to the standard desk" in body
    assert body.count('class="wbar"') == 1


def test_the_buttons_change_the_layout_and_return_to_edit_mode(client):
    token = csrf_of(client)
    post = lambda path, **data: client.post(  # noqa: E731
        path, data={"csrf": token, **data}, headers=ORIGIN
    )
    model.save([("glance", 12), ("changes", 12)])
    r = post("/desk/move", id="changes", dir="up")
    assert r.status_code == 303 and r.headers["location"].startswith("/?edit=1")
    assert ids(model.load()) == ["changes", "glance"]
    post("/desk/size", id="glance", span="6")
    assert model.load()[1] == ("glance", 6)
    post("/desk/size", id="glance")  # no width: the next preset
    assert model.load()[1] == ("glance", 4)
    post("/desk/remove", id="changes")
    assert ids(model.load()) == ["glance"]
    post("/desk/add", id="context")
    assert model.load()[-1] == ("context", 6)  # added with its own width
    post("/desk/add", id="no_such_widget")
    assert ids(model.load()) == ["glance", "context"]
    post("/desk/reset")
    assert model.load() == model.reset()
    bad = client.post("/desk/remove", data={"id": "glance", "csrf": "bad"}, headers=ORIGIN)
    assert bad.status_code == 403


def test_the_script_saves_the_whole_layout_at_once_and_gets_back_what_was_kept(client):
    token = csrf_of(client)
    model.save([("glance", 12), ("changes", 12)])
    r = client.post(
        "/desk/save",
        data={"layout": "changes:12,watchlist:8,glance:5,evil:3,glance:9", "csrf": token},
        headers=ORIGIN,
    )
    assert r.status_code == 200 and r.text == "changes:12,watchlist:8,glance:5"
    assert model.load() == [("changes", 12), ("watchlist", 8), ("glance", 5)]
    assert client.post("/desk/save", data={"layout": "", "csrf": token}, headers=ORIGIN).text == ""
    assert model.load() == []


def test_one_widget_can_be_fetched_as_an_edit_frame_without_a_reload(client):
    page = client.get("/desk/widget?id=glance&span=6")
    assert page.status_code == 200 and page.text.startswith('<section class="w editing"')
    assert 'data-widget="glance" data-span="6" style="--span:6"' in page.text
    assert 'class="wgrip"' in page.text and 'action="/desk/remove"' in page.text
    assert "<script" not in page.text.lower()
    assert client.get("/desk/widget?id=nope").status_code == 404
    assert 'data-span="12"' in client.get("/desk/widget?id=glance&span=banana").text.replace(
        "6", "x"
    )
    assert TestClient(client.app, base_url=BASE).get("/desk/widget?id=glance").status_code == 401


def test_a_desk_without_widgets_is_empty_not_broken(client):
    model.save([])
    page = client.get("/").text
    assert 'class="desk cards"' in page and "<h2>Your stocks</h2>" not in page


def test_the_demo_keeps_its_own_desk_file(tmp_path):
    env = demo.use(tmp_path / "d")
    assert env["SOBERBULL_DESK"].endswith("desk.json") and str(tmp_path) in env["SOBERBULL_DESK"]


# ── the script and the policy ──────────────────────────────────────────────────────────────


def test_the_script_is_served_by_the_dashboard_and_only_edit_mode_may_run_it(client):
    js = client.get("/static/desk.js")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    assert "/desk/save" in js.text and "pointerdown" in js.text and "innerHTML" not in js.text
    assert "eval(" not in js.text and "http://" not in js.text and "https://" not in js.text
    bare = TestClient(client.app, base_url=BASE)  # no cookie: not served to anyone else
    assert bare.get("/static/desk.js").status_code == 401

    normal = client.get("/")
    assert "<script" not in normal.text.lower()
    assert "script-src" not in normal.headers["content-security-policy"]
    assert "data-csrf=" not in normal.text
    edit = client.get("/?edit=1")
    policy = edit.headers["content-security-policy"]
    assert '<script src="/static/desk.js" defer></script>' in edit.text
    assert "script-src 'self'" in policy and "connect-src 'self'" in policy
    assert "default-src 'none'" in policy and "unsafe-inline" not in policy.split("style-src")[0]
    assert "x-qd-scripts" not in edit.headers and "data-csrf=" in edit.text
    assert edit.text.lower().count("<script") == 1  # no inline script, one external file
    for path in ("/glossary", "/setup", "/journal", "/assistant"):
        other = client.get(path)
        assert "<script" not in other.text.lower(), path
        assert "script-src" not in other.headers["content-security-policy"], path


def test_no_bare_check_rule_styles_the_status_cards(client):
    """`check` is also a status word (a card to glance at); a rule for `.check` alone once turned
    those cards into flex rows. The checkbox label has its own, more specific selector."""
    import re

    css = client.get("/").text.split("<style>")[1].split("</style>")[0]
    assert re.search(r"(?<![.\w-])\.check\s*[{,]", css) is None
    assert "label.check{" in css and ".tickbox{" in css


# ── the search-interest widget ─────────────────────────────────────────────────────────────


def build_client(tmp_path, monkeypatch, profile_edit=lambda text: text):
    folder = tmp_path / "demo"
    demo.build(folder)
    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(folder / "store.sqlite"))
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.setenv("SOBERBULL_CACHE", str(tmp_path / "cache"))
    prov = OfflineProviders(tmp_path)
    prov.profile_text = profile_edit((folder / "config.toml").read_text())
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c, prov


def test_the_demo_desk_shows_search_interest_with_a_line_per_word_and_an_honest_note(client):
    model.save([("search_interest", 12)])
    page = client.get("/").text
    assert "<span>What people search for</span></h2>" in page
    assert "Acme Robotics" in page and "Moonshot Mining" in page
    assert 'class="spark flat"' in page and 'aria-label="search interest for Acme Robotics' in page
    assert "own busiest day" in page and "Not a signal" in page
    assert "searches used" not in page  # no key here, so no spending is shown
    assert 'action="/desk/fetch-trends"' not in page


def test_the_widget_shows_the_spending_and_a_fetch_button_when_a_key_is_set(tmp_path, monkeypatch):
    monkeypatch.setenv("SERPAPI_API_KEY", "k")
    c, _ = build_client(tmp_path, monkeypatch)
    model.save([("search_interest", 12)])
    page = c.get("/").text
    assert "0 of 100 searches used this month" in page
    assert 'action="/desk/fetch-trends"' in page and "Fetch again" in page


def test_without_data_the_widget_says_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    monkeypatch.setattr(  # only the process environment counts (not this machine's vault)
        "soberbull.envvars.lookup",
        lambda name: (
            (os.environ.get(name), "environment") if os.environ.get(name) else (None, None)
        ),
    )
    strip = lambda text: text.replace(  # noqa: E731
        '  "google-trends:Acme_Robotics", "google-trends:Moonshot_Mining",\n', ""
    )
    model.save([("search_interest", 12)])
    c, _ = build_client(tmp_path, monkeypatch, strip)
    page = c.get("/").text
    assert "needs your own SerpApi key" in page and 'href="/setup"' in page
    monkeypatch.setenv("SERPAPI_API_KEY", "k")
    page = c.get("/").text
    assert "Add the words to track" in page and "google-trends:Micron_Technology" in page

    def one_new(text):
        return strip(text).replace('"cftc:GOLD",\n', '"cftc:GOLD", "google-trends:Brand_New",\n')

    c, _ = build_client(tmp_path, monkeypatch, one_new)
    page = c.get("/").text
    assert "1 word tracked, nothing fetched yet" in page and "uses 1 of your SerpApi" in page
    assert 'action="/desk/fetch-trends"' in page


def test_fetching_runs_the_collector_for_the_tracked_words_and_reports_failures(
    tmp_path, monkeypatch
):
    import pandas as pd

    monkeypatch.setenv("SERPAPI_API_KEY", "k")
    c, prov = build_client(
        tmp_path,
        monkeypatch,
        lambda text: text.replace("google-trends:Moonshot_Mining", "google-trends:Brand_New"),
    )
    model.save([("search_interest", 12)])
    asked = []

    class Source:
        def series(self, series_id, days=400):
            asked.append(series_id)
            if series_id == "Acme_Robotics":
                raise ConnectorError("google-trends: this month's 2 searches are used")
            return pd.DataFrame(
                {"value": [10.0, 55.0]}, index=pd.to_datetime(["2026-11-20", "2026-11-21"])
            )

    prov.macro = lambda name: Source()  # type: ignore[method-assign]
    token = csrf_of(c)
    r = c.post("/desk/fetch-trends", data={"csrf": token}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/?msg=trends-failed"
    assert sorted(asked) == ["Acme_Robotics", "Brand_New"]
    page = c.get("/").text
    assert "Brand New" in page and "Acme Robotics: " in page  # fetched; the failure has its reason
    bad = c.post("/desk/fetch-trends", data={"csrf": "bad"}, headers=ORIGIN)
    assert bad.status_code == 403


# ── the symbol pages have a desk of their own ──────────────────────────────────────────────


def test_each_page_keeps_its_own_layout_in_one_file(tmp_path):
    assert model.load("symbol") == model.reset("symbol")
    assert [i for i, _ in model.DEFAULT_SYMBOL if i not in model.REGISTRY] == []
    model.save([("sym_chart", 12), ("sym_news", 6)], "symbol")
    assert model.load("symbol") == [("sym_chart", 12), ("sym_news", 6)]
    assert model.load() == model.reset()  # the Overview was never touched
    model.save([("glance", 8)])
    assert model.load() == [("glance", 8)] and model.load("symbol")[0] == ("sym_chart", 12)
    data = json.loads((tmp_path / "desk.json").read_text())
    assert data["version"] == 4 and data["pages"]["symbol"][0] == {"id": "sym_chart", "span": 12}
    # a widget of one page cannot be put on the other, in a file or by an edit
    assert model.clean({"widgets": [{"id": "glance"}, {"id": "sym_chart"}]}) == [("glance", 12)]
    assert model.parse_layout("glance:12,sym_chart:6", "symbol") == [("sym_chart", 6)]
    assert model.add([], "glance", None, "symbol") == []
    assert model.add([], "sym_chart", None, "symbol") == [("sym_chart", 8)]
    assert model.reorder([], ["glance", "sym_news"], "symbol") == [("sym_news", 7)]
    (tmp_path / "desk.json").write_text('{"version": 2, "widgets": [{"id": "glance"}]}')
    assert model.load() == [("glance", 12)] and model.load("symbol") == model.reset("symbol")


def test_the_symbol_page_is_a_desk_and_keeps_its_content(client):
    page = client.get("/s/ACMEX").text
    for heading in (
        "What changed", "Is anything unusual?", "Insiders, 90 days", "After past events",
        "Chatter and searches",
    ):  # fmt: skip
        assert f"<h2>{heading}</h2>" in page, heading
    assert 'data-widget="sym_chart"' in page and 'class="chartbox"' in page
    assert 'href="/s/ACMEX?edit=1"' in page and "Edit this page" in page
    assert "<script" not in page.lower() and 'class="wbar"' not in page.split("</style>")[1]
    assert "Reddit" in page and "Acme Robotics" in page  # chatter and searches, from the demo store
    model.save([("sym_chart", 12)], "symbol")
    slim = client.get("/s/ACMEX").text
    assert 'data-widget="sym_chart"' in slim and "<h2>What changed</h2>" not in slim


def test_the_symbol_editor_uses_the_same_frames_and_only_this_pages_widgets(client):
    page = client.get("/s/ACMEX?edit=1").text
    body = page.split("</style>")[1]
    assert "Editing this page" in body and 'href="/s/ACMEX"' in body and "Done editing" in body
    assert 'data-page="symbol" data-symbol="ACMEX"' in body
    assert 'name="page" value="symbol"' in body and 'name="symbol" value="ACMEX"' in body
    assert 'data-tool="sym_chart"' in body and 'data-tool="glance"' not in body
    assert "on this page" in body and "Back to the standard page" in body
    assert '<script src="/static/desk.js" defer></script>' in page
    edit = client.get("/s/ACMEX?edit=1")
    assert "script-src 'self'" in edit.headers["content-security-policy"]
    plain = client.get("/s/ACMEX")
    assert "script-src" not in plain.headers["content-security-policy"]
    assert client.get("/?edit=1").text.count('data-page="overview"') == 1  # the Overview as before


def test_the_buttons_and_the_script_change_the_symbol_layout_and_come_back_to_the_symbol(client):
    token = csrf_of(client)
    where = {"page": "symbol", "symbol": "ACMEX", "csrf": token}
    post = lambda path, **data: client.post(path, data={**where, **data}, headers=ORIGIN)  # noqa: E731
    model.save([("sym_chart", 12), ("sym_news", 12)], "symbol")
    overview_before = model.load()
    r = post("/desk/move", id="sym_news", dir="up")
    assert r.status_code == 303 and r.headers["location"].startswith("/s/ACMEX?edit=1")
    assert ids(model.load("symbol")) == ["sym_news", "sym_chart"]
    post("/desk/size", id="sym_news", span="6")
    assert model.load("symbol")[0] == ("sym_news", 6)
    post("/desk/remove", id="sym_news")
    assert ids(model.load("symbol")) == ["sym_chart"]
    post("/desk/add", id="sym_filings")
    post("/desk/add", id="glance")  # the Overview's widget: refused here
    assert ids(model.load("symbol")) == ["sym_chart", "sym_filings"]
    saved = post("/desk/save", layout="sym_filings:6,glance:12,sym_chart:8")
    assert saved.text == "sym_filings:6,sym_chart:8"
    assert post("/desk/reset").headers["location"] == "/s/ACMEX?edit=1#toolbox"
    assert model.load("symbol") == model.reset("symbol")
    assert model.load() == overview_before  # none of it touched the Overview
    odd = post("/desk/move", id="sym_chart", dir="down", symbol="not a ticker!")
    assert odd.headers["location"].startswith("/?edit=1")  # an unclear symbol means the Overview


def test_one_symbol_widget_can_be_fetched_as_a_frame_for_its_symbol(client):
    got = client.get("/desk/widget?id=sym_checks&span=6&page=symbol&symbol=ACMEX")
    assert got.status_code == 200 and got.text.startswith('<section class="w editing"')
    assert 'data-widget="sym_checks"' in got.text and 'name="symbol" value="ACMEX"' in got.text
    assert "<h2>Is anything unusual?</h2>" in got.text
    assert client.get("/desk/widget?id=glance&page=symbol&symbol=ACMEX").status_code == 404
    assert client.get("/desk/widget?id=sym_chart&page=symbol&symbol=ZZZZ").status_code == 404
    assert client.get("/desk/widget?id=sym_chart").status_code == 404  # no page: the Overview's


# ── handling: the way around a long page ───────────────────────────────────────────────────


def test_a_long_overview_offers_an_on_this_page_bar_that_links_to_the_widgets_on_show(client):
    model.save([("glance", 12), ("coming_up", 12), ("watchlist", 12), ("changes", 12)])
    page = client.get("/").text
    assert '<nav class="jump" aria-label="On this page">' in page
    for wid, label in (
        ("glance", "Your stocks"), ("coming_up", "Coming up"), ("watchlist", "Watchlist"),
        ("changes", "What changed"),
    ):  # fmt: skip
        assert f'<a href="#w-{wid}">{label}</a>' in page and f'id="w-{wid}"' in page
    model.save([("glance", 12), ("coming_up", 12)])  # too short a page to need one
    assert 'class="jump"' not in client.get("/").text
    model.save([("glance", 12), ("coming_up", 12), ("watchlist", 12), ("changes", 12)])
    assert 'class="jump"' not in client.get("/?edit=1").text  # the editor has its own bar
    model.save([("portfolio_line", 12), ("status", 12), ("setup_hint", 6), ("store_info", 12)])
    assert 'class="jump"' not in client.get("/").text  # widgets with no short name are not listed


def test_the_symbol_page_has_the_bar_too_and_only_for_what_is_on_it(client):
    page = client.get("/s/ACMEX").text
    assert 'class="jump"' in page and '<a href="#w-sym_chart">Chart</a>' in page
    model.save([("sym_chart", 12), ("sym_checks", 6)], "symbol")
    assert 'class="jump"' not in client.get("/s/ACMEX").text


def test_what_sticks_below_the_header_clears_it_and_the_phone_nav_does_not_wrap():
    """Regressions seen in screenshots: the edit bar and toolbox sat under the sticky header
    (they assumed 50px, the header with its ticker is about 90), and on a phone the nav wrapped
    into three rows because a later desktop rule kept `flex-wrap:wrap`."""
    from soberbull.dashboard.desk_css import DESK_CSS
    from soberbull.dashboard.style import LAYOUT_CSS

    assert ":root{--hh:" in DESK_CSS
    for rule in (".editbar{position:sticky;top:var(--hh)", ".jump{position:sticky;top:var(--hh)"):
        assert rule in DESK_CSS, rule
    assert "top:58px" not in DESK_CSS and "top:132px" not in DESK_CSS
    phone = LAYOUT_CSS.split("@media (max-width:720px){")[1]
    assert "flex-wrap:nowrap" in phone.split("nav a{")[0] and "header{position:static}" in phone


# ── views: named layouts of a page ─────────────────────────────────────────────────────────


def test_views_are_made_from_what_you_see_switched_and_deleted_without_touching_main(tmp_path):
    model.save([("glance", 12), ("changes", 12)])
    assert model.view_names() == ["Main"] and model.active_view() == "Main"
    assert model.add_view("overview", "Morning") == "Morning"
    assert model.active_view() == "Morning" and model.load() == [("glance", 12), ("changes", 12)]
    model.save([("watchlist", 8)])  # edits now go to the view in use
    assert model.load() == [("watchlist", 8)]
    assert model.switch_view("overview", "Main") == "Main"
    assert model.load() == [("glance", 12), ("changes", 12)]  # Main was left as it was
    assert model.view_names() == ["Main", "Morning"]
    assert model.switch_view("overview", "Nope") == "Main"  # an unknown name changes nothing
    model.switch_view("overview", "Morning")
    assert model.delete_view("overview", "Main") is False  # Main stays
    assert model.delete_view("overview", "Morning") is True
    assert model.active_view() == "Main" and model.view_names() == ["Main"]
    data = json.loads((tmp_path / "desk.json").read_text())
    assert data["widgets"][0] == {"id": "glance", "span": 12} and data["views"]["overview"] == {}


def test_view_names_are_checked_and_each_page_has_its_own_views():
    for bad in ("", "  ", "-x", "a" * 25, "a/b", "<b>", "Main", "main"):
        assert model.add_view("overview", bad) is None, bad
    assert model.add_view("overview", "  Deep   dive ") == "Deep dive"  # spaces are tidied
    assert model.add_view("overview", "deep dive") is None  # a name is new, whatever its case
    assert model.add_view("symbol", "Deep dive") == "Deep dive"
    assert model.active_view("symbol") == "Deep dive"
    model.save([("sym_chart", 12)], "symbol")
    model.switch_view("symbol", "Main")
    assert model.load("symbol") == model.reset("symbol")  # Main of the symbol pages untouched
    assert model.active_view("overview") == "Deep dive"  # each page remembers its own
    for n in range(2, model.MAX_VIEWS):
        assert model.add_view("overview", f"V{n}") == f"V{n}"
    assert len(model.view_names()) == model.MAX_VIEWS
    assert model.add_view("overview", "One too many") is None


def test_an_older_file_without_views_reads_as_before(tmp_path):
    (tmp_path / "desk.json").write_text(
        '{"version": 3, "widgets": [{"id": "glance"}], "views": "junk", "active": 5}'
    )
    assert model.load() == [("glance", 12)] and model.view_names() == ["Main"]
    model.save([("changes", 6)])
    assert model.load() == [("changes", 6)] and model.active_view() == "Main"


def test_the_page_shows_views_only_when_there_are_some_and_the_editor_always(client):
    page = client.get("/").text
    assert 'class="views"' not in page
    editor = client.get("/?edit=1").text
    assert 'aria-label="Views"' in editor and 'action="/desk/view/new"' in editor
    assert "Delete this view" not in editor  # Main cannot be deleted
    model.add_view("overview", "Morning")
    page = client.get("/").text
    assert 'class="views"' in page and 'class="vchip on" aria-current=true>Morning<' in page
    assert ">Main</button>" in page and 'action="/desk/view"' in page
    assert "Delete this view" in client.get("/?edit=1").text
    sym = client.get("/s/ACMEX?edit=1").text
    assert 'name="page" value="symbol"' in sym and 'action="/desk/view/new"' in sym
    assert "Morning" not in sym  # views belong to a page


def test_the_view_buttons_switch_make_and_delete_and_come_back_to_where_they_were(client):
    token = csrf_of(client)
    post = lambda path, **data: client.post(path, data={"csrf": token, **data}, headers=ORIGIN)  # noqa: E731
    r = post("/desk/view/new", name="Morning", edit="1")
    assert r.status_code == 303 and r.headers["location"] == "/?edit=1"
    assert model.active_view() == "Morning"
    assert post("/desk/view", name="Main").headers["location"] == "/"
    assert model.active_view() == "Main"
    bad = post("/desk/view/new", name="Main", edit="1")
    assert bad.headers["location"] == "/?edit=1&msg=view-bad"
    assert "cannot be used" in client.get("/?edit=1&msg=view-bad").text
    assert 'class="note err"' in client.get("/?msg=view-bad").text
    sym = post("/desk/view/new", name="Deep", page="symbol", symbol="ACMEX")
    assert sym.headers["location"] == "/s/ACMEX" and model.active_view("symbol") == "Deep"
    assert (
        post("/desk/save", layout="sym_chart:12", page="symbol", symbol="ACMEX").text
        == "sym_chart:12"
    )
    assert model.load("symbol") == [("sym_chart", 12)] and model.active_view() == "Main"
    gone = post("/desk/view/delete", name="Deep", page="symbol", symbol="ACMEX", edit="1")
    assert gone.headers["location"] == "/s/ACMEX?edit=1" and model.view_names("symbol") == ["Main"]
    assert (
        client.post("/desk/view", data={"name": "Main", "csrf": "bad"}, headers=ORIGIN).status_code
        == 403
    )


def test_a_layout_is_saved_into_the_view_it_was_drawn_on_even_if_another_is_in_use_by_then(client):
    token = csrf_of(client)
    post = lambda **data: client.post(  # noqa: E731
        "/desk/save", data={"csrf": token, **data}, headers=ORIGIN
    )
    model.save([("glance", 12)])
    model.add_view("overview", "Morning")  # in use now
    model.save([("changes", 12)])
    model.switch_view("overview", "Main")
    # a save that was sent from the Morning page just before the visitor pressed Main
    assert post(layout="watchlist:8", view="Morning").text == "watchlist:8"
    assert model.active_view() == "Main" and model.load() == [("glance", 12)]
    model.switch_view("overview", "Morning")
    assert model.load() == [("watchlist", 8)]
    post(layout="coming_up:6", view="No such view")  # an unknown view: the one in use
    assert model.load() == [("coming_up", 6)]
    assert 'data-view="Morning"' in client.get("/?edit=1").text


def test_the_script_sends_the_view_and_sends_a_pending_save_when_you_leave():
    from importlib import resources

    js = resources.files("soberbull.dashboard").joinpath("static/desk.js").read_text("utf-8")
    for needle in ('body.set("view", viewName)', "keepalive", "pagehide", '"submit", flush'):
        assert needle in js, needle


# ── the X feed, the trending lists and the posts about one symbol ──────────────────────────


def test_the_demo_shows_the_x_feed_and_the_trending_coins_each_in_its_own_colour(client):
    model.save([("x_feed", 6), ("trending", 6)])
    page = client.get("/").text
    assert 'data-brand="x" style="--span:6;--b:#0f1419"' in page
    assert "<span>Traders you follow on X</span></h2>" in page
    assert "@marketmaven" in page and "@chartchad" in page and "@quietquant" in page
    assert 'class="chip tick" href="/s/ACMEX">$ACMEX</a>' in page  # watched: linked
    assert '<span class="chip">$MOONX</span>' in page  # not watched: a plain label
    assert "other people's words" in page and "not a signal" in page.lower()
    assert 'data-brand="coingecko" style="--span:6;--b:#6fb23a"' in page
    assert "MoonCoin" in page and "Trending coins" in page and "StockTwits" not in page
    assert 'action="/desk/fetch-x"' not in page  # no token here, so nothing to spend


def test_the_x_feed_escapes_what_strangers_wrote(tmp_path, monkeypatch):
    from soberbull.connectors.social import Post
    from soberbull.store import Store

    monkeypatch.setenv("X_BEARER_TOKEN", "k")
    c, _ = build_client(tmp_path, monkeypatch)
    st = Store(tmp_path / "demo" / "store.sqlite")
    now = datetime.now(UTC)
    st.save_posts(
        [Post("x", "1", "evil_acct", '<script>alert(1)</script> $ACMEX "x"', now,
              "https://x.test/a/1", ("ACMEX",))]
    )  # fmt: skip
    st.close()
    model.save([("x_feed", 12)])
    page = c.get("/").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)" in page
    assert "0 of 200 requests used this month" in page and 'action="/desk/fetch-x"' in page


def test_the_x_feed_says_what_is_missing_first_the_token_then_the_accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "soberbull.envvars.lookup",
        lambda name: (os.environ[name], "environment") if name in os.environ else (None, None),
    )
    monkeypatch.delenv("X_BEARER_TOKEN", raising=False)
    strip = lambda text: text.replace('x = ["marketmaven", "chartchad", "quietquant"]', "")  # noqa: E731
    model.save([("x_feed", 12)])
    c, _ = build_client(tmp_path, monkeypatch, strip)
    from soberbull.store import Store

    st = Store(tmp_path / "demo" / "store.sqlite")
    st.db.execute("DELETE FROM posts")
    st.db.commit()
    st.close()
    assert "needs your own X bearer token" in c.get("/").text
    monkeypatch.setenv("X_BEARER_TOKEN", "k")
    page = c.get("/").text
    assert "Add the accounts to follow" in page and 'x = ["naval"' in page
    c2, _ = build_client(
        tmp_path,
        monkeypatch,
        lambda text: strip(text).replace("]\nattention", ']\nx = ["a1", "b2"]\nattention'),
    )
    st = Store(tmp_path / "demo" / "store.sqlite")
    st.db.execute("DELETE FROM posts")
    st.db.commit()
    st.close()
    page = c2.get("/").text
    assert "2 accounts followed, nothing fetched yet" in page and "up to 4 times" in page
    assert 'action="/desk/fetch-x"' in page


def test_the_symbol_page_shows_what_followed_accounts_wrote_about_it(client):
    page = client.get("/s/ACMEX").text
    assert "<span>What your accounts say about ACMEX</span></h2>" in page
    assert "@marketmaven" in page and "@quietquant" in page and "HOOLI" in page
    assert "@chartchad" not in page  # that account never named ACMEX
    assert 'data-brand="x"' in page and '<a href="#w-sym_posts">On X</a>' in page
    assert "What your accounts say about PIEDP" not in client.get("/s/PIEDP").text  # no post


def test_fetching_x_runs_the_collector_for_the_followed_accounts(tmp_path, monkeypatch):
    import pandas  # noqa: F401  (the app needs it anyway)

    from soberbull.connectors.social import Post

    monkeypatch.setenv("X_BEARER_TOKEN", "k")
    c, prov = build_client(tmp_path, monkeypatch)
    asked = []

    class Source:
        def posts(self, accounts, since=None, per_account=10):
            asked.append(accounts[0])
            if accounts[0] == "chartchad":
                raise ConnectorError("x: X says the account has no credits left")
            now = datetime.now(UTC)
            return [
                Post(
                    "x",
                    f"9{len(asked)}",
                    accounts[0],
                    "hello $HOOLI",
                    now,
                    "https://x.test/1",
                    ("HOOLI",),
                )
            ]

    prov.social = lambda name: Source()  # type: ignore[method-assign]
    token = csrf_of(c)
    r = c.post("/desk/fetch-x", data={"csrf": token}, headers=ORIGIN)
    assert r.status_code == 303 and r.headers["location"] == "/?msg=x-failed"
    assert asked == ["marketmaven", "chartchad", "quietquant"]
    model.save([("x_feed", 12)])
    page = c.get("/").text
    assert "@chartchad:" in page and "no credits" in page and 'class="note err"' in page
    assert c.post("/desk/fetch-x", data={"csrf": "bad"}, headers=ORIGIN).status_code == 403


def test_the_trending_button_asks_only_for_the_trending_sources(tmp_path, monkeypatch):
    from soberbull.connectors.attention import AttentionRow, Snapshot

    c, prov = build_client(tmp_path, monkeypatch)
    asked = []

    class Board:
        def __init__(self, name):
            self.name = name

        def snapshots(self):
            asked.append(self.name)
            if self.name == "coingecko":
                raise ConnectorError("coingecko: HTTP 429")
            return [Snapshot(self.name, "2026-11-24", [AttentionRow("NEWX", 1, None)])]

    prov.attention = lambda name, arg="": Board(name)  # type: ignore[method-assign]
    token = csrf_of(c)
    post = lambda **d: c.post("/desk/fetch-attention", data={"csrf": token, **d}, headers=ORIGIN)  # noqa: E731
    r = post(sources="stocktwits,coingecko,evil")  # StockTwits is gone: it is not asked
    assert r.headers["location"] == "/?msg=attention-failed" and asked == ["coingecko"]
    model.save([("trending", 12), ("reddit_board", 12)])
    page = c.get("/").text
    assert page.count('class="note err"') == 1  # the failure shows where it belongs
    assert page.index("Trending coins") < page.index('class="note err"') < page.index("Reddit")
    asked.clear()
    post()  # no sources named: the Reddit ones, as before
    assert asked == ["reddit-board", "apewisdom"]
