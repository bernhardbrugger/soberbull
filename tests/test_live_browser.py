"""live.js in a real browser: it swaps the marked progress without a reload and reloads once when
the work is done. The page and its answers are served by the test itself, so the script is
checked on its own; the real pages are covered by tests/test_fetching.py.

Runs only where Playwright and a Chromium are present (not in CI)."""

from __future__ import annotations

from importlib import resources

import pytest

from .test_desk_browser import have_browser, shots

pytestmark = pytest.mark.skipif(not have_browser(), reason="needs Playwright and a Chromium")

ORIGIN = "http://qd.test"


def doc(done: int, working: bool = True, stay: bool = False) -> str:
    flag = ' data-working data-live-url="/p?live=1" data-live-every="250"' if working else ""
    flag += " data-live-stay" if stay and working else ""
    return (
        f"<!doctype html><html><body{flag}><main id=main><div data-live=fresh id=fresh></div>"
        "<h1>Page</h1>"
        f'<div data-live="jobs"><progress value="{done}" max="3"></progress>'
        f"<span id=words>{done} of 3 finished</span></div>"
        '<input id=typed value=""><script src="/live.js"></script></main></body></html>'
    )


@pytest.fixture
def browser_page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shots.find_chromium(None), args=["--no-sandbox"]
        )
        yield browser.new_page()
        browser.close()


def serve(page, answers: list[str], hold_last: bool = False):
    """Answer the page's asks in turn. With `hold_last` the last answer is given only once the
    test sets `release`, so a test can look at the page before the work is 'done'."""
    js = resources.files("soberbull.dashboard").joinpath("static/live.js").read_text("utf-8")
    asked: list[str] = []
    release = {"now": not hold_last}

    def handle(route):
        url = route.request.url
        if url.endswith("/live.js"):
            route.fulfill(body=js, content_type="text/javascript")
        elif "/p?live=1" in url:
            asked.append(url)
            last = len(answers) - 1
            i = min(len(asked) - 1, last)
            if i == last and not release["now"]:
                i = last - 1
            route.fulfill(body=answers[i], content_type="text/html")
        else:
            route.fulfill(body=answers[0], content_type="text/html")

    page.route(f"{ORIGIN}/**", handle)
    return asked, release


def wait_for(page, expression: str, ms: int = 6000) -> None:
    for _ in range(ms // 50):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"still false after {ms} ms: {expression}")


def test_progress_is_swapped_in_place_and_the_page_reloads_once_when_done(browser_page):
    page = browser_page
    asked, release = serve(page, [doc(1), doc(2), doc(3, working=False)], hold_last=True)
    page.goto(f"{ORIGIN}/p")
    page.evaluate("window.__same_page = true")
    page.fill("#typed", "half a sentence")
    wait_for(page, "document.getElementById('words').textContent === '2 of 3 finished'")
    page.wait_for_timeout(600)  # several more asks, still the same answer: nothing is redone
    assert page.evaluate("document.querySelector('progress').value") == 2
    assert page.evaluate("window.__same_page") is True  # no reload while it works
    assert page.input_value("#typed") == "half a sentence"  # what you typed is untouched
    assert page.evaluate("document.body.classList.contains('live')")  # no entrance animations
    release["now"] = True  # the work is done
    # one reload shows the finished page (this wait survives the navigation; the pages here have
    # no content policy, so Playwright may evaluate its text)
    page.wait_for_function("window.__same_page !== true")
    assert len(asked) >= 3


def test_the_script_does_nothing_on_a_page_that_is_not_waiting(browser_page):
    page = browser_page
    asked, _ = serve(page, [doc(3, working=False)])
    page.goto(f"{ORIGIN}/p")
    page.wait_for_timeout(900)
    assert asked == []


def test_it_stops_and_says_so_after_five_failed_asks(browser_page):
    page = browser_page
    js = resources.files("soberbull.dashboard").joinpath("static/live.js").read_text("utf-8")
    page_answers = {"count": 0}

    def handle(route):
        url = route.request.url
        if url.endswith("/live.js"):
            route.fulfill(body=js, content_type="text/javascript")
        elif "/p?live=1" in url:
            page_answers["count"] += 1
            route.fulfill(status=500, body="no")
        else:
            route.fulfill(body=doc(1), content_type="text/html")

    page.route(f"{ORIGIN}/**", handle)
    page.goto(f"{ORIGIN}/p")
    wait_for(page, "document.body.textContent.indexOf('Live updates stopped') >= 0", 8000)
    page.wait_for_timeout(700)
    assert page_answers["count"] == 5  # it gave up instead of asking forever


def test_a_page_that_stays_offers_a_reload_instead_of_taking_the_page_away(browser_page):
    page = browser_page
    asked, release = serve(
        page, [doc(1, stay=True), doc(2, stay=True), doc(3, working=False)], hold_last=True
    )
    page.goto(f"{ORIGIN}/p")
    page.evaluate("window.__same_page = true")
    page.fill("#typed", "a question half typed")
    wait_for(page, "document.getElementById('words').textContent === '2 of 3 finished'")
    release["now"] = True  # the work is done
    wait_for(page, "document.querySelector('#fresh a') !== null")
    page.wait_for_timeout(600)
    assert page.evaluate("window.__same_page") is True  # nothing reloaded under the typing
    assert page.input_value("#typed") == "a question half typed"
    link = page.locator("#fresh a")
    assert link.inner_text() == "Reload to see the new data"
    assert page.locator("#fresh a").count() == 1  # offered once, not once per ask
    link.click()
    page.wait_for_function("window.__same_page !== true")
