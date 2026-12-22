"""The glossary defines each unavoidable term once, and the pages point into it."""

from __future__ import annotations

import re

from starlette.testclient import TestClient

from soberbull import glossary

from .test_dashboard import BASE, TOKEN, OfflineProviders


def test_every_term_has_a_short_definition_and_a_working_pattern():
    ids = [t.id for t in glossary.TERMS]
    assert len(ids) == len(set(ids))
    for t in glossary.TERMS:
        assert 20 <= len(t.meaning) <= 330, t.id
        assert re.compile(t.pattern, re.IGNORECASE)
        assert t.name and t.meaning.endswith((".", "”", ")", "?")), t.id


def test_the_first_mention_gets_a_tooltip_and_later_ones_do_not():
    html = "<p>Its beta is 1.3. A beta above 1 amplifies the benchmark.</p>"
    out = glossary.decorate(html)
    assert out.count('class="term"') == 2  # beta once, benchmark once
    assert out.index("beta</span>") < out.index("benchmark</span>")
    assert 'data-tip="How strongly a stock normally follows its benchmark' in out
    assert "A beta above 1" in out  # the later mention stays plain


def test_longer_terms_win_and_acronyms_need_whole_words():
    out = glossary.decorate("<p>A volatility regime shift. Plain volatility later.</p>")
    assert ">volatility regime</span>" in out and ">volatility</span>" in out
    assert "betamax" not in glossary.decorate("<p>betamax and alphabeta</p>").replace("betamax", "")
    assert 'class="term"' not in glossary.decorate("<p>betamax, alphabeta, 10-Kingdom</p>")


def test_links_headings_code_forms_and_markup_are_left_alone():
    html = (
        '<h2>Beta</h2><a href="/x">benchmark</a><code>p-value</code><pre>Form 4</pre>'
        "<label>Compare with a benchmark</label><button>drawdown</button>"
        '<div title="beta benchmark" data-x="Form 4">plain</div>'
        "<blockquote>my thesis on volatility</blockquote>"
    )
    out = glossary.decorate(html)
    assert out.replace('<div title="beta benchmark" data-x="Form 4">plain</div>', "") == (
        html.replace('<div title="beta benchmark" data-x="Form 4">plain</div>', "")
    )
    assert 'title="beta benchmark" data-x="Form 4"' in out


def test_a_definition_cannot_break_out_of_its_attribute():
    t = glossary.Term("x", "X", "xx", 'say "hi" <b>& more.')
    out = glossary.tip(t, "xx")
    assert '"hi"' not in out.replace("&quot;hi&quot;", "") and "<b>" not in out


def test_pages_carry_tooltips_and_the_glossary_page_lists_every_term(tmp_path, monkeypatch):
    from soberbull.dashboard import create_app

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(tmp_path)), base_url=BASE)
    assert c.get(f"/?token={TOKEN}").status_code == 200
    page = c.get("/glossary").text
    assert page.count('class="src"') == len(glossary.TERMS)
    assert 'class="term"' not in page  # the glossary itself is not decorated
    for t in glossary.TERMS:
        assert f'id="{t.id}"' in page
    assert 'href="/glossary">Glossary</a>' in c.get("/setup").text
    journal = c.get("/journal").text
    assert 'class="term"' in journal and "Nothing you wrote" in journal
