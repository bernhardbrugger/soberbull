"""`soberbull demo`: try the desk in a minute, without a key and without touching your own data.

It builds a separate folder (never your profile, store or settings) with **invented** companies,
prices, filings, insider trades, a thesis and a market-wide scan, then serves the dashboard on it.
Every company and ticker is made up (ACMEX, HOOLI, ...), the numbers come from a seeded random
generator, and the dashboard says so on every page. Live requests are switched off, so the demo
neither needs a key nor spends one.

The project ships code, never data: nothing here is a real price, and nothing is stored anywhere
but the demo folder.
"""

from __future__ import annotations

import json
import math
import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import commands, demo_ideas, demo_outlook, demo_voices, hypotheses, journal
from . import profile as profile_mod
from .analytics import hypothesis as hyp
from .connectors.base import InsiderTrade, NewsItem
from .connectors.econ_calendar import Release
from .connectors.scan import IndexEntry
from .store import Store

MARKER = ".soberbull-demo"
OWN_FILES = ("store.sqlite", "config.toml", "ui.json", "desk.json", "collect.lock", MARKER)
BANNER = (
    "Demo: every company, price and filing here is invented. Live collection and live questions "
    "are switched off. Your own data is not touched; run `soberbull dashboard` for it."
)

CONFIG = """\
# soberbull demo profile: invented companies, nothing real.
store = true

[defaults]
provider = "alphavantage"

[watchlists]
demo = ["ACMEX", "HOOLI", "PIEDP", "DEMOX"]

[collect]
macro = [
  "EXR/D.USD.EUR.SP00.A", "nyfed:SOFR", "nyfed:EFFR_TARGET_UPPER", "treasury:10Y",
  "treasury:10Y-2Y", "fng:crypto", "wikipedia:Bitcoin", "cftc:GOLD",
  "google-trends:Acme_Robotics", "google-trends:Moonshot_Mining",
]
attention = ["apewisdom", "reddit-board", "coingecko"]
scan = true
voices = ["capitol-street-bets"]
x = ["marketmaven", "chartchad", "quietquant"]

[industries.robotics]
query = "robot, robotics, gripper"
symbols = ["ACMEX", "PIEDP"]

[symbols.ACMEX]
benchmark = "DEMOX"
peers = ["HOOLI", "PIEDP"]
filings = true
query = "Acme Robotics"

[symbols.HOOLI]
benchmark = "DEMOX"
filings = true
query = "Hooli"

[symbols.PIEDP]
benchmark = "DEMOX"
filings = true
query = "Pied Piper"

[portfolio]
cash = 2500
currency = "USD"

[portfolio.positions]
ACMEX = { shares = 40, cost = 82.5 }
HOOLI = { shares = 25, cost = 61.0 }
"""

# symbol: (company, drift, noise, beta, last day's move, last close)
STOCKS = {
    "ACMEX": ("Acme Robotics", 0.0009, 0.014, 1.2, -0.052, 71.40),
    "HOOLI": ("Hooli Cloud", 0.0006, 0.011, 0.9, 0.011, 64.20),
    "PIEDP": ("Pied Piper Systems", 0.0003, 0.013, 1.0, 0.006, 38.90),
}
BENCH = ("DEMOX", 120.30)
MACRO = {
    ("ecb", "EXR/D.USD.EUR.SP00.A"): (1.0950, 1.0989),
    ("nyfed", "SOFR"): (3.90, 3.93),
    ("nyfed", "EFFR_TARGET_UPPER"): (4.0, 4.0),
    ("treasury", "10Y"): (4.31, 4.29),
    ("treasury", "10Y-2Y"): (0.29, 0.30),
    ("fng", "crypto"): (38.0, 41.0),
    ("wikipedia", "Bitcoin"): (41200.0, 43850.0),
    ("cftc", "GOLD"): (212000.0, 216500.0),
}


def default_dir() -> Path:
    return Path(os.environ.get("SOBERBULL_DEMO_DIR") or Path.home() / ".soberbull" / "demo")


def is_demo() -> bool:
    return os.environ.get("SOBERBULL_DEMO") == "1"


def prepare_dir(path: Path) -> None:
    """A fresh demo folder. An existing one is only wiped when it carries the demo marker; a
    folder with anything else in it is refused, and only the demo's own files are ever removed."""
    if path.exists():
        if not path.is_dir():
            raise ValueError(f"{path} is not a folder")
        found = list(path.iterdir())
        if found and not (path / MARKER).exists():
            raise ValueError(
                f"{path} is not empty and not a demo folder, so nothing was deleted. "
                "Pick a new folder with --dir."
            )
        for item in found:
            if item.name in OWN_FILES or item.name.startswith("store.sqlite"):
                item.unlink()
            elif item.name == "cache" and item.is_dir():
                shutil.rmtree(item)
    path.mkdir(parents=True, exist_ok=True)
    (path / MARKER).write_text("Created by `soberbull demo`. Safe to delete.\n", encoding="utf-8")


def use(path: Path) -> dict[str, str]:
    """Point this process at the demo folder (store, profile, layout, cache) and mark the demo."""
    env = {
        "SOBERBULL_STORE": str(path / "store.sqlite"),
        "SOBERBULL_CONFIG": str(path / "config.toml"),
        "SOBERBULL_UI": str(path / "ui.json"),
        "SOBERBULL_DESK": str(path / "desk.json"),
        "SOBERBULL_CACHE": str(path / "cache"),
        "SOBERBULL_DEMO": "1",
    }
    os.environ.update(env)
    return env


GUESSES = (  # (written days ago, by whom, the guess, the words); the prices they meet are invented
    (190, "you", hyp.make("ACMEX", "down_days", n=2, horizon=3),
     "After two red days in a row Acme usually bounces."),
    (150, "ai", hyp.make("HOOLI", "market_fall", 1, 1, "worse", 5),
     "Hooli takes longer than others to recover when the market has a bad day."),
    (90, "idea", hyp.make("PIEDP", "above", n=20, horizon=10),
     "People who follow averages buy when a price climbs above one."),
)  # fmt: skip


# ── the invented data ─────────────────────────────────────────────────────────────────────────


def _frame(close: np.ndarray, rng: np.random.Generator, index: pd.DatetimeIndex) -> pd.DataFrame:
    spread = close * rng.uniform(0.002, 0.012, len(close))
    return pd.DataFrame(
        {
            "open": close * (1 + rng.normal(0, 0.003, len(close))),
            "high": close + spread,
            "low": close - spread,
            "close": close,
            "volume": rng.integers(1_500_000, 3_500_000, len(close)).astype(float),
        },
        index=index,
    )


def _prices(store: Store, now: datetime, n: int = 300) -> None:
    index = pd.date_range(end=pd.Timestamp((now - timedelta(days=1)).date()), periods=n, freq="B")
    market = np.random.default_rng(1).normal(0.0004, 0.009, n)
    market[-1] = 0.004
    close = np.cumprod(1 + market)
    close *= BENCH[1] / close[-1]
    store.save_bars(
        "alphavantage", BENCH[0], _frame(close, np.random.default_rng(9), index), now=_stamp(now)
    )
    for i, (sym, (_, drift, noise, beta, last, target)) in enumerate(STOCKS.items()):
        rng = np.random.default_rng(10 + i)
        r = drift + beta * market + rng.normal(0, noise, n)
        r[-1] = last
        close = np.cumprod(1 + r)
        close *= target / close[-1]
        store.save_bars("alphavantage", sym, _frame(close, rng, index), now=_stamp(now))


def _stamp(now: datetime) -> str:
    return now.astimezone(UTC).isoformat(timespec="seconds")


def _filing(title: str, url: str, published: datetime) -> NewsItem:
    return NewsItem(title, "sec.gov", url, published, "sec")


def _trade(acc, sym, owner, role, code, day, filed, shares, price, planned=False) -> InsiderTrade:
    return InsiderTrade(
        acc, sym, owner, role, code, day.strftime("%Y-%m-%d"), filed.strftime("%Y-%m-%d"),
        shares, price, round(shares * price, 2), code == "P", planned, shares * 9, "",
    )  # fmt: skip


def _filings_news_insiders(store: Store, now: datetime) -> None:
    earnings = (
        "8-K current report: results of operations (earnings); financial statements and exhibits"
    )
    h = lambda n: now - timedelta(hours=n)  # noqa: E731
    store.save_items("filing", [
        _filing(earnings, "https://demo.invalid/acmex/8k", h(5)),
        *[_filing("Form 4 (insider transaction report)", f"https://demo.invalid/acmex/f4-{i}", h(6))
          for i in range(4)],
        _filing("10-Q periodic report", "https://demo.invalid/acmex/10q", now - timedelta(days=40)),
        # an old filing every month: enough past events for an event study to have something to say
        *[_filing(earnings if k % 2 else "10-Q periodic report", f"https://demo.invalid/acmex/old-{k}",
                  now - timedelta(days=70 + 24 * k)) for k in range(9)],
    ], now=_stamp(now), symbol="ACMEX")  # fmt: skip
    store.save_items("filing", [
        _filing("13F-HR", "https://demo.invalid/hooli/13f", h(30)),
        _filing(earnings, "https://demo.invalid/hooli/e1", now - timedelta(days=80)),
        _filing(earnings, "https://demo.invalid/hooli/e2", now - timedelta(days=171)),
        _filing("8-K current report: Regulation FD disclosure",
                "https://demo.invalid/hooli/8k", h(20)),
    ], now=_stamp(now), symbol="HOOLI")  # fmt: skip
    last = pd.date_range(end=pd.Timestamp((now - timedelta(days=1)).date()), periods=1, freq="B")[0]
    noon = last.to_pydatetime().replace(hour=14, minute=30, tzinfo=UTC)  # the last day with prices
    store.save_items("news", [
        NewsItem("Large customer of Acme Robotics delays a warehouse project", "demo.invalid",
                 "https://demo.invalid/n/4", noon, "alphavantage", publisher="Demo Wire",
                 sentiment=-0.21, sentiment_label="Somewhat-Bearish", relevance=0.71),
        NewsItem("Acme Robotics cuts guidance as warehouse orders slow", "demo.invalid",
                 "https://demo.invalid/n/1", h(6), "alphavantage", publisher="Demo Wire",
                 sentiment=-0.34, sentiment_label="Bearish", relevance=0.82),
        NewsItem("Analysts split on whether robotics demand has peaked", "demo.invalid",
                 "https://demo.invalid/n/2", h(30), "alphavantage", publisher="Demo Wire",
                 sentiment=0.05, sentiment_label="Neutral", relevance=0.35),
        NewsItem("Hooli Cloud wins a large public-sector contract", "demo.invalid",
                 "https://demo.invalid/n/3", h(12), "alphavantage", publisher="Demo Wire",
                 sentiment=0.41, sentiment_label="Bullish", relevance=0.77),
    ], now=_stamp(now), symbol="ACMEX")  # fmt: skip
    day = lambda n: now - timedelta(days=n)  # noqa: E731
    store.save_insiders([
        _trade("0099-26-000001", "ACMEX", "Jane Example", "Chief Financial Officer", "P",
               day(9), day(7), 1200, 76.4),
        _trade("0099-26-000002", "ACMEX", "Joe Sample", "Chief Executive Officer", "S",
               day(20), day(18), 5000, 84.1, planned=True),
        _trade("0099-26-000003", "ACMEX", "Joe Sample", "Chief Executive Officer", "S",
               day(21), day(18), 3000, 83.9, planned=True),
        _trade("0099-26-000004", "HOOLI", "Pat Placeholder", "Director", "P",
               day(33), day(31), 800, 58.0),
    ], now=_stamp(now))  # fmt: skip


def _industry_news(store: Store, now: datetime) -> None:
    """A month of invented industry headlines: one theme that stays, one that comes and goes, one
    that is new, and a report that several outlets carry."""
    story = {
        "export": ("Draft export rules for warehouse robots move ahead", 1, 25, 2),
        "tariff": ("Robot makers ask for relief from motor tariffs", 2, 28, 3),
        "supply": ("Shortage of gearboxes slows robot production", 4, 29, 6),
        "demand": ("Logistics firms review orders for picking robots", 5, 27, 9),
        "tech": ("Researchers unveil a gripper that handles eggs", 0, 2, 1),
    }
    outlets = ("wire.demo.invalid", "daily.demo.invalid", "trade.demo.invalid", "tech.demo.invalid")
    items = []
    for key, (title, first, last, step) in story.items():
        for k, ago in enumerate(range(first, last + 1, step)):
            for who in outlets[: 1 + (k + len(key)) % 3]:
                items.append(
                    NewsItem(
                        title if k == 0 else f"{title}, part {k + 1}",
                        who,
                        f"https://{who}/{key}/{k}",
                        now - timedelta(days=ago, hours=2),
                        "gdelt",
                    )
                )
    store.save_items("industry", items, now=_stamp(now), symbol="robotics")


def _scan(store: Store, now: datetime) -> None:
    """A market-wide scan with a cluster of buyers, one large purchase, a cluster of sellers and a
    crowd of small trades, read only in part so the coverage warning shows."""
    n = [0]

    def line(sym, issuer, owner, role, code, ago, value):
        n[0] += 1
        filed = (now - timedelta(days=ago)).date()
        price = 20.0 + n[0]
        traded = (filed - timedelta(days=1)).isoformat()
        store.scan_save_trades(issuer, [InsiderTrade(
            f"0098-26-{n[0]:06d}", sym, owner, role, code, traded, filed.isoformat(),
            round(value / price), price, float(value), code == "P", False, 9000.0,
            "https://demo.invalid/form4")])  # fmt: skip

    for owner, role, ago, value in [
        ("Ann Demo", "Chief Executive Officer", 9, 90_000),
        ("Bo Demo", "Chief Financial Officer", 7, 60_000),
        ("Cy Demo", "Director", 6, 45_000),
    ]:
        line("WAYNX", "Wayne Industries (demo)", owner, role, "P", ago, value)
    line("UMBRX", "Umbrella Biotech (demo)", "Dee Demo", "Chairman of the Board", "P", 4, 820_000)
    for owner, role, value in [
        ("Eli Demo", "Chief Executive Officer", 900_000),
        ("Fay Demo", "Chief Financial Officer", 700_000),
        ("Gus Demo", "Chief Technology Officer", 800_000),
    ]:
        line("SOYLX", "Soylent Foods (demo)", owner, role, "S", 5, value)
    for i in range(14):  # the many small, ordinary trades
        code = "P" if i % 3 else "S"
        line(f"DMX{i:02d}", f"Demo Company {i} (demo)", f"Person {i}", "Director", code,
             2 + i % 9, 8_000 + 1_500 * i)  # fmt: skip
    stamp = _stamp(now)
    day = now.date()
    done = 0
    while done < 4:
        day -= timedelta(days=1)
        if day.weekday() >= 5:
            continue
        done += 1
        store.scan_register_day(day.isoformat(), [
            IndexEntry(f"0097-26-{day:%m%d}{i:03d}", day.isoformat(), "edgar/data/0/x.txt", "")
            for i in range(40)
        ], stamp)  # fmt: skip
    store.db.execute("UPDATE scan_filings SET status='ok' WHERE rowid % 3 != 0")
    store.db.commit()


CALENDAR = (  # invented dates: (days from today, release id, plain name, FRED-style name)
    (2, 101, "Fed interest-rate decision", "FOMC Press Release"),
    (4, 50, "Jobs report (unemployment and payrolls)", "Employment Situation"),
    (9, 10, "Inflation report (consumer prices)", "Consumer Price Index"),
    (10, 9, "Retail sales report", "Advance Monthly Sales for Retail and Food Services"),
    (23, 53, "Economic growth report (GDP)", "Gross Domestic Product"),
)


def _calendar(store: Store, now: datetime) -> None:
    """Invented release dates, moved to the next weekday so they look like a real calendar."""
    found = []
    for ahead, rid, plain, name in CALENDAR:
        day = (now + timedelta(days=ahead)).date()
        day += timedelta(days=max(0, 7 - day.weekday()) if day.weekday() >= 5 else 0)
        found.append(Release(day, plain, name, rid))
    store.save_calendar("fred-calendar", found, now.date().isoformat(), _stamp(now))


def _macro(store: Store, now: datetime) -> None:
    days = pd.to_datetime([(now - timedelta(days=2)).date(), (now - timedelta(days=1)).date()])
    for (provider, series), values in MACRO.items():
        store.save_macro(
            provider, series, pd.DataFrame({"value": list(values)}, index=days), _stamp(now)
        )


TRENDS = {  # invented search interest: (base, spike day counted back from today, spike height)
    "Acme_Robotics": (22, 3, 70),
    "Moonshot_Mining": (35, 21, 60),
}


def _trends(store: Store, now: datetime) -> None:
    """Three months of invented, daily search interest for two invented words."""
    days = pd.to_datetime([(now - timedelta(days=n)).date() for n in range(90, 0, -1)])
    for name, (base, spike_back, height) in TRENDS.items():
        values = []
        for i in range(len(days)):
            back = len(days) - i
            wave = 5 * math.sin(i / 4.0) + (i % 7) * 0.8
            bump = height * math.exp(-abs(back - spike_back) / 3.0)
            values.append(float(max(1, min(100, round(base + wave + bump)))))
        top = max(values)
        values = [round(v / top * 100) if top > 100 else v for v in values]
        store.save_macro(
            "google-trends", name, pd.DataFrame({"value": values}, index=days), _stamp(now)
        )


DEMO_DESK = (
    ("portfolio_chart", 8), ("coming_up", 4), ("glance", 12), ("changes", 7), ("context", 5),
    ("side_by_side", 12), ("watchlist", 12), ("reddit_board", 7), ("x_feed", 5),
    ("search_interest", 6), ("trending", 6), ("status", 6), ("setup_hint", 6),
)  # fmt: skip
POSTS = (  # invented accounts and words: (author, hours ago, text)
    ("marketmaven", 2, "Robotics names are getting all the attention today. $ACMEX gapped down on "
     "guidance and the Reddit crowd is loud. Watching the 8-K, not the chatter."),
    ("chartchad", 5, "$MOONX volume looks wild for a miner this size. Not touching it until it "
     "closes above last week's high."),
    ("quietquant", 9, "Reminder: mention counts are not buying. $ACMEX and $HOOLI both trended, "
     "only one of them moved on filings."),
    ("marketmaven", 26, "Cloud names quiet. $HOOLI results due in a couple of weeks, estimates "
     "look stale."),
    ("chartchad", 30, "Rates steady, curve still not inverted. Nothing to do. $DEMOX flat."),
)  # fmt: skip
TRENDING = {  # invented: (symbol, name), in rank order
    "coingecko": (("MOON", "MoonCoin"), ("HODL", "HodlToken"), ("GECKO", "Gecko Finance"),
                  ("PEPEX", "PepeX"), ("NODE", "Nodely")),
}  # fmt: skip


def _social(store: Store, now: datetime) -> None:
    """Invented posts of invented accounts, and two invented trending lists."""
    from .connectors.attention import AttentionRow, Snapshot
    from .connectors.social import Post, cashtags

    posts = []
    for n, (author, hours, text) in enumerate(POSTS):
        when = now - timedelta(hours=hours)
        posts.append(
            Post("x", str(1000000000000000 + n), author, text, when,
                 f"https://x.example/{author}/status/{n}", cashtags(text))
        )  # fmt: skip
    store.save_posts(posts, _stamp(now))
    day = now.strftime("%Y-%m-%d")
    for source, rows in TRENDING.items():
        board = [AttentionRow(s, i + 1, None, name=n) for i, (s, n) in enumerate(rows)]
        store.save_attention([Snapshot(source, day, board)], _stamp(now))


DEMO_MORNING = (  # a second view to show off: the short look before the day starts
    ("glance", 12), ("changes", 8), ("coming_up", 4), ("status", 12),
)  # fmt: skip
BOARD = (  # invented: (symbol, name, mentions, yesterday's mentions, rank, yesterday's rank, mood)
    ("MOONX", "Moonshot Mining", 1480, 1010, 1, 1, 0.62),
    ("ACMEX", "Acme Robotics", 640, 210, 2, 6, 0.38),
    ("WAYNX", "Wayne Industries", 410, 380, 3, 2, 0.58),
    ("BAGHX", "Bagholder Brands", 322, 290, 4, 3, 0.45),
    ("HOOLI", "Hooli Cloud", 205, 240, 5, 4, 0.5),
    ("YOLOX", "Yolo Energy", 188, None, 6, None, 0.7),
    ("UMBRX", "Umbrella Biotech", 120, 118, 7, 7, 0.55),
    ("TENDX", "Tendie Foods", 96, 140, 8, 5, 0.42),
)


def _attention(store: Store, now: datetime) -> None:
    """Invented chatter: today's board from two sources, and a week of the board's history."""
    from .connectors.attention import AttentionRow, Snapshot

    day = now.strftime("%Y-%m-%d")
    rows = [
        AttentionRow(s, rk, m, None, mood, rkp, mp, name) for s, name, m, mp, rk, rkp, mood in BOARD
    ]
    snaps = [Snapshot("apewisdom", day, [AttentionRow(r.symbol, r.rank, r.mentions, None, None,
                                                       r.rank_prev, r.mentions_prev, r.name)
                                         for r in rows])]  # fmt: skip
    for back in range(7, 0, -1):
        d = (now - timedelta(days=back)).strftime("%Y-%m-%d")
        scale = 0.55 + 0.45 * (7 - back) / 7
        past = [
            AttentionRow(s, rk, round(m * scale), None, mood)
            for s, _n, m, _mp, rk, _rkp, mood in BOARD
        ]
        snaps.append(Snapshot("reddit-board", d, past, "An invented day on an invented board"))
    snaps.append(
        Snapshot("reddit-board", day, rows, "Retail piles into robots and miners (invented)", 0.52)
    )
    for snap in snaps:
        store.save_attention([snap], _stamp(now))


def build(path: Path, now: datetime | None = None) -> dict[str, int]:
    """Create the demo folder with its profile and store. Returns what was put in."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    prepare_dir(path)
    (path / "config.toml").write_text(CONFIG, encoding="utf-8")
    (path / "desk.json").write_text(  # the standard desk, plus the chatter board to show it off
        json.dumps(
            {
                "version": 3,
                "widgets": [{"id": i, "span": s} for i, s in DEMO_DESK],
                "views": {"overview": {"Morning": [{"id": i, "span": s} for i, s in DEMO_MORNING]}},
                "active": {"overview": "Main"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    store = Store(path / "store.sqlite")
    try:
        _prices(store, now)
        _filings_news_insiders(store, now)
        _industry_news(store, now)
        _scan(store, now)
        demo_ideas.fill(store, now, _stamp(now))
        demo_voices.fill(store, now, _stamp(now))
        _macro(store, now)
        _calendar(store, now)
        _attention(store, now)
        _trends(store, now)
        _social(store, now)
        run = store.start_run("prices,news,filings", now=_stamp(now))
        for sym in (*STOCKS, BENCH[0]):
            store.log_item(run, "prices", "alphavantage", sym, "ok", "demo data", 300)
        store.log_item(run, "news", "alphavantage", "HOOLI", "failed", "HTTP 429 (daily limit)")
        store.finish_run(run, now=_stamp(now))
        prof = profile_mod.parse(CONFIG)
        journal.write_thesis(
            store, "ACMEX", "Warehouse robots are a multi-year story; orders recover in the second "
            "half. Hold while insiders do not sell and guidance holds.", 82.5,
            (now + timedelta(days=45)).strftime("%Y-%m-%d"),
            ["below:75", "loss:20", "insider-sales:2", "filing:8-K"], now - timedelta(days=45),
        )  # fmt: skip
        for what in commands.STUDY_KINDS:  # a user looking at the studies: the ledger gets entries
            commands.study_text(store, prof, "ACMEX", what, now)
        for ago, author, guess, words in GUESSES:
            hypotheses.add(store, prof, guess, words, author, now - timedelta(days=ago))
        demo_outlook.fill(store, prof, now)
        return store.info()
    finally:
        store.close()
