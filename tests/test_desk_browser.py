"""The desk's direct manipulation, driven in a real browser: the pointer, the keyboard, Undo.

These run only where Playwright and a Chromium are present (not in CI); they are the check that
the script does what the page promises: drag to move with a preview and a placeholder, drop from
the toolbox, resize on the 12 columns, remove with Undo, arrows on the keyboard, Escape.
"""

from __future__ import annotations

import pytest

from soberbull import demo
from soberbull.dashboard.desk import model

from .test_screenshots import DEMO_ENV, shots


def have_browser() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return shots.find_chromium(None) is not None


pytestmark = pytest.mark.skipif(not have_browser(), reason="needs Playwright and a Chromium")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    from playwright.sync_api import sync_playwright

    mp = pytest.MonkeyPatch()
    for name in (*DEMO_ENV, "SOBERBULL_DESK"):  # the demo points this process at its folder
        mp.setenv(name, "x")
    folder = tmp_path_factory.mktemp("desk") / "demo"
    server = shots.DemoServer(folder)
    server.__enter__()
    server.folder = folder
    pw = sync_playwright().start()
    browser = pw.chromium.launch(executable_path=shots.find_chromium(None), args=["--no-sandbox"])
    page = browser.new_context(viewport={"width": 1500, "height": 3400}).new_page()
    page.goto(f"{server.url}/?token={server.token}")
    yield page, server
    browser.close()
    pw.stop()
    server.__exit__(None, None, None)
    mp.undo()


@pytest.fixture
def desk(site):
    page, server = site
    demo.use(server.folder)  # the suite's own fixture points the process elsewhere for each test
    model.save(model.reset())
    page.goto(f"{server.url}/?edit=1")
    page.wait_for_selector("#desk.dnd")
    page.evaluate("window.__same_page = true")
    return page


def ids() -> list[str]:
    return [i for i, _ in model.load()]


def spans() -> dict[str, int]:
    return dict(model.load())


def dom_order(page) -> list[str]:
    return page.evaluate(
        "Array.from(document.getElementById('desk').children).map(n => n.dataset.widget)"
    )


def centre(page, selector):
    box = page.locator(selector).first.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, box


def pointer_drag(page, start, end, hold=None, steps=14):
    """Press at `start`, move to `end` in steps, optionally call `hold()` there, release."""
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(start[0] + 12, start[1] + 12, steps=3)
    page.mouse.move(*end, steps=steps)
    page.wait_for_timeout(260)
    page.mouse.move(end[0] + 1, end[1] + 1, steps=2)
    page.wait_for_timeout(120)
    if hold:
        hold()
    page.mouse.up()
    page.wait_for_timeout(500)


def wait_js(page, expression: str, timeout_ms: int = 6000) -> None:
    """Wait until a JavaScript expression is true. Playwright's own wait_for_function evaluates
    its text, which the page's policy (no eval) rightly refuses; evaluate() is allowed."""
    for _ in range(timeout_ms // 50):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"still false after {timeout_ms} ms: {expression}")


def saved(page) -> str:
    wait_js(page, "document.getElementById('savestate').textContent === 'Saved'")
    return page.evaluate("document.getElementById('savestate').textContent")


def test_the_edit_page_comes_alive_and_widgets_get_a_handle(desk):
    assert desk.locator(".editbtns").first.is_visible() and desk.locator("#toolsearch").is_visible()
    assert desk.locator(".wres").count() == len(ids())
    assert desk.locator(".nojs").first.is_hidden()  # the arrow forms are for scripts-off only
    assert desk.evaluate("document.getElementById('desk').classList.contains('compact')")


def test_dragging_a_widget_shows_a_preview_and_a_placeholder_then_moves_it(desk):
    grip = centre(desk, '[data-widget="changes"] .wgrip')
    target = centre(desk, '[data-widget="glance"]')[2]
    seen = {}

    def during():
        seen["clone"] = desk.locator(".w-clone").count()
        seen["ph"] = desk.locator('[data-widget="changes"].ph').count()
        seen["guides"] = desk.evaluate(
            "document.getElementById('desk').classList.contains('guides')"
        )

    pointer_drag(desk, grip[:2], (target["x"] + 60, target["y"] + 12), hold=during)
    assert seen == {"clone": 1, "ph": 1, "guides": True}
    assert desk.locator(".w-clone").count() == 0 and desk.locator(".ph").count() == 0
    assert ids().index("changes") < ids().index("glance") and saved(desk) == "Saved"
    assert dom_order(desk) == ids()
    assert desk.evaluate("window.__same_page") is True  # no reload happened


def test_a_click_on_a_widget_does_not_start_a_drag(desk):
    x, y, _ = centre(desk, '[data-widget="glance"] .wtitle')
    before = ids()
    desk.mouse.click(x, y)
    desk.wait_for_timeout(200)
    assert ids() == before and desk.locator(".w-clone").count() == 0


def test_escape_puts_the_widget_back_where_it_was(desk):
    before = dom_order(desk)
    grip = centre(desk, '[data-widget="changes"] .wgrip')
    target = centre(desk, '[data-widget="glance"]')[2]
    desk.mouse.move(*grip[:2])
    desk.mouse.down()
    desk.mouse.move(target["x"] + 60, target["y"] + 12, steps=14)
    desk.wait_for_timeout(300)
    assert dom_order(desk) != before
    desk.keyboard.press("Escape")
    desk.mouse.up()
    desk.wait_for_timeout(400)
    assert dom_order(desk) == before and ids() == [i for i, _ in model.reset()]
    assert desk.locator(".w-clone").count() == 0 and desk.locator(".ph").count() == 0


def test_the_resize_handle_snaps_to_the_columns_and_shows_the_width(desk):
    handle = centre(desk, '[data-widget="glance"] .wres')
    frame = centre(desk, '[data-widget="glance"]')[2]
    col = frame["width"] / 12
    seen = {}

    def during():
        seen["badge"] = desk.locator('[data-widget="glance"]').get_attribute("data-span")
        seen["resizing"] = desk.locator('[data-widget="glance"].resizing').count()

    pointer_drag(desk, handle[:2], (frame["x"] + col * 6.0, handle[1]), hold=during)
    assert seen["resizing"] == 1 and int(seen["badge"]) in (5, 6, 7)
    assert 5 <= spans()["glance"] <= 7 and saved(desk) == "Saved"
    desk.focus('[data-widget="glance"] .wres')
    desk.keyboard.press("Home")
    desk.wait_for_timeout(300)
    assert spans()["glance"] == 3
    desk.keyboard.press("End")
    desk.wait_for_timeout(300)
    assert spans()["glance"] == 12


def test_the_width_buttons_set_the_width_without_reloading(desk):
    desk.click('[data-widget="watchlist"] form[action="/desk/size"]:has(input[value="6"]) button')
    desk.wait_for_timeout(300)
    assert spans()["watchlist"] == 6
    assert desk.locator('[data-widget="watchlist"] .wctl.on input[value="6"]').count() == 1
    assert desk.evaluate("window.__same_page") is True


def test_a_widget_dragged_from_the_toolbox_lands_where_it_is_dropped_without_a_reload(desk):
    tool = centre(desk, '[data-tool="reddit_board"]')
    target = centre(desk, '[data-widget="glance"]')[2]
    seen = {}

    def during():
        seen["placeholder"] = desk.locator(".w.ph.new").count()

    pointer_drag(desk, tool[:2], (target["x"] + 80, target["y"] + 12), hold=during)
    desk.wait_for_selector('[data-widget="reddit_board"]')
    assert seen["placeholder"] == 1
    assert "reddit_board" in ids() and ids().index("reddit_board") <= ids().index("glance") + 1
    assert desk.locator('[data-tool="reddit_board"].on').count() == 1
    assert desk.locator('[data-widget="reddit_board"] .wres').count() == 1  # a full citizen at once
    assert desk.evaluate("window.__same_page") is True


def test_dropping_a_toolbox_card_outside_the_desk_adds_nothing(desk):
    tool = centre(desk, '[data-tool="reddit_board"]')
    box = centre(desk, "#toolbox")[2]
    pointer_drag(desk, tool[:2], (box["x"] + 100, box["y"] + 40))
    assert "reddit_board" not in ids() and desk.locator(".w.ph").count() == 0


def test_the_add_button_adds_at_the_end_without_a_reload(desk):
    desk.click('[data-tool="reddit_board"] form[action="/desk/add"] button')
    desk.wait_for_selector('[data-widget="reddit_board"]')
    saved(desk)
    assert ids()[-1] == "reddit_board" and desk.evaluate("window.__same_page") is True
    assert desk.locator('[data-tool="reddit_board"] form').count() == 0  # now "on your desk"


def test_remove_has_undo_and_redo_in_the_buttons_and_on_the_keyboard(desk):
    desk.click('[data-widget="context"] form[action="/desk/remove"] button')
    desk.wait_for_selector("#desk-toast:not([hidden])")
    wait_js(desk, "!document.querySelector('[data-widget=\"context\"]')")
    saved(desk)
    assert "context" not in ids() and desk.locator('[data-tool="context"].on').count() == 0
    desk.click("#desk-toast button")  # the Undo in the toast
    desk.wait_for_selector('[data-widget="context"]')
    saved(desk)
    assert ids() == [i for i, _ in model.reset()] and spans()["context"] == 5
    desk.keyboard.press("Control+Shift+z")  # redo: it goes again
    wait_js(desk, "!document.querySelector('[data-widget=\"context\"]')")
    desk.keyboard.press("Control+z")  # and undo brings it back, as the same frame
    desk.wait_for_selector('[data-widget="context"]')
    saved(desk)
    assert dom_order(desk) == ids() == [i for i, _ in model.reset()]


def test_undo_and_redo_walk_through_several_changes(desk):
    desk.click('[data-widget="setup_hint"] form[action="/desk/remove"] button')
    wait_js(desk, "!document.querySelector('[data-widget=\"setup_hint\"]')")
    desk.click('[data-widget="watchlist"] form[action="/desk/size"]:has(input[value="8"]) button')
    desk.wait_for_timeout(300)
    assert spans()["watchlist"] == 8 and "setup_hint" not in ids()
    desk.click("#undo")
    desk.wait_for_timeout(300)
    assert spans()["watchlist"] == 12 and "setup_hint" not in ids()
    desk.click("#undo")
    desk.wait_for_timeout(300)
    assert "setup_hint" in ids() and dom_order(desk) == ids()
    assert desk.locator("#undo[disabled]").count() == 1
    desk.keyboard.press("Control+Shift+z")
    desk.wait_for_timeout(300)
    assert "setup_hint" not in ids() and dom_order(desk) == ids()
    desk.click("#redo")
    desk.wait_for_timeout(300)
    assert spans()["watchlist"] == 8


def test_dropping_a_widget_on_the_toolbox_takes_it_off_and_offers_undo(desk):
    grip = centre(desk, '[data-widget="setup_hint"] .wgrip')
    box = centre(desk, "#toolbox")[2]
    seen = {}

    def during():
        seen["hot"] = desk.evaluate(
            "document.getElementById('toolbox').classList.contains('drop-remove')"
        )

    pointer_drag(desk, grip[:2], (box["x"] + 120, box["y"] + 80), hold=during)
    wait_js(desk, "!document.querySelector('[data-widget=\"setup_hint\"]')")
    saved(desk)
    assert seen["hot"] is True and "setup_hint" not in ids()
    desk.click("#desk-toast button")
    desk.wait_for_selector('[data-widget="setup_hint"]')
    saved(desk)
    assert "setup_hint" in ids()


def test_the_grip_moves_with_the_arrow_keys_and_delete_removes(desk):
    first = ids()[1]
    desk.focus(f'[data-widget="{first}"] .wgrip')
    desk.keyboard.press("ArrowDown")
    desk.wait_for_timeout(300)
    assert ids()[2] == first and dom_order(desk) == ids()
    assert desk.evaluate("document.activeElement.className").startswith("wgrip")  # focus stays
    desk.keyboard.press("Home")
    desk.wait_for_timeout(300)
    assert ids()[0] == first
    desk.keyboard.press("Delete")
    wait_js(desk, f"!document.querySelector('[data-widget=\"{first}\"]')")
    saved(desk)
    assert first not in ids()
    assert "Removed" in desk.inner_text("#desk-toast")


def test_the_page_scrolls_by_itself_while_dragging_near_the_edge(site):
    page, server = site
    demo.use(server.folder)
    small = page.context.browser.new_context(viewport={"width": 1400, "height": 700}).new_page()
    try:
        small.goto(f"{server.url}/?token={server.token}")
        model.save(model.reset())
        small.goto(f"{server.url}/?edit=1")
        small.wait_for_selector("#desk.dnd")
        grip = small.locator('[data-widget="portfolio_chart"] .wgrip').bounding_box()
        small.mouse.move(grip["x"] + 6, grip["y"] + 8)
        small.mouse.down()
        small.mouse.move(grip["x"] + 60, 640, steps=10)
        wait_js(small, "window.scrollY > 100", 5000)  # a loaded machine scrolls later, not never
        small.keyboard.press("Escape")
        small.mouse.up()
    finally:
        small.close()


def test_the_toolbox_search_filters_by_title_and_blurb_and_hides_empty_categories(desk):
    desk.fill("#toolsearch", "reddit")
    desk.wait_for_timeout(200)
    assert desk.locator(".tool:visible").count() == 1
    assert desk.locator(".toolcat:visible").count() == 1
    desk.fill("#toolsearch", "zzzz")
    desk.wait_for_timeout(200)
    assert desk.locator(".tool:visible").count() == 0 and desk.locator("#toolnone").is_visible()
    desk.fill("#toolsearch", "")
    desk.wait_for_timeout(200)
    assert desk.locator(".tool:visible").count() == desk.locator(".tool").count()


def test_compact_previews_can_be_switched_off(desk):
    desk.uncheck("#compact")
    assert not desk.evaluate("document.getElementById('desk').classList.contains('compact')")
    desk.check("#compact")
    assert desk.evaluate("document.getElementById('desk').classList.contains('compact')")


def test_a_failed_save_is_shown_and_retried_by_a_click(desk):
    desk.route("**/desk/save", lambda route: route.abort())
    desk.click('[data-widget="setup_hint"] form[action="/desk/remove"] button')
    wait_js(desk, "document.getElementById('savestate').classList.contains('error')")
    assert "Not saved" in desk.inner_text("#savestate")
    desk.unroute("**/desk/save")
    desk.click("#savestate")
    wait_js(desk, "document.getElementById('savestate').textContent === 'Saved'")
    assert "setup_hint" not in ids()


def test_the_normal_page_stays_free_of_scripts_even_after_editing(desk):
    desk.click("a.button:has-text('Done editing')")
    desk.wait_for_selector("#desk")
    assert desk.locator("script").count() == 0
    assert desk.locator(".wbar").count() == 0 and desk.locator(".w").count() >= 5


def touch_drag(page, cdp, start, end, hold_ms=0, steps=14):
    """A finger: press at `start`, optionally wait, slide to `end`, lift."""
    cdp.send(
        "Input.dispatchTouchEvent",
        {"type": "touchStart", "touchPoints": [{"x": start[0], "y": start[1]}]},
    )
    page.wait_for_timeout(hold_ms)
    for i in range(1, steps + 1):
        x = start[0] + (end[0] - start[0]) * i / steps
        y = start[1] + (end[1] - start[1]) * i / steps
        cdp.send(
            "Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y}]}
        )
        page.wait_for_timeout(30)
    page.wait_for_timeout(300)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    page.wait_for_timeout(600)


def test_a_finger_moves_a_widget_by_its_grip_and_adds_one_with_a_long_press(site):
    page, server = site
    demo.use(server.folder)
    model.save(model.reset())
    context = page.context.browser.new_context(
        viewport={"width": 1100, "height": 3400}, has_touch=True
    )
    touch = context.new_page()
    try:
        touch.goto(f"{server.url}/?token={server.token}")
        touch.goto(f"{server.url}/?edit=1")
        touch.wait_for_selector("#desk.dnd")
        cdp = context.new_cdp_session(touch)
        grip = touch.locator('[data-widget="changes"] .wgrip').first.bounding_box()
        glance = touch.locator('[data-widget="glance"]').first.bounding_box()
        touch_drag(touch, cdp, (grip["x"] + 8, grip["y"] + 8), (glance["x"] + 80, glance["y"] + 10))
        saved(touch)
        assert ids().index("changes") < ids().index("glance")
        # a toolbox card needs a long press first, so that a swipe still scrolls the toolbox
        card = touch.locator('[data-tool="reddit_board"]').first.bounding_box()
        glance = touch.locator('[data-widget="glance"]').first.bounding_box()
        touch_drag(
            touch,
            cdp,
            (card["x"] + 40, card["y"] + 20),
            (glance["x"] + 80, glance["y"] + 10),
            hold_ms=400,
        )
        touch.wait_for_selector('[data-widget="reddit_board"]')
        saved(touch)
        assert "reddit_board" in ids()
        quick = touch.locator('[data-tool="setup_hint"]').first.bounding_box()
        touch_drag(
            touch,
            cdp,
            (quick["x"] + 40, quick["y"] + 20),
            (glance["x"] + 80, glance["y"] + 10),
            hold_ms=0,
        )
        assert touch.locator(".w.ph.new").count() == 0  # no long press: nothing was dragged
    finally:
        context.close()


def test_the_symbol_page_is_edited_the_same_way_and_saves_its_own_layout(site):
    page, server = site
    demo.use(server.folder)
    model.save(model.reset())
    model.save(model.reset("symbol"), "symbol")
    overview = model.load()
    page.goto(f"{server.url}/s/ACMEX?edit=1")
    page.wait_for_selector("#desk.dnd")
    assert page.evaluate("document.getElementById('desk').dataset.page") == "symbol"
    before = [i for i, _ in model.load("symbol")]
    grip = centre(page, '[data-widget="sym_news"] .wgrip')
    target = centre(page, '[data-widget="sym_status"]')[2]
    pointer_drag(
        page, grip[:2], (target["x"] + target["width"] / 2, target["y"] + target["height"] * 0.2)
    )
    assert saved(page) == "Saved"
    after = [i for i, _ in model.load("symbol")]
    assert after != before and after.index("sym_news") < before.index("sym_news")
    page.click('[data-widget="sym_after"] .wdel button')  # remove without a reload
    page.wait_for_timeout(300)
    assert saved(page) == "Saved" and "sym_after" not in [i for i, _ in model.load("symbol")]
    page.click('.tool[data-tool="sym_after"] button')  # and add it back, fetched for this symbol
    page.wait_for_selector('[data-widget="sym_after"]')
    assert saved(page) == "Saved" and "sym_after" in [i for i, _ in model.load("symbol")]
    assert model.load() == overview  # the Overview layout was not touched
    page.goto(f"{server.url}/s/ACMEX")
    assert page.locator("section.w .wbar").count() == 0


def test_on_a_phone_the_nav_is_one_row_and_the_bars_stay_in_reach(site):
    page, server = site
    demo.use(server.folder)
    model.save(model.reset())
    phone = page.context.browser.new_context(
        viewport={"width": 390, "height": 800}, has_touch=True
    ).new_page()
    try:
        phone.goto(f"{server.url}/?token={server.token}")
        phone.goto(f"{server.url}/")
        assert phone.evaluate("document.querySelector('nav').getBoundingClientRect().height") < 70
        assert phone.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        phone.click('nav.jump a[href="#w-watchlist"]')
        # the jump scrolls smoothly, which takes a while on a long page: wait for it to arrive
        wait_js(
            phone,
            "(() => { const t = document.getElementById('w-watchlist').getBoundingClientRect().top;"
            " return t > 40 && t < 200; })()",
            8000,
        )  # the widget lands below the bar, not under it
        assert phone.evaluate("document.querySelector('nav.jump').getBoundingClientRect().top") < 2
        phone.goto(f"{server.url}/?edit=1")
        phone.wait_for_selector("#desk.dnd")
        phone.evaluate("window.scrollTo(0, 1600)")
        phone.wait_for_timeout(300)
        bar = phone.evaluate("document.getElementById('editbar').getBoundingClientRect().top")
        assert bar < 2 and phone.locator("#editbar .button").is_visible()  # Done is always there
    finally:
        phone.close()


def test_on_a_desktop_the_edit_bar_and_the_jump_bar_clear_the_sticky_header(site):
    page, server = site
    demo.use(server.folder)
    model.save(model.reset())
    page.goto(f"{server.url}/")
    page.evaluate("window.scrollTo(0, 1500)")
    page.wait_for_timeout(300)
    header = page.evaluate("document.querySelector('header').getBoundingClientRect().bottom")
    jump = page.evaluate("document.querySelector('nav.jump').getBoundingClientRect().top")
    assert jump >= header - 1  # not hidden behind the header
    page.goto(f"{server.url}/?edit=1")
    page.wait_for_selector("#desk.dnd")
    page.evaluate("window.scrollTo(0, 1500)")
    page.wait_for_timeout(300)
    bar = page.evaluate("document.getElementById('editbar').getBoundingClientRect().top")
    tool = page.evaluate("document.getElementById('toolbox').getBoundingClientRect().top")
    header = page.evaluate("document.querySelector('header').getBoundingClientRect().bottom")
    assert bar >= header - 1 and tool > bar  # nothing slides under the header
    box = page.locator(".tickbox").bounding_box()
    check = page.locator(".tickbox input").bounding_box()
    assert abs((box["y"] + box["height"] / 2) - (check["y"] + check["height"] / 2)) < 6


def test_a_view_is_made_edited_and_left_without_losing_the_last_change(site):
    page, server = site
    demo.use(server.folder)
    model.save(model.reset())
    main_before = model.load()
    names_before = model.view_names()  # the demo already has a Morning view
    page.goto(f"{server.url}/?edit=1")
    page.wait_for_selector("#desk.dnd")
    page.fill('.vnew input[name="name"]', "Evening")
    page.click(".vnew button")
    page.wait_for_selector("#desk.dnd")
    assert model.active_view() == "Evening"
    assert page.evaluate("document.getElementById('desk').dataset.view") == "Evening"
    assert page.locator(".vchip.on").inner_text() == "Evening"
    page.click('[data-widget="setup_hint"] .wdel button')  # a change ...
    page.click("#editbar a.button")  # ... and leaving at once: the pending save is flushed
    page.wait_for_url(f"{server.url}/")
    page.wait_for_timeout(400)
    assert "setup_hint" not in [i for i, _ in model.load()]  # saved into Evening
    assert page.locator("nav.jump, .views .vchip.on").first.is_visible()
    page.click('.vchip:has-text("Main")')
    page.wait_for_load_state()
    assert model.active_view() == "Main" and model.load() == main_before  # Main untouched
    page.goto(f"{server.url}/?edit=1")
    page.wait_for_selector("#desk.dnd")
    page.click('.vchip:has-text("Evening")')
    page.wait_for_selector("#desk.dnd")
    page.click("text=Delete this view")  # and it goes again, Main in use
    page.wait_for_selector("#desk.dnd")
    assert model.view_names() == names_before and model.active_view() == "Main"
    assert model.load() == main_before


def test_a_click_on_a_day_that_stands_out_opens_the_report_of_that_day(desk):
    page = desk
    base = page.url.split("/?")[0]
    page.goto(f"{base}/s/ACMEX")
    dots = page.locator("svg.chart a.mk:has(circle.moment)")
    assert dots.count() >= 1
    label = dots.first.get_attribute("aria-label") or ""
    day = label[:10]
    dots.first.focus()  # reachable with the keyboard
    page.keyboard.press("Enter")
    page.wait_for_url(lambda url: "/explore" in url and f"date={day}" in url)
    page.wait_for_selector("#result")
    assert day in (page.locator("#result").inner_text())


def test_the_chart_lines_are_off_until_you_switch_them_on(desk):
    page = desk
    base = page.url.split("/?")[0]
    page.goto(f"{base}/s/ACMEX")

    def shown(selector: str) -> bool:
        return page.evaluate(
            "s => { const e = document.querySelector(s); "
            "return !!e && getComputedStyle(e).display !== 'none'; }",
            selector,
        )

    assert not shown("svg.chart .ind-sma50") and not shown(".rsi-strip")
    for key in ("sma50", "band", "rsi"):
        page.locator(f"label.indt:has(#ind-{key})").click()
    assert shown("svg.chart .ind-sma50") and shown("svg.chart .ind-band") and shown(".rsi-strip")
    assert not shown("svg.chart .ind-sma200")
    page.locator("label.indt:has(#ind-sma50)").click()  # and off again
    assert not shown("svg.chart .ind-sma50")
    page.focus("#ind-sma200")  # a checkbox, so the keyboard reaches it
    page.keyboard.press("Space")
    assert page.is_checked("#ind-sma200") and shown("svg.chart .ind-sma200")


def test_typing_symbols_in_the_compare_form_draws_them_and_remove_takes_one_off(desk):
    page = desk
    base = page.url.split("/?")[0]
    page.goto(f"{base}/s/ACMEX")
    page.fill("#cmp-in", "hooli piedp")
    page.keyboard.press("Enter")  # the form is plain GET: no script needed
    page.wait_for_url(lambda url: "compare=hooli+piedp" in url.lower() or "compare=hooli%20" in url)
    assert page.locator(".cmp-list li").count() == 4  # this page, two others, the benchmark
    page.locator("a.cmp-x[aria-label='Remove HOOLI from the comparison']").click()
    page.wait_for_selector(".cmp-list")
    names = page.locator(".cmp-list li b").all_inner_texts()
    assert "HOOLI" not in names and "PIEDP" in names
