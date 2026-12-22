"""Similar companies: the SEC industry list, the proposal, the profile line and the page. The
SEC answers here are hand-made in the documented shape, not recorded live."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from soberbull import cli, collector, peers, profile
from soberbull.cache import JsonCache
from soberbull.connectors import ConnectorError
from soberbull.connectors import industry as mod
from soberbull.connectors.industry import Industry, Member, SecIndustry, parse_ciks
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401

CONTACT = "Test Person test@example.com"
TICKERS = {
    str(i): {"cik_str": cik, "ticker": t, "title": name}
    for i, (cik, t, name) in enumerate([
        (10, "BIG", "BIG CHIPS INC"), (11, "ELSE", "SOMETHING ELSE CORP"),
        (12, "ACME", "ACME CHIPS INC"), (12, "ACME-P", "ACME CHIPS INC"),
        (13, "NEAR", "NEAR CHIPS INC"), (13, "NEARB", "NEAR CHIPS INC"), (14, "TINY", "TINY CO"),
    ])
}  # fmt: skip


def page(ciks) -> str:
    rows = "".join(f"<entry><company-info><cik>{c:010d}</cik></company-info></entry>" for c in ciks)
    return f'<?xml version="1.0"?><feed>{rows}</feed>'


@pytest.fixture
def sec(tmp_path, monkeypatch):
    """The connector with hand-made answers; `sec.seen` lists the requests it made."""
    seen: list[tuple[str, dict]] = []
    pages = {0: page([10, 12, 13, *range(900, 997)]), 100: page([14, 998])}

    def answer(url, params=None, *, headers=None, **kw):
        assert CONTACT in headers["User-Agent"] and "example.com" not in url + str(params)
        seen.append((url, params or {}))
        if "company_tickers" in url:
            return TICKERS
        if "submissions" in url:
            return {"cik": 12, "sic": "3674", "sicDescription": "Semiconductors"}
        return pages[params["start"]]

    monkeypatch.setattr(mod, "get_json", answer)
    monkeypatch.setattr(mod, "get_text", answer)
    monkeypatch.setattr("soberbull.connectors.sec.get_json", answer)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    source = SecIndustry(CONTACT, JsonCache(tmp_path / "cache"))
    source.seen, source.pages = seen, pages
    return source


# ── the source ────────────────────────────────────────────────────────────────────────────────


def test_the_industry_is_read_page_by_page_and_only_listed_companies_count(sec):
    found = sec.industry("acme")
    assert (found.code, found.name, found.rank, found.complete) == (
        "3674",
        "Semiconductors",
        3,
        True,
    )
    # not ACME itself, one ticker per company, nothing of another industry or without a ticker
    assert [m.symbol for m in found.members] == ["BIG", "NEAR", "TINY"]
    browse = [p for url, p in sec.seen if "browse-edgar" in url]
    assert [p["start"] for p in browse] == [0, 100] and browse[0]["SIC"] == "3674"


def test_a_stored_answer_costs_nothing(sec):
    assert not sec.known("ACME") and sec.seen == []  # looking does not ask
    sec.industry("ACME")
    before = len(sec.seen)
    assert sec.known("ACME") and sec.industry("ACME").members and len(sec.seen) == before


def test_a_huge_industry_is_cut_and_says_so(sec, monkeypatch):
    monkeypatch.setattr(mod, "MAX_PAGES", 1)
    assert sec.industry("ACME").complete is False


def test_an_unreadable_list_is_an_error_and_is_not_stored(sec):
    sec.pages[0] = "<html>something else</html>"
    with pytest.raises(ConnectorError, match="could not be read"):
        sec.industry("ACME")
    assert not sec.known("ACME")


def test_a_fund_without_an_industry_is_told_apart_from_a_failure(sec, monkeypatch):
    monkeypatch.setattr(
        mod, "get_json", lambda *a, **k: {"cik": 12, "sic": "", "sicDescription": ""}
    )
    with pytest.raises(ConnectorError, match="funds usually have none"):
        sec.industry("ACME")


def test_company_numbers_are_found_in_tags_or_else_in_links():
    assert parse_ciks("<cik>0000000012</cik><CIK>13</CIK><cik>0000000012</cik>") == [12, 13]
    assert parse_ciks('<a href="/x?action=getcompany&amp;CIK=0000723125&amp;type=">') == [723125]
    assert parse_ciks("nothing") == []


# ── the proposal ──────────────────────────────────────────────────────────────────────────────

LIST = Industry("3674", "Semiconductors", 100, [
    Member("HUGE", "HUGE INC", 1), Member("LIKE", "LIKE INC", 110),
    Member("MINE", "MINE INC", 4000), Member("NEXT", "NEXT INC", 80),
    Member("FAR", "FAR INC", 3000),
])  # fmt: skip
PROFILE = '[watchlists]\nw = ["ACME", "MINE"]\n[symbols.ACME]\nbenchmark = "SPY"\n'


def bars(steps) -> pd.DataFrame:
    days = pd.bdate_range(end="2026-12-14", periods=len(steps))
    close = pd.Series(100 * np.cumprod(1 + np.asarray(steps)), index=days)
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1.0})


def test_what_you_collect_comes_first_then_similar_size(tmp_path):
    s = peers.suggest(None, profile.parse(PROFILE), "ACME", LIST)
    assert [c.symbol for c in s.candidates] == ["MINE", "LIKE", "NEXT", "FAR", "HUGE"]
    assert [c.symbol for c in s.candidates if c.picked] == ["MINE", "LIKE", "NEXT"]
    assert s.candidates[0].collected and not s.candidates[1].collected
    assert s.planned == 3 and s.budget == 20  # ACME, MINE and SPY
    out = peers.text(s)
    assert "soberbull peers ACME --set MINE,LIKE,NEXT" in out and "Like Inc" in out
    assert "limit there is 20 requests a day" in out


def test_your_own_choice_stays_ticked_and_listed(tmp_path):
    prof = profile.parse(PROFILE + 'peers = ["OWN", "FAR"]\n')
    s = peers.suggest(None, prof, "ACME", LIST)
    assert [c.symbol for c in s.candidates if c.picked] == ["OWN", "FAR"]
    assert peers.suggest(None, prof, "ACME").candidates[1].symbol == "FAR"  # without the SEC too


def test_moving_together_is_measured_only_with_enough_days(tmp_path):
    store = Store(tmp_path / "s.sqlite")
    steps = np.random.default_rng(1).normal(0, 0.01, 200)
    store.save_bars("alphavantage", "ACME", bars(steps))
    store.save_bars("alphavantage", "MINE", bars(steps))
    store.save_bars("alphavantage", "LIKE", bars(steps[-10:]))
    by = {
        c.symbol: c for c in peers.suggest(store, profile.parse(PROFILE), "ACME", LIST).candidates
    }
    assert by["MINE"].together == pytest.approx(1.0) and by["MINE"].days == peers.WINDOW
    assert by["LIKE"].together is None and by["HUGE"].together is None
    assert "moved together 1.00 of 1 over 120 days" in peers.facts(by["MINE"])
    assert "moved together" not in peers.facts(by["LIKE"])


def test_peers_are_fetched_after_every_stock_of_your_own():
    text = '[watchlists]\nw = ["AAA", "BBB"]\n[symbols.AAA]\nbenchmark = "SPY"\n'
    text += 'peers = ["P1", "BBB"]\n'
    keys = [t.key for t in collector.plan(profile.parse(text), what=("prices",))]
    assert keys == ["AAA", "BBB", "SPY", "P1"]


# ── the line in the profile ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('[symbols.MU]\nnews = "none"\n', '[symbols.MU]\npeers = ["AMD"]\nnews = "none"\n'),
        ('[symbols.MU]\npeers = ["X"]  # mine\n', '[symbols.MU]\npeers = ["AMD"]  # mine\n'),
        ('[symbols."MU"] # memory\n', '[symbols."MU"] # memory\npeers = ["AMD"]\n'),
        ("# hello\n", '# hello\n\n[symbols.MU]\npeers = ["AMD"]\n'),
        ('[symbols.MU]\n[symbols.NVDA]\npeers = ["X"]\n',
         '[symbols.MU]\npeers = ["AMD"]\n[symbols.NVDA]\npeers = ["X"]\n'),
    ],
)  # fmt: skip
def test_only_the_peers_line_changes(tmp_path, before, after):
    p = tmp_path / "c.toml"
    p.write_text(before, encoding="utf-8")
    profile.set_peers("mu", ["amd", "MU", "AMD"], p)  # itself and repeats are dropped
    assert p.read_text(encoding="utf-8") == after


def test_a_choice_that_cannot_be_written_leaves_the_file_alone(tmp_path):
    p = tmp_path / "c.toml"
    text = '[symbols.MU]\npeers = [\n  "X",  # why\n]\n'
    p.write_text(text, encoding="utf-8")
    with pytest.raises(profile.ProfileError, match="edit its peers"):
        profile.set_peers("MU", ["AMD"], p)
    with pytest.raises(profile.ProfileError, match="at most 4"):
        profile.set_peers("MU", ["A", "B", "C", "D", "E"], p)
    with pytest.raises(profile.ProfileError):
        profile.set_peers("MU", ["not a ticker"], p)
    assert p.read_text(encoding="utf-8") == text


def test_the_command_line_proposes_and_sets(sec, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("soberbull.registry.create", lambda kind, name: sec)
    config = tmp_path / "c.toml"
    config.write_text(PROFILE, encoding="utf-8")
    base = ["--config", str(config), "peers", "acme"]
    assert cli.main([*base, "--store", str(tmp_path / "none.sqlite")]) == 0
    out = capsys.readouterr().out
    assert "Semiconductors (SIC 3674)" in out and "* NEAR" in out and "none set" in out
    assert cli.main([*base, "--set", "NEAR,BIG"]) == 0
    assert profile.load(config).symbols["ACME"].peers == ("NEAR", "BIG")


# ── the page ──────────────────────────────────────────────────────────────────────────────────


def test_the_page_proposes_on_request_and_saves_the_choice(client, demo_env):  # noqa: F811
    first = client.get("/peers?symbol=acmex").text
    assert "Find them at the SEC" in first and "ROBOX" not in first
    assert "HOOLI" in first and "checked" in first  # what the profile has now
    csrf = csrf_of(client)
    found = client.post("/peers/find", data={"csrf": csrf, "symbol": "ACMEX"}, headers=ORIGIN).text
    assert "Invented industrial machines" in found and "ROBOX" in found
    assert "prices already collected" in found and "<script" not in found
    r = client.post(
        "/peers/save",
        data={"csrf": csrf, "symbol": "ACMEX", "pick-ROBOX": "1", "other": "hooli, gearx"},
        headers=ORIGIN,
    )
    assert r.status_code == 303 and r.headers["location"] == "/peers?symbol=ACMEX&msg=peers-set"
    assert profile.load(demo_env / "config.toml").symbols["ACMEX"].peers == (
        "ROBOX", "HOOLI", "GEARX",
    )  # fmt: skip
    assert "Similar companies saved" in client.get(r.headers["location"]).text


def test_bad_choices_and_unknown_companies_are_explained(client, demo_env):  # noqa: F811
    before = (demo_env / "config.toml").read_text(encoding="utf-8")
    csrf = csrf_of(client)

    def post(path, **data):
        return client.post(path, data={"csrf": csrf, **data}, headers=ORIGIN)

    many = post("/peers/save", symbol="ACMEX", other="A,B,C,D,E")
    assert many.status_code == 400 and "at most 4 similar companies" in many.text
    evil = post("/peers/save", symbol="ACMEX", other="<script>x</script>")
    assert evil.status_code == 400 and "<script>x" not in evil.text
    none = post("/peers/find", symbol="DEMOX").text
    assert "No proposal" in none and "Find them at the SEC" in none  # it can be tried again
    assert client.get("/peers?symbol=%3Cb%3E").status_code == 400
    assert client.get("/peers").status_code == 400
    assert (demo_env / "config.toml").read_text(encoding="utf-8") == before


def test_a_coin_has_no_industry_but_can_be_compared(client):  # noqa: F811
    text = client.get("/peers?symbol=BTCUSDT").text
    assert "Coins have no SEC industry" in text and "Find them at the SEC" not in text
    assert 'name="other"' in text


def test_without_a_contact_the_page_points_to_setup(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    text = client.get("/peers?symbol=ACMEX").text
    assert 'href="/setup#key-SOBERBULL_CONTACT"' in text and "Find them at the SEC" not in text


def test_the_stock_page_and_the_profile_lead_there(client):  # noqa: F811
    for path in ("/s/ACMEX", "/profile"):
        assert 'href="/peers?symbol=ACMEX"' in client.get(path).text
