"""News of whole industries: the profile section, the proposals, the counting of themes, the
collection, and what the pages show. Headlines here are invented."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from soberbull import cli, collector, industry_news, industry_setup, profile, today
from soberbull.connectors import ConnectorError
from soberbull.connectors import gdelt as gdelt_mod
from soberbull.connectors.base import NewsItem
from soberbull.store import Store

from .conftest import FIX
from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_demo import client, demo_env, folder  # noqa: F401
from .test_peers import sec  # noqa: F401

NOW = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
PROFILE = """
[watchlists]
w = ["MU", "NVDA", "BTCUSDT"]
[symbols.MU]
benchmark = "SPY"
peers = ["AMD"]
[portfolio.positions]
MU = { shares = 10 }
KO = { shares = 10 }
[industries.semiconductors]
query = "semiconductor,  chip"
symbols = ["MU", "NVDA"]
"""


def head(title, ago=0.0, who="a.test", n=0) -> NewsItem:
    when = NOW - timedelta(days=ago, hours=1)
    return NewsItem(title, who, f"https://{who}/{n}/{ago}", when, "gdelt")


@pytest.fixture
def store(tmp_path):
    st = Store(tmp_path / "s.sqlite")
    yield st
    st.close()


def one(store, text=PROFILE) -> industry_news.Industry:
    return industry_news.build(store, profile.parse(text), NOW)[0]


# ── the profile section ───────────────────────────────────────────────────────────────────────


def test_the_profile_reads_industries_and_names_what_is_wrong():
    prof = profile.parse(PROFILE)
    assert prof.industries["semiconductors"].symbols == ("MU", "NVDA")
    assert "semiconductors: 'semiconductor, chip' for MU, NVDA" in profile.render(prof)
    bad = (
        '[collect]\nindustry_news = "nope"\n[industries.x]\nquery = "a"\n'
        '[industries.y]\nquery = "abc"\nsymbols = "MU"\ncolour = 1\n[industries.z]\n'
        'query = "abc"\nsymbols = ["a b"]\n'
    )
    with pytest.raises(profile.ProfileError) as exc:
        profile.parse(bad)
    for part in ("industry_news", "industries.x.query", "y.symbols", "y.colour", "z.symbols"):
        assert part in str(exc.value)
    with pytest.raises(profile.ProfileError, match="must be a table"):
        profile.parse("industries = 3\n")


def test_saving_adds_then_changes_only_its_own_two_lines(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text("# mine\nstore = true\n", encoding="utf-8")
    industry_setup.save("Gold mining", "gold mining", ["gold", "nem", "GOLD"], p)
    first = p.read_text(encoding="utf-8")
    assert first.startswith("# mine\nstore = true\n") and "[industries.gold-mining]" in first
    assert 'symbols = ["GOLD", "NEM"]' in first
    p.write_text(first.replace('"gold mining"', '"gold mining"  # my words'), encoding="utf-8")
    industry_setup.save("gold-mining", "bullion,gold  miner", ["NEM"], p)
    text = p.read_text(encoding="utf-8")
    assert profile.load(p).industries["gold-mining"].terms == ("bullion", "gold miner")
    assert "# my words" in text and text.count("[industries.") == 1
    industry_setup.remove("Gold mining", p)
    assert p.read_text(encoding="utf-8").rstrip() == "# mine\nstore = true"


def test_a_block_without_a_symbols_line_gets_one(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[industries.banks]\nquery = "banks"\n\n[telegram]\nbrief = true\n')
    industry_setup.save("banks", "banking sector", ["JPM"], p)
    prof = profile.load(p)
    assert prof.industries["banks"] == profile.IndustryWatch("banking sector", ("JPM",))
    assert prof.telegram.brief


@pytest.mark.parametrize(
    ("name", "query", "symbols", "words"),
    [
        ("!!", "abc", [], "give the industry a name"),
        ("x", "ab", [], "each 3 to 40"),
        ("x", 'abc" OR domain:x.test', [], "each 3 to 40"),  # no operators of the source
        ("x", "aaa,bbb,ccc,ddd,eee,fff,ggg", [], "1 to 6 words"),
        ("x", " , ", [], "1 to 6 words"),
        ("x", "abc", ["a b"], "not a ticker"),
    ],
)
def test_a_bad_industry_leaves_the_file_as_it_was(tmp_path, name, query, symbols, words):
    p = tmp_path / "c.toml"
    p.write_text(PROFILE, encoding="utf-8")
    with pytest.raises(ValueError, match=words):
        industry_setup.save(name, query, symbols, p)
    assert p.read_text(encoding="utf-8") == PROFILE


def test_limits_and_lists_written_by_hand_are_refused_in_words(tmp_path):
    p = tmp_path / "c.toml"
    for i in range(profile.MAX_INDUSTRIES):
        industry_setup.save(f"n{i}", "some words", [], p)
    with pytest.raises(profile.ProfileError, match="at most 8"):
        industry_setup.save("one-more", "some words", [], p)
    with pytest.raises(profile.ProfileError, match="not one of your industries"):
        industry_setup.remove("nope", p)
    p.write_text('[industries.x]\nquery = "abc"\nsymbols = [\n  "MU",\n]\n')
    with pytest.raises(profile.ProfileError, match="several lines"):
        industry_setup.save("x", "abc", ["NVDA"], p)


# ── proposals from the SEC's codes ────────────────────────────────────────────────────────────


def test_known_codes_get_plain_words_and_others_their_first_words():
    assert industry_setup.plain("3674", "Semiconductors & Related Devices") == (
        "semiconductors", "semiconductor, chip, chipmaker",
    )  # fmt: skip
    assert industry_setup.plain("9999", "Plastic Foam Products, NEC") == (
        "plastic-foam-products", "plastic foam products",
    )  # fmt: skip


def test_stocks_are_grouped_by_code_and_asking_is_a_choice(sec):  # noqa: F811
    prof = profile.parse('[watchlists]\nw = ["ACME", "NEAR", "FUND", "BTCUSDT"]\n')
    assert industry_setup.propose(prof, sec) == [] and sec.seen == []  # looking asks nobody
    (p,) = industry_setup.propose(prof, sec, ask=True)
    assert p.name == "semiconductors" and p.symbols == ("ACME", "NEAR") and not p.exists
    assert "SIC 3674" in p.official and "FUND" not in industry_setup.text([p])
    before = len(sec.seen)
    assert industry_setup.propose(prof, sec) == [p] and len(sec.seen) == before


def test_an_industry_you_follow_is_extended_not_replaced(sec):  # noqa: F811
    prof = profile.parse(
        '[watchlists]\nw = ["ACME", "NEAR"]\n[industries.semiconductors]\n'
        'query = "chips"\nsymbols = ["NEAR"]\n'
    )
    (p,) = industry_setup.propose(prof, sec, ask=True)
    assert p.exists and p.query == "chips" and p.new == ("ACME",)
    assert p.symbols == ("NEAR", "ACME")


# ── collecting ────────────────────────────────────────────────────────────────────────────────


def test_industries_are_collected_apart_from_the_news_of_a_stock(store):
    prof = profile.parse(PROFILE)
    (t,) = collector.plan(prof, what=("industries",))
    assert t.label == "industries/gdelt:semiconductors" and t.query == "semiconductor, chip"
    assert not collector.plan(prof, symbols=["MU"], what=("industries",))  # one ticker's fetch
    off = profile.parse(PROFILE + '[collect]\nindustry_news = "none"\n')
    assert not collector.plan(off, what=("industries",))
    asked = []

    class Source:
        def search(self, query, since, until, limit):
            asked.append((query, (until - since).days, limit))
            found = [head("Chip export rules tighten", who=w) for w in ("a.test", "b.test")]
            return [*found, head("A town plans a new school")]  # mentions a chip in its text

    prov = type("P", (), {"news": lambda self, name: Source()})()
    rep = collector.run(prov, prof, [t], store, NOW)
    assert rep.count("ok") == 1 and asked == [("(semiconductor OR chip)", 7, 250)]
    assert "3 seen, 2 name it in the headline" in rep.render()
    assert store.items_for("news", "semiconductors", "2000") == []
    assert len(store.items_for("industry", "semiconductors", "2000")) == 2


def test_gdelt_waits_between_two_questions_and_asks_for_the_best_over_a_week(monkeypatch):
    clock, slept, sent = [100.0], [], []
    monkeypatch.setattr(gdelt_mod.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gdelt_mod.time, "sleep", slept.append)
    monkeypatch.setattr(gdelt_mod.GdeltDoc, "_last", 0.0)
    monkeypatch.setattr(gdelt_mod, "get_json", lambda url, p, **k: sent.append(p) or {})
    gdelt_mod.GdeltDoc().search("chips", NOW - timedelta(days=7), NOW, 999)
    clock[0] = 102.0
    gdelt_mod.GdeltDoc().search("chips", NOW - timedelta(days=2), NOW)
    assert slept == [pytest.approx(3.5)]
    assert [p["sort"] for p in sent] == ["hybridrel", "datedesc"]
    assert [p["maxrecords"] for p in sent] == [250, 15]


def test_a_gdelt_answer_keeps_what_is_about_the_industry():
    """The shape of a live answer (2026-12-22, question: semiconductor) with invented headlines."""
    raw = json.loads(
        (FIX / "gdelt_artlist_semiconductor_invented_headlines.json").read_text(encoding="utf-8")
    )
    items = gdelt_mod.parse_articles(raw)
    assert len(items) == len(raw["articles"])
    kept = [i for i in items if gdelt_mod.names_one(i.title, ("semiconductor", "chip"))]
    titles = " / ".join(i.title for i in kept)
    assert "$22.6 billion in semiconductor manufacturing" in titles  # not "$22 . 6 billion"
    assert "Leaders Meeting" not in titles and "Townhomes" not in titles
    closing = [i for i in kept if i.title.startswith("Congress moves to close loopholes")]
    assert len({i.source for i in closing}) == 5
    assert {industry_news.theme_of(i.title) for i in closing} == {"Rules and trade"}


def test_the_question_and_the_headline_check():
    assert gdelt_mod.any_of(("chip",)) == "chip"
    assert gdelt_mod.any_of(("chip", "memory maker")) == '(chip OR "memory maker")'
    assert gdelt_mod.names_one("Chips rally", ("chip",))
    assert gdelt_mod.names_one("Memory makers cut output", ("memory maker",))
    assert not gdelt_mod.names_one("Chipotle opens a store", ("chip",))
    assert gdelt_mod.tidy("Up 4 , 5 %  , says A . Smith") == "Up 4,5%, says A. Smith"


# ── themes and stories ────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("title", "theme"),
    [
        ("US weighs new export curbs on chips", "Rules and trade"),
        ("Memory shortage hits supply of phones", "Supply and production"),
        ("DRAM prices jump as demand rises", "Demand and prices"),
        ("Researchers unveil faster memory", "Technology"),
        ("Asian stocks rally as AI trades roar back", "Other"),  # AI is in every market report
        ("Chipmaker to acquire rival in $4bn takeover", "Deals and money"),
        ("Typhoon closes ports", "Conflict and disaster"),
        ("Five things to know", "Other"),
        ("Aircraft award season begins", "Other"),  # whole words: no "war" in "award"
    ],
)
def test_a_headline_goes_to_the_theme_its_words_name(title, theme):
    assert industry_news.theme_of(title) == theme


def test_a_theme_that_lasts_is_told_from_a_new_and_a_passing_one(store):
    items = [head("Export rules tighten", d, f"{d % 3}.test", d) for d in range(12)]
    items += [head("Shortage of parts", 0, "x.test"), head("Demand falls", 9, "x.test")]
    store.save_items("industry", items, symbol="semiconductors")
    it = one(store)
    by = {t.name: t for t in it.themes}
    assert it.covered == 12 and it.themes[0].name == "Rules and trade"
    lasting = by["Rules and trade"]
    assert (lasting.on, lasting.outlets, lasting.status) == (12, 3, "keeps coming up")
    assert lasting.days[-12:] == [1] * 12 and sum(lasting.days[:-12]) == 0
    assert by["Supply and production"].status == "new"
    assert by["Demand and prices"].status == "now and then"
    assert industry_news.theme_words(lasting, 12) == "on 12 of 12 days with news, 3 outlets"


def test_with_a_few_days_of_news_nothing_is_said_about_lasting(store):
    items = [head("Export rules tighten", d, f"{d}.test") for d in range(5)]
    store.save_items("industry", items, symbol="semiconductors")
    assert [t.status for t in one(store).themes] == [""]


def test_copies_of_one_report_count_as_one_story_with_several_outlets(store):
    title = "Chip makers warn of a shortage next year"
    store.save_items("industry", [
        head("Newest report of one outlet", 0, "z.test"),
        head(title, 1, "www.a.test"), head(f"{title} | The Daily", 1.1, "b.test"),
        head(f"{title} - Wire", 1.2, "c.test"), head(title, 1.3, "a.test"),
        head("An old one", 9, "a.test"),
    ], symbol="semiconductors")  # fmt: skip
    it = one(store)
    assert [len(s.outlets) for s in it.stories] == [3, 1]  # the widely carried one first
    assert industry_news.story_words(it.stories[0], NOW).startswith("a.test and 2 more")
    assert "An old one" not in [s.title for s in it.stories]


# ── the group and the portfolio ───────────────────────────────────────────────────────────────


def bars(daily: float, n: int = 40) -> pd.DataFrame:
    days = pd.bdate_range(end="2026-12-21", periods=n)
    close = pd.Series(100 * np.cumprod(np.full(n, 1 + daily)), index=days)
    return pd.DataFrame({"open": close, "high": close, "low": close, "close": close, "volume": 1.0})


def test_the_group_is_the_average_of_its_stocks_and_their_peers(store):
    for sym, daily in (("MU", 0.02), ("AMD", 0.0), ("NVDA", 0.01), ("SPY", 0.001), ("KO", 0.0)):
        store.save_bars("alphavantage", sym, bars(daily))
    it = one(store)
    assert set(it.members) == {"MU", "AMD", "NVDA"}
    assert it.ret5 == pytest.approx(1.01**5 - 1) and it.ret20 == pytest.approx(1.01**20 - 1)
    assert it.bench == "SPY" and it.bench5 == pytest.approx(1.001**5 - 1)
    assert it.held == ["MU"] and 0.5 < it.weight < 0.8
    out = industry_news.text([it], NOW)
    assert "Group of 3: +5.1% in 5 days, +22.0% in 20 (SPY +0.5% and +2.0%)" in out
    assert "% of what you hold (MU)" in out and "not predicted" in out


def test_what_is_missing_is_said(store):
    it = one(store)
    assert it.ret5 is None and it.weight is None
    assert any("next collection" in g for g in it.gaps)
    assert any("No prices are stored" in g for g in it.gaps)
    store.save_bars("alphavantage", "NVDA", bars(0.01))
    assert any("Only NVDA has stored prices" in g for g in one(store).gaps)
    bare = '[industries.x]\nquery = "abc"\n[collect]\nindustry_news = "none"\n'
    gaps = " ".join(one(store, bare).gaps)
    assert "switched off" in gaps and "No stock is assigned" in gaps
    assert industry_news.build(store, profile.Profile(), NOW) == []
    assert "You follow no industry yet" in industry_news.text([])


def test_today_carries_the_industries_in_its_text(store):
    store.save_items("industry", [head("Export rules tighten")], symbol="semiconductors")
    out = today.text(today.build(store, profile.parse(PROFILE), NOW))
    assert "Your industries" in out and "Rules and trade: on 1 of 1 day with news" in out
    assert "Your industries" not in today.text(today.build(store, profile.Profile(), NOW))


def test_the_command_line_follows_shows_and_forgets(tmp_path, capsys):
    config, st = str(tmp_path / "c.toml"), str(tmp_path / "s.sqlite")
    base = ["--config", config, "industries", "--store", st]
    assert cli.main([*base, "--add", "Semiconductors", "--symbols", "mu,nvda"]) == 0
    assert profile.load(config).industries["semiconductors"].symbols == ("MU", "NVDA")
    assert cli.main(base) == 0
    assert "No news stored yet" in capsys.readouterr().out
    assert cli.main([*base, "--remove", "semiconductors"]) == 0
    assert not profile.load(config).industries


# ── the pages ─────────────────────────────────────────────────────────────────────────────────


def test_the_pages_show_themes_and_let_you_follow_change_and_stop(client, demo_env):  # noqa: F811
    for path in ("/today", "/industries"):
        text = client.get(path).text
        assert "Rules and trade" in text and "keeps coming up" in text, path
        assert 'class="istrip"' in text and "% of what you hold (ACMEX)" in text, path
    csrf = csrf_of(client)

    def post(path, **data):
        return client.post(path, data={"csrf": csrf, **data}, headers=ORIGIN)

    found = post("/industries/find").text
    assert "Follow Invented cloud services" in found and "HOOLI" in found
    r = post("/industries/save", name="Cloud", query="cloud", symbols="hooli")
    assert r.status_code == 303 and r.headers["location"] == "/industries?msg=industry-saved"
    after = client.get(r.headers["location"]).text
    assert "Industry saved" in after and "<h2>Cloud</h2>" in after
    assert "No news stored yet" in after and "Only HOOLI has stored prices" in after
    r = post("/industries/remove", name="cloud")
    assert r.status_code == 303 and "<h2>Cloud</h2>" not in client.get("/industries").text


def test_bad_input_is_explained_and_headlines_are_escaped(client, demo_env):  # noqa: F811
    st = Store(demo_env / "store.sqlite")
    evil = NewsItem("<script>x</script> export rules", "e.test", "javascript:alert(1)",
                    datetime.now(UTC) - timedelta(hours=1), "gdelt")  # fmt: skip
    st.save_items("industry", [evil], symbol="robotics")
    st.close()
    for path in ("/today", "/industries"):
        assert "<script>x" not in client.get(path).text
        assert "javascript:" not in client.get(path).text
    csrf = csrf_of(client)
    data = {"csrf": csrf, "name": "x", "query": "abc", "symbols": "a b"}
    r = client.post("/industries/save", data=data, headers=ORIGIN)
    assert r.status_code == 400 and "not a ticker symbol" in r.text
    r = client.post("/industries/remove", data={"csrf": csrf, "name": "nope"}, headers=ORIGIN)
    assert r.status_code == 400 and "not one of your industries" in r.text


def test_empty_states_offer_one_next_step(client, demo_env, monkeypatch):  # noqa: F811
    config = demo_env / "config.toml"
    config.write_text('[watchlists]\nw = ["ACMEX"]\n', encoding="utf-8")
    assert "Choose the industries to follow" in client.get("/today").text
    page = client.get("/industries").text
    assert "Find the industries of my stocks" in page and "Name one yourself" in page
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.delenv("SOBERBULL_CONTACT", raising=False)
    page = client.get("/industries").text
    assert 'href="/setup#key-SOBERBULL_CONTACT"' in page
    assert "Find the industries of my stocks" not in page
    config.write_text("", encoding="utf-8")
    assert "Add a stock on the Portfolio page first" in client.get("/industries").text


def test_a_failing_lookup_is_told_in_words_and_can_be_repeated(client, monkeypatch):  # noqa: F811
    def broken(self, tickers, ask):
        raise ConnectorError("https://www.sec.gov/files/x.json: HTTP 403")

    monkeypatch.setattr("soberbull.demo_sources.DemoIndustry.codes", broken)
    csrf = csrf_of(client)
    text = client.post("/industries/find", data={"csrf": csrf}, headers=ORIGIN).text
    assert "No proposal" in text and "refused the request" in text
    assert "Find the industries of my stocks" in text
