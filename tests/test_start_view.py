"""The first screen: what to do when nothing is collected yet."""

from __future__ import annotations

from soberbull.dashboard.start_view import start_html, works_now


def test_a_newcomer_gets_a_one_click_start_without_a_key_and_a_form_of_their_own():
    html = start_html('<input type="hidden" name="csrf" value="x">', [], [])
    assert "Start here" in html and "Add Bitcoin and Ether" in html
    assert 'name="symbol" value="BTCUSDT, ETHUSDT"' in html and 'name="fetch" value="1"' in html
    assert html.count('action="/portfolio/add"') == 2 and 'name="csrf"' in html
    assert "soberbull demo" in html and "What works right now" in html
    assert "Nothing is collected yet" in html


def test_tickers_without_prices_say_why_in_words_and_offer_the_next_step():
    html = start_html(
        "",
        ["BTCUSDT", "ETHUSDT"],
        ["prices for BTCUSDT from Binance: No answer: it did not answer in time."],
    )
    assert "no prices have arrived yet" in html and "BTCUSDT, ETHUSDT" in html
    assert "did not answer in time" in html and 'href="/runs"' in html
    assert "Add Bitcoin and Ether" not in html  # already set up: no second start
    quiet = start_html("", ["MU"], [])
    assert "Your tickers are set up" in quiet and "Collect now on Runs" in quiet


def test_what_works_now_is_the_setup_checklist_in_short():
    html = works_now()
    assert "Crypto prices" in html and "works now" in html and "needs a key" in html
    assert "set it up" in html and "nothing costs money" in html
