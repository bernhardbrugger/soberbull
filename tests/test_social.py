"""Posts of followed X accounts, and the trending lists: parsing, the monthly count and the
daily budget, errors that never carry the token, the store, the profile, the widgets. The answer
shapes are the documented ones, in hand-made samples; nothing here calls a live service."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from soberbull import collector, registry
from soberbull.connectors import ConnectorError
from soberbull.connectors import attention as att
from soberbull.connectors import social as social_mod
from soberbull.connectors.social import XPosts, cashtags, handle_from, parse_posts, parse_user
from soberbull.profile import DEFAULT_BUDGETS, ProfileError, parse
from soberbull.providers import Providers
from soberbull.store import Store

FIX = Path(__file__).parent / "fixtures"
USER = json.loads((FIX / "x_user_documented_shape.json").read_text())
POSTS = json.loads((FIX / "x_posts_documented_shape.json").read_text())
TOKEN = "AAAA-secret-bearer-token"


@pytest.fixture(autouse=True)
def _own_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("X_MONTHLY_LIMIT", raising=False)
    monkeypatch.setenv("X_BEARER_TOKEN", TOKEN)


def test_handles_are_checked_and_an_at_sign_is_dropped():
    assert handle_from("@naval") == "naval" and handle_from(" Unusual_Whales ") == "Unusual_Whales"
    for bad in ("", "a b", "x" * 16, "no-dash", "<b>", "@@x y"):
        with pytest.raises(ConnectorError, match="not an account name"):
            handle_from(bad)


def test_cashtags_come_from_xs_entities_else_from_the_text_in_order_once_each():
    assert cashtags("x", {"cashtags": [{"tag": "nvda"}, {"tag": "NVDA"}, {"tag": "AMD"}]}) == (
        "NVDA",
        "AMD",
    )
    assert cashtags("late to $zzz and $ZZZ, $BRK.B too, $5 not a ticker, US$ no") == (
        "ZZZ",
        "BRK.B",
    )
    assert cashtags("no tags") == () and cashtags("a$b") == ()


def test_a_user_answer_gives_the_id_and_an_error_answer_says_so():
    assert parse_user(USER, "marketmaven") == "2244994945"
    for payload, match in (
        ({}, "no account id"),
        ({"data": {"id": "abc"}}, "no account id"),
        ({"errors": [{"detail": "Could not find user with username: [zz]."}]}, "Could not find"),
    ):
        with pytest.raises(ConnectorError, match=match):
            parse_user(payload, "zz")


def test_posts_are_parsed_newest_first_with_cashtags_and_broken_ones_skipped():
    got = parse_posts(POSTS, "marketmaven")
    assert [p.id for p in got] == [
        "1850000000000000003", "1850000000000000002", "1850000000000000001",
    ]  # fmt: skip
    first = got[0]
    assert first.tickers == ("NVDA", "ACMEX") and first.created.tzinfo is UTC
    assert first.text == "Watching $NVDA and $ACMEX today. Not advice."  # whitespace tidied
    assert first.url == "https://x.com/marketmaven/status/1850000000000000003"
    assert got[2].tickers == ("ZZZ",)
    with pytest.raises(ConnectorError, match="Too Many Requests"):
        parse_posts({"title": "Too Many Requests", "detail": "Too Many Requests"}, "x")
    with pytest.raises(ConnectorError, match="not a JSON object"):
        parse_posts([], "x")


class Fake:
    def __init__(self, error: str | None = None):
        self.calls: list[tuple[str, dict, dict]] = []
        self.error = error

    def __call__(self, url, params=None, **kw):
        self.calls.append((url, dict(params or {}), kw))
        if self.error:
            raise ConnectorError(f"{url}: {self.error}")
        return USER if "/users/by/username/" in url else POSTS


def test_an_account_costs_two_requests_the_first_time_and_one_after_and_none_when_cached(
    monkeypatch,
):
    fake = Fake()
    monkeypatch.setattr(social_mod, "get_json", fake)
    client = registry.create("social", "x")
    got = client.posts(["marketmaven"])
    assert len(got) == 3 and len(fake.calls) == 2 and social_mod.requests_used() == 2
    url, params, kw = fake.calls[1]
    assert url == "https://api.x.com/2/users/2244994945/tweets" and kw["retries"] == 0
    assert kw["headers"] == {"Authorization": f"Bearer {TOKEN}"}
    assert (
        params["exclude"] == "retweets,replies" and params["tweet.fields"] == "created_at,entities"
    )
    client.posts(["MarketMaven"])  # the same account in another spelling: both answers cached
    assert len(fake.calls) == 2
    fresh = XPosts()  # a new object (new process): the post cache lives on disk too
    assert len(fresh.posts(["marketmaven"])) == 3 and len(fake.calls) == 2


def test_posts_older_than_the_asked_day_are_left_out(monkeypatch):
    monkeypatch.setattr(social_mod, "get_json", Fake())
    since = datetime(2026, 11, 22, tzinfo=UTC)
    got = XPosts().posts(["marketmaven"], since)
    assert [p.id[-1] for p in got] == ["3", "2"]


def test_the_monthly_limit_stops_before_x_is_asked_and_a_failure_is_counted_not_cached(
    monkeypatch,
):
    fake = Fake()
    monkeypatch.setattr(social_mod, "get_json", fake)
    monkeypatch.setenv("X_MONTHLY_LIMIT", "3")
    client = XPosts()
    client.posts(["marketmaven"])  # 2 requests
    with pytest.raises(ConnectorError, match="this month's 3 requests are used"):
        client.posts(["other_one", "third_one"])  # needs 2 more: the second is refused
    assert len(fake.calls) == 3
    monkeypatch.delenv("X_MONTHLY_LIMIT")
    bad = Fake(error="HTTP 429")
    monkeypatch.setattr(social_mod, "get_json", bad)
    with pytest.raises(ConnectorError, match="rate limit was reached"):
        XPosts().posts(["fresh_acct"])
    assert len(bad.calls) == 1  # no automatic second try


@pytest.mark.parametrize(
    "code, words",
    [
        ("401", "refused the token"),
        ("402", "no credits"),
        ("403", "does not allow reading"),
        ("404", "does not know that account"),
    ],
)
def test_xs_errors_become_a_sentence_and_the_token_never_appears(monkeypatch, code, words):
    monkeypatch.setattr(social_mod, "get_json", Fake(error=f"HTTP {code} for {TOKEN}"))
    with pytest.raises(ConnectorError) as err:
        XPosts().posts(["marketmaven"])
    assert words in str(err.value) and TOKEN not in str(err.value)
    monkeypatch.setattr(social_mod, "get_json", Fake(error=f"weird {TOKEN}"))
    with pytest.raises(ConnectorError) as odd:
        XPosts().posts(["another_acct"])
    assert TOKEN not in str(odd.value) and "<token>" in str(odd.value)


def test_without_a_token_it_says_where_to_get_one(monkeypatch):
    monkeypatch.delenv("X_BEARER_TOKEN")
    monkeypatch.setattr("soberbull.envvars.lookup", lambda name: (None, None))
    with pytest.raises(ConnectorError, match="X_BEARER_TOKEN"):
        registry.create("social", "x")


def test_the_store_keeps_each_post_once_and_finds_them_by_time_and_ticker(tmp_path):
    posts = parse_posts(POSTS, "marketmaven")
    st = Store(tmp_path / "s.sqlite")
    try:
        assert st.save_posts(posts) == 3 and st.save_posts(posts) == 0  # a post is stored once
        latest = st.posts_latest(10)
        assert [p["id"][-1] for p in latest] == ["3", "2", "1"]
        assert latest[0]["tickers"] == ["NVDA", "ACMEX"] and latest[0]["author"] == "marketmaven"
        assert [p["id"][-1] for p in st.posts_latest(10, "2026-11-22T00:00:00")] == ["3", "2"]
        assert len(st.posts_latest(1)) == 1
        assert [p["id"][-1] for p in st.posts_for("acmex")] == ["3"] and st.posts_for("AC") == []
        assert st.posts_for("nvda")[0]["text"].startswith("Watching")
    finally:
        st.close()


def test_the_profile_lists_accounts_validated_and_a_budget_for_x_exists():
    prof = parse('[collect]\nx = ["@naval", "unusual_whales", "naval"]\n[symbols.MU]\n')
    assert prof.collect.x == ("naval", "unusual_whales")  # the @ dropped, repeats merged
    assert DEFAULT_BUDGETS["x"] == 20 and prof.collect.budgets["x"] == 20
    for bad in ('x = ["no-dash"]', "x = [5]", 'x = "naval"'):
        with pytest.raises(ProfileError):
            parse(f"[collect]\n{bad}\n")
    assert parse("").collect.x == ()


def test_a_collection_asks_for_each_followed_account_and_stores_the_posts(tmp_path, monkeypatch):
    class Source:
        def __init__(self):
            self.asked = []

        def posts(self, accounts, since=None, per_account=10):
            self.asked.append((accounts, since))
            return parse_posts(POSTS, accounts[0])

    source = Source()

    class P(Providers):
        def social(self, name):
            return source

    prof = parse('[collect]\nx = ["marketmaven", "chartchad"]\n[symbols.MU]\n')
    targets = collector.plan(prof, what=("social",))
    assert [t.label for t in targets] == ["social/x:marketmaven", "social/x:chartchad"]
    st = Store(tmp_path / "s.sqlite")
    try:
        now = datetime(2026, 11, 24, tzinfo=UTC)
        report = collector.run(P(), prof, targets, st, now)
        assert [o.status for o in report.outcomes] == ["ok", "ok"]
        assert source.asked[0][1] == now - timedelta(days=14)
        assert [o.new_rows for o in report.outcomes] == [3, 0]  # the second sent the same ids
        assert len(st.posts_latest(50)) == 3  # a post is stored once, whoever asked for it
    finally:
        st.close()


def test_the_trending_list_is_parsed_ranked_and_skips_what_is_not_a_ticker(monkeypatch):
    monkeypatch.setattr(
        att,
        "get_json",
        lambda url, *a, **k: {
            "coins": [{"item": {"symbol": "btc", "name": "Bitcoin"}}, {"item": None}, "x"]
        },
    )
    coin = att.CoinGeckoTrending().snapshots()[0]
    assert [(r.symbol, r.rank, r.name) for r in coin.rows] == [("BTC", 1, "Bitcoin")]
    for payload in ({}, {"coins": []}):
        monkeypatch.setattr(att, "get_json", lambda url, *a, _p=payload, **k: _p)
        with pytest.raises(ConnectorError):
            att.CoinGeckoTrending().snapshots()


def test_the_real_coingecko_answer_is_read_in_its_order(monkeypatch):
    # the real answer of 2026-11-29, trimmed to the coins and without each coin's price block
    fixture = Path(__file__).parent / "fixtures" / "coingecko_trending_live_2026-11-29_trimmed.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    monkeypatch.setattr(att, "get_json", lambda *a, **k: payload)
    rows = att.CoinGeckoTrending().snapshots()[0].rows
    assert len(rows) == 15
    assert [(r.symbol, r.rank, r.name) for r in rows[:2]] == [
        ("DRV", 1, "Derive"),
        ("PEI", 2, "Pepe Intelligence"),
    ]
    assert ("BTC", 8, "Bitcoin") in [(r.symbol, r.rank, r.name) for r in rows]


def test_the_new_sources_are_registered_with_honest_status_and_limits():
    # CoinGecko ran live on 2026-11-29; X never did
    for kind, ident, status in (
        ("social", "x", "experimental"),
        ("attention", "coingecko", "works"),
    ):
        spec = registry.get(kind, ident)
        assert spec.status == status and spec.terms and spec.limits, ident
    x = registry.get("social", "x")
    assert x.needs == ("X_BEARER_TOKEN",) and "200 requests a month" in x.limits
    assert "not yet run live" in x.limits and "bills" in x.limits
    with pytest.raises(ConnectorError):
        registry.get(
            "attention", "stocktwits"
        )  # removed: its host answers scripts with a bot check
    assert Providers().attention("coingecko").name == "coingecko"
