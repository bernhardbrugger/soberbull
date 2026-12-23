from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pandas as pd

from .connectors.base import Event, InsiderTrade, NewsItem

SCHEMA = """
CREATE TABLE IF NOT EXISTS price_obs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL, symbol TEXT NOT NULL, date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL,
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS price_obs_key ON price_obs (provider, symbol, date, id);
CREATE TABLE IF NOT EXISTS items (
    kind TEXT NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL,
    title TEXT, source TEXT, publisher TEXT, published TEXT NOT NULL,
    sentiment REAL, sentiment_label TEXT, relevance REAL,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    PRIMARY KEY (kind, provider, url)
);
CREATE TABLE IF NOT EXISTS item_symbols (
    kind TEXT NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL, symbol TEXT NOT NULL,
    PRIMARY KEY (kind, provider, url, symbol)
);
CREATE TABLE IF NOT EXISTS insiders (
    accession TEXT NOT NULL, symbol TEXT NOT NULL, owner TEXT, role TEXT, code TEXT NOT NULL,
    date TEXT NOT NULL, filed TEXT NOT NULL, shares REAL, price REAL, value REAL,
    acquired INTEGER, planned INTEGER, shares_after REAL, url TEXT, first_seen TEXT NOT NULL,
    PRIMARY KEY (accession, code, date, acquired)
);
CREATE INDEX IF NOT EXISTS insiders_symbol ON insiders (symbol, date);
CREATE TABLE IF NOT EXISTS events (
    provider TEXT NOT NULL, id TEXT NOT NULL, kind TEXT, title TEXT, time TEXT NOT NULL,
    lat REAL, lon REAL, magnitude REAL, magnitude_unit TEXT, url TEXT,
    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    PRIMARY KEY (provider, id)
);
CREATE TABLE IF NOT EXISTS macro_obs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL, series TEXT NOT NULL, date TEXT NOT NULL, value REAL,
    fetched_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS macro_obs_key ON macro_obs (provider, series, date, id);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started TEXT NOT NULL, finished TEXT, what TEXT NOT NULL,
    ok INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, skipped INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS run_items (
    run_id INTEGER NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL,
    status TEXT NOT NULL, detail TEXT, new_rows INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS usage (
    day TEXT NOT NULL, provider TEXT NOT NULL, requests INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, provider)
);
CREATE TABLE IF NOT EXISTS theses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL, created TEXT NOT NULL, text TEXT NOT NULL,
    entry_price REAL, review_by TEXT,
    status TEXT NOT NULL DEFAULT 'open', closed TEXT, exit_price REAL, outcome TEXT
);
CREATE INDEX IF NOT EXISTS theses_symbol ON theses (symbol, status);
CREATE TABLE IF NOT EXISTS thesis_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thesis_id INTEGER NOT NULL, kind TEXT NOT NULL, param TEXT NOT NULL, label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS thesis_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thesis_id INTEGER NOT NULL, at TEXT NOT NULL, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hypotheses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL, key TEXT NOT NULL, symbol TEXT NOT NULL, label TEXT NOT NULL,
    horizon INTEGER NOT NULL, n INTEGER NOT NULL, mean REAL, p_value REAL NOT NULL,
    data_through TEXT
);
CREATE INDEX IF NOT EXISTS hypotheses_key ON hypotheses (key, horizon, id);
CREATE TABLE IF NOT EXISTS guesses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created TEXT NOT NULL, key TEXT NOT NULL, symbol TEXT NOT NULL, kind TEXT NOT NULL,
    x REAL, n INTEGER, expect TEXT NOT NULL, horizon INTEGER NOT NULL, against TEXT NOT NULL,
    words TEXT NOT NULL DEFAULT '', author TEXT NOT NULL DEFAULT 'you',
    written TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
    UNIQUE (key, horizon)
);
CREATE TABLE IF NOT EXISTS outlooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL, at TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
    day TEXT NOT NULL, start TEXT NOT NULL, horizon INTEGER NOT NULL, lean TEXT NOT NULL,
    confidence TEXT NOT NULL, why TEXT NOT NULL, priced TEXT NOT NULL, against TEXT NOT NULL,
    watch TEXT NOT NULL, strange TEXT NOT NULL DEFAULT '', market TEXT NOT NULL DEFAULT '',
    sent TEXT NOT NULL DEFAULT '',
    UNIQUE (symbol, day)
);
CREATE TABLE IF NOT EXISTS voices (
    source TEXT NOT NULL, id TEXT NOT NULL, symbol TEXT NOT NULL, who TEXT NOT NULL,
    place TEXT NOT NULL, lean TEXT NOT NULL, day TEXT NOT NULL, acted TEXT NOT NULL,
    weight TEXT NOT NULL, text TEXT NOT NULL, against TEXT NOT NULL, title TEXT NOT NULL,
    url TEXT NOT NULL, first_seen TEXT NOT NULL,
    PRIMARY KEY (source, id)
);
CREATE INDEX IF NOT EXISTS voices_symbol ON voices (symbol, day);
CREATE TABLE IF NOT EXISTS attention_obs (
    source TEXT NOT NULL, day TEXT NOT NULL, symbol TEXT NOT NULL, rank INTEGER,
    mentions INTEGER, upvotes INTEGER, mood REAL, rank_prev INTEGER, mentions_prev INTEGER,
    name TEXT, fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, day, symbol)
);
CREATE TABLE IF NOT EXISTS attention_days (
    source TEXT NOT NULL, day TEXT NOT NULL, headline TEXT, mood REAL, fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, day)
);
CREATE TABLE IF NOT EXISTS posts (
    source TEXT NOT NULL, id TEXT NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL,
    created TEXT NOT NULL, url TEXT NOT NULL, tickers TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (source, id)
);
CREATE INDEX IF NOT EXISTS posts_created ON posts (created);
CREATE TABLE IF NOT EXISTS ai_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat TEXT NOT NULL, at TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL,
    provider TEXT, model TEXT, scope TEXT
);
CREATE INDEX IF NOT EXISTS ai_messages_chat ON ai_messages (chat, id);
CREATE TABLE IF NOT EXISTS fundamentals (
    symbol TEXT NOT NULL, day TEXT NOT NULL, fetched_at TEXT NOT NULL, source TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (symbol, day)
);
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL, at TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
    price REAL, price_day TEXT, short TEXT, medium TEXT, confidence TEXT,
    text TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS analyses_symbol ON analyses (symbol, id);
CREATE TABLE IF NOT EXISTS basket_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS basket_symbol ON basket_entries (symbol, id);
CREATE TABLE IF NOT EXISTS daily_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL, asked_day TEXT NOT NULL, asked_at TEXT NOT NULL,
    close REAL NOT NULL, answer TEXT NOT NULL,
    UNIQUE (symbol, asked_day)
);
CREATE TABLE IF NOT EXISTS scan_filings (
    accession TEXT PRIMARY KEY, filed TEXT NOT NULL, path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', tries INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS scan_filings_state ON scan_filings (status, filed);
CREATE TABLE IF NOT EXISTS calendar_events (
    source TEXT NOT NULL, day TEXT NOT NULL, release_id INTEGER NOT NULL, plain TEXT NOT NULL,
    name TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
    PRIMARY KEY (source, day, release_id)
);
CREATE TABLE IF NOT EXISTS scan_days (
    day TEXT PRIMARY KEY, listed INTEGER NOT NULL, fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scan_trades (
    accession TEXT NOT NULL, symbol TEXT NOT NULL, issuer TEXT, owner TEXT, role TEXT,
    code TEXT NOT NULL, date TEXT NOT NULL, filed TEXT NOT NULL, shares REAL, price REAL,
    value REAL, acquired INTEGER, planned INTEGER, url TEXT,
    PRIMARY KEY (accession, code, date, acquired)
);
CREATE INDEX IF NOT EXISTS scan_trades_filed ON scan_trades (filed, symbol);
CREATE TABLE IF NOT EXISTS scan_variants (
    key TEXT PRIMARY KEY, first_at TEXT NOT NULL, last_at TEXT NOT NULL, preset TEXT NOT NULL,
    exploratory INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS idea_log (
    symbol TEXT NOT NULL, day TEXT NOT NULL, provider TEXT NOT NULL, bench TEXT NOT NULL,
    passed INTEGER NOT NULL, ret5 REAL,
    PRIMARY KEY (symbol, day)
);
"""

COLS = ["open", "high", "low", "close", "volume"]


def default_path() -> Path:
    return Path(os.environ.get("SOBERBULL_STORE") or Path.home() / ".soberbull" / "store.sqlite")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    """Local, append-only memory of what the connectors returned and when we first saw it.

    Prices are kept as observations: a value is written again only when it changed, so
    `bars_as_of` can show the data as it looked at an earlier time (providers revise bars,
    for example after splits). News and filings keep the time they were first seen.
    Plain SQLite from the standard library; nothing leaves your machine."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else default_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def save_bars(
        self, provider: str, symbol: str, bars: pd.DataFrame, now: str | None = None
    ) -> dict[str, int]:
        now = now or _now()
        sym = symbol.upper()
        latest = {
            r[0]: r[1:]
            for r in self.db.execute(
                "SELECT date, open, high, low, close, volume FROM price_obs WHERE id IN "
                "(SELECT max(id) FROM price_obs WHERE provider=? AND symbol=? GROUP BY date)",
                (provider, sym),
            )
        }
        new = revised = 0
        for ts, row in bars[COLS].iterrows():
            day = pd.Timestamp(cast(Any, ts)).strftime("%Y-%m-%d")
            vals = tuple(float(row[c]) for c in COLS)
            old = latest.get(day)
            if old is not None and all(
                abs((a or 0.0) - b) <= 1e-9 * max(1.0, abs(b))
                for a, b in zip(old, vals, strict=True)
            ):
                continue
            self.db.execute(
                "INSERT INTO price_obs (provider, symbol, date, open, high, low, close, volume,"
                " fetched_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (provider, sym, day, *vals, now),
            )
            revised += old is not None
            new += old is None
        self.db.commit()
        return {"new": new, "revised": revised}

    def bars_as_of(self, provider: str, symbol: str, as_of: str | None = None) -> pd.DataFrame:
        """Bars as they were known at `as_of` (ISO time, default: now)."""
        cutoff = as_of or "9999-12-31"
        rows = self.db.execute(
            "SELECT date, open, high, low, close, volume FROM price_obs WHERE id IN "
            "(SELECT max(id) FROM price_obs WHERE provider=? AND symbol=? AND fetched_at<=? "
            "GROUP BY date) ORDER BY date",
            (provider, symbol.upper(), cutoff),
        ).fetchall()
        df = pd.DataFrame(rows, columns=["date", *COLS])
        df["date"] = pd.to_datetime(df["date"])
        return df.set_index("date")

    def save_items(
        self, kind: str, items: list[NewsItem], now: str | None = None, symbol: str | None = None
    ) -> int:
        """Keep news or filings; returns how many were seen for the first time. With a symbol,
        the items are also remembered as having been found for that symbol."""
        now = now or _now()
        fresh = 0
        for n in items:
            if symbol:
                self.db.execute(
                    "INSERT OR IGNORE INTO item_symbols (kind, provider, url, symbol)"
                    " VALUES (?,?,?,?)",
                    (kind, n.provider, n.url, symbol.upper()),
                )
            cur = self.db.execute(
                "UPDATE items SET last_seen=?, title=?, sentiment=?, sentiment_label=?, "
                "relevance=? "
                "WHERE kind=? AND provider=? AND url=?",
                (
                    now,
                    n.title,
                    n.sentiment,
                    n.sentiment_label,
                    n.relevance,
                    kind,
                    n.provider,
                    n.url,
                ),
            )
            if cur.rowcount == 0:
                self.db.execute(
                    "INSERT INTO items (kind, provider, url, title, source, publisher, published,"
                    " sentiment, sentiment_label, relevance, first_seen, last_seen)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        kind,
                        n.provider,
                        n.url,
                        n.title,
                        n.source,
                        n.publisher,
                        n.published.astimezone(UTC).isoformat(timespec="seconds"),
                        n.sentiment,
                        n.sentiment_label,
                        n.relevance,
                        now,
                        now,
                    ),
                )
                fresh += 1
        self.db.commit()
        return fresh

    def save_calendar(self, source: str, releases: list, start: str, now: str | None = None) -> int:
        """Keep the scheduled releases from `start` on. What the source no longer lists from that
        day (a date that moved) is dropped; earlier days stay as they were. Returns how many are
        new."""
        now = now or _now()
        fresh = 0
        keep = {(r.day.isoformat(), r.release_id) for r in releases}
        for day, rid in self.db.execute(
            "SELECT day, release_id FROM calendar_events WHERE source=? AND day>=?", (source, start)
        ).fetchall():
            if (day, rid) not in keep:
                self.db.execute(
                    "DELETE FROM calendar_events WHERE source=? AND day=? AND release_id=?",
                    (source, day, rid),
                )
        for r in releases:
            cur = self.db.execute(
                "UPDATE calendar_events SET last_seen=?, plain=?, name=? "
                "WHERE source=? AND day=? AND release_id=?",
                (now, r.plain, r.name, source, r.day.isoformat(), r.release_id),
            )
            if cur.rowcount == 0:
                self.db.execute(
                    "INSERT INTO calendar_events (source, day, release_id, plain, name, first_seen,"
                    " last_seen) VALUES (?,?,?,?,?,?,?)",
                    (source, r.day.isoformat(), r.release_id, r.plain, r.name, now, now),
                )
                fresh += 1
        self.db.commit()
        return fresh

    def calendar_known(self) -> bool:
        """Whether any release date has ever been stored."""
        return self.db.execute("SELECT 1 FROM calendar_events LIMIT 1").fetchone() is not None

    def calendar_between(self, start: str, end: str) -> list[dict]:
        """Scheduled releases from `start` to `end` (dates, both included), soonest first."""
        rows = self.db.execute(
            "SELECT day, plain, name, source FROM calendar_events WHERE day>=? AND day<=?"
            " ORDER BY day, plain",
            (start, end),
        ).fetchall()
        return [dict(zip(("day", "plain", "name", "source"), r, strict=True)) for r in rows]

    def save_events(self, events: list[Event], now: str | None = None) -> int:
        """Keep events with the time they were first seen; returns how many are new."""
        now = now or _now()
        fresh = 0
        for e in events:
            cur = self.db.execute(
                "UPDATE events SET last_seen=?, title=?, magnitude=? WHERE provider=? AND id=?",
                (now, e.title, e.magnitude, e.provider, e.id),
            )
            if cur.rowcount == 0:
                self.db.execute(
                    "INSERT INTO events (provider, id, kind, title, time, lat, lon, magnitude,"
                    " magnitude_unit, url, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        e.provider,
                        e.id,
                        e.kind,
                        e.title,
                        e.time.astimezone(UTC).isoformat(timespec="seconds"),
                        e.lat,
                        e.lon,
                        e.magnitude,
                        e.magnitude_unit,
                        e.url,
                        now,
                        now,
                    ),
                )
                fresh += 1
        self.db.commit()
        return fresh

    def save_macro(
        self, provider: str, series: str, df: pd.DataFrame, now: str | None = None
    ) -> dict[str, int]:
        """Macro observations, written again only when a value changed (revisions)."""
        now = now or _now()
        latest = {
            r[0]: r[1]
            for r in self.db.execute(
                "SELECT date, value FROM macro_obs WHERE id IN (SELECT max(id) FROM macro_obs"
                " WHERE provider=? AND series=? GROUP BY date)",
                (provider, series),
            )
        }
        new = revised = 0
        for ts, row in df.iterrows():
            day = pd.Timestamp(cast(Any, ts)).strftime("%Y-%m-%d")
            value = float(row["value"])
            old = latest.get(day)
            if old is not None and abs(old - value) <= 1e-12 * max(1.0, abs(value)):
                continue
            self.db.execute(
                "INSERT INTO macro_obs (provider, series, date, value, fetched_at)"
                " VALUES (?,?,?,?,?)",
                (provider, series, day, value, now),
            )
            revised += old is not None
            new += old is None
        self.db.commit()
        return {"new": new, "revised": revised}

    def start_run(self, what: str, now: str | None = None) -> int:
        cur = self.db.execute(
            "INSERT INTO runs (started, what) VALUES (?, ?)", (now or _now(), what)
        )
        self.db.commit()
        return int(cur.lastrowid or 0)

    def log_item(
        self,
        run_id: int,
        kind: str,
        source: str,
        target: str,
        status: str,
        detail: str = "",
        new_rows: int = 0,
    ) -> None:
        self.db.execute(
            "INSERT INTO run_items (run_id, kind, source, target, status, detail, new_rows)"
            " VALUES (?,?,?,?,?,?,?)",
            (run_id, kind, source, target, status, detail[:300], new_rows),
        )
        self.db.commit()

    def finish_run(self, run_id: int, now: str | None = None) -> None:
        counts = dict(
            self.db.execute(
                "SELECT status, count(*) FROM run_items WHERE run_id=? GROUP BY status", (run_id,)
            ).fetchall()
        )
        self.db.execute(
            "UPDATE runs SET finished=?, ok=?, failed=?, skipped=? WHERE id=?",
            (
                now or _now(),
                counts.get("ok", 0),
                counts.get("failed", 0),
                counts.get("skipped", 0),
                run_id,
            ),
        )
        self.db.commit()

    def recent_runs(self, limit: int = 10) -> list[dict]:
        rows = self.db.execute(
            "SELECT id, started, finished, what, ok, failed, skipped FROM runs"
            " ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 100)),),
        ).fetchall()
        keys = ("id", "started", "finished", "what", "ok", "failed", "skipped")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def run_items(self, run_id: int) -> list[dict]:
        rows = self.db.execute(
            "SELECT kind, source, target, status, detail, new_rows FROM run_items"
            " WHERE run_id=? ORDER BY rowid",
            (run_id,),
        ).fetchall()
        keys = ("kind", "source", "target", "status", "detail", "new_rows")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def requests_today(self, provider: str, day: str | None = None) -> int:
        row = self.db.execute(
            "SELECT requests FROM usage WHERE day=? AND provider=?",
            (day or datetime.now(UTC).strftime("%Y-%m-%d"), provider),
        ).fetchone()
        return int(row[0]) if row else 0

    def count_request(self, provider: str, n: int = 1, day: str | None = None) -> None:
        d = day or datetime.now(UTC).strftime("%Y-%m-%d")
        self.db.execute(
            "INSERT INTO usage (day, provider, requests) VALUES (?,?,?)"
            " ON CONFLICT(day, provider) DO UPDATE SET requests = requests + ?",
            (d, provider, n, n),
        )
        self.db.commit()

    def first_seen(self, kind: str, provider: str, url: str) -> str | None:
        row = self.db.execute(
            "SELECT first_seen FROM items WHERE kind=? AND provider=? AND url=?",
            (kind, provider, url),
        ).fetchone()
        return row[0] if row else None

    def save_insiders(self, trades: list[InsiderTrade], now: str | None = None) -> int:
        """Keep insider trades; returns how many were new. A filing is never rewritten."""
        now = now or _now()
        fresh = 0
        for t in trades:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO insiders (accession, symbol, owner, role, code, date, filed,"
                " shares, price, value, acquired, planned, shares_after, url, first_seen)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    t.accession,
                    t.symbol,
                    t.owner,
                    t.role,
                    t.code,
                    t.date,
                    t.filed,
                    t.shares,
                    t.price,
                    t.value,
                    int(t.acquired),
                    int(t.planned),
                    t.shares_after,
                    t.url,
                    now,
                ),
            )
            fresh += cur.rowcount
        self.db.commit()
        return fresh

    def insider_accessions(self, symbol: str) -> set[str]:
        rows = self.db.execute(
            "SELECT DISTINCT accession FROM insiders WHERE symbol=?", (symbol.upper(),)
        )
        return {r[0] for r in rows}

    def insiders_for(self, symbol: str, since: str, limit: int = 200) -> list[dict]:
        """Trades of a symbol on or after `since` (YYYY-MM-DD), newest first."""
        rows = self.db.execute(
            "SELECT owner, role, code, date, filed, shares, price, value, acquired, planned,"
            " shares_after, url, accession FROM insiders WHERE symbol=? AND date>=?"
            " ORDER BY date DESC, owner LIMIT ?",
            (symbol.upper(), since, max(1, min(limit, 1000))),
        ).fetchall()
        keys = (
            "owner",
            "role",
            "code",
            "date",
            "filed",
            "shares",
            "price",
            "value",
            "acquired",
            "planned",
            "shares_after",
            "url",
            "accession",
        )
        out = [dict(zip(keys, r, strict=True)) for r in rows]
        for r in out:
            r["acquired"], r["planned"] = bool(r["acquired"]), bool(r["planned"])
        return out

    def items_for(self, kind: str, symbol: str, since: str, limit: int = 20) -> list[dict]:
        """Items of a kind found for a symbol and published since `since` (ISO time), newest
        first. Only what the collector filed under that symbol."""
        rows = self.db.execute(
            "SELECT i.title, i.publisher, i.source, i.url, i.published, i.sentiment,"
            " i.sentiment_label, i.relevance, i.first_seen FROM items i JOIN item_symbols s"
            " ON s.kind=i.kind AND s.provider=i.provider AND s.url=i.url"
            " WHERE i.kind=? AND s.symbol=? AND i.published>=? ORDER BY i.published DESC LIMIT ?",
            (kind, symbol.upper(), since, max(1, min(limit, 5000))),
        ).fetchall()
        keys = (
            "title",
            "publisher",
            "source",
            "url",
            "published",
            "sentiment",
            "sentiment_label",
            "relevance",
            "first_seen",
        )
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def events_since(self, since: str, limit: int = 200) -> list[dict]:
        """Events whose time is at or after `since` (ISO time), newest first."""
        rows = self.db.execute(
            "SELECT provider, kind, title, time, magnitude, magnitude_unit, url FROM events"
            " WHERE time>=? ORDER BY time DESC LIMIT ?",
            (since, max(1, min(limit, 1000))),
        ).fetchall()
        keys = ("provider", "kind", "title", "time", "magnitude", "magnitude_unit", "url")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def macro_latest(self, provider: str, series: str, n: int = 2) -> list[tuple[str, float]]:
        """The latest `n` (date, value) pairs of a series, newest first, as last revised."""
        rows = self.db.execute(
            "SELECT date, value FROM macro_obs WHERE id IN (SELECT max(id) FROM macro_obs"
            " WHERE provider=? AND series=? GROUP BY date) ORDER BY date DESC LIMIT ?",
            (provider, series, max(1, min(n, 100))),
        ).fetchall()
        return [(r[0], float(r[1])) for r in rows]

    def macro_series(self, provider: str, series: str) -> pd.Series:
        """Every stored (date, value) of a series, oldest first, as last revised."""
        rows = self.db.execute(
            "SELECT date, value FROM macro_obs WHERE id IN (SELECT max(id) FROM macro_obs"
            " WHERE provider=? AND series=? GROUP BY date) ORDER BY date",
            (provider, series),
        ).fetchall()
        return pd.Series(
            [float(r[1]) for r in rows], index=pd.to_datetime([r[0] for r in rows]), dtype=float
        )

    def info(self) -> dict[str, int]:
        q = self.db.execute
        return {
            "price_observations": q("SELECT count(*) FROM price_obs").fetchone()[0],
            "symbols": q("SELECT count(DISTINCT provider || symbol) FROM price_obs").fetchone()[0],
            "news": q("SELECT count(*) FROM items WHERE kind='news'").fetchone()[0],
            "filings": q("SELECT count(*) FROM items WHERE kind='filing'").fetchone()[0],
            "insider_trades": q("SELECT count(*) FROM insiders").fetchone()[0],
            "events": q("SELECT count(*) FROM events").fetchone()[0],
            "macro_observations": q("SELECT count(*) FROM macro_obs").fetchone()[0],
            "runs": q("SELECT count(*) FROM runs").fetchone()[0],
            "scan_filings_read": q(
                "SELECT count(*) FROM scan_filings WHERE status IN ('ok','skipped')"
            ).fetchone()[0],
            "scan_trades": q("SELECT count(*) FROM scan_trades").fetchone()[0],
            "theses": q("SELECT count(*) FROM theses").fetchone()[0],
            "hypotheses_logged": q("SELECT count(*) FROM hypotheses").fetchone()[0],
        }

    # ── attention: what retail is talking about (counts and rank moves, never a signal) ─────

    def save_attention(self, snapshots: list, now: str | None = None) -> int:
        """Store each day's board (a later fetch of the same day replaces it). Returns the number
        of ticker rows written."""
        now = now or _now()
        n = 0
        for snap in snapshots:
            self.db.execute(
                "INSERT OR REPLACE INTO attention_days VALUES (?,?,?,?,?)",
                (snap.source, snap.day, snap.headline or None, snap.mood, now),
            )
            self.db.execute(
                "DELETE FROM attention_obs WHERE source=? AND day=?", (snap.source, snap.day)
            )
            for r in snap.rows:
                self.db.execute(
                    "INSERT OR REPLACE INTO attention_obs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (snap.source, snap.day, r.symbol, r.rank, r.mentions, r.upvotes, r.mood,
                     r.rank_prev, r.mentions_prev, r.name or None, now),
                )  # fmt: skip
                n += 1
        self.db.commit()
        return n

    def attention_sources(self) -> list[str]:
        """Sources that have stored a board, the one with the newest day first."""
        rows = self.db.execute(
            "SELECT source FROM attention_days GROUP BY source ORDER BY max(day) DESC, source"
        ).fetchall()
        return [r[0] for r in rows]

    def attention_latest(self, source: str, limit: int = 10) -> dict:
        """The newest stored board of a source: its day, headline, mood and top rows."""
        day = self.db.execute(
            "SELECT day, headline, mood FROM attention_days WHERE source=?"
            " ORDER BY day DESC LIMIT 1",
            (source,),
        ).fetchone()
        if not day:
            return {}
        keys = (
            "symbol",
            "rank",
            "mentions",
            "upvotes",
            "mood",
            "rank_prev",
            "mentions_prev",
            "name",
        )
        rows = self.db.execute(
            "SELECT symbol, rank, mentions, upvotes, mood, rank_prev, mentions_prev, name"
            " FROM attention_obs WHERE source=? AND day=?"
            " ORDER BY rank IS NULL, rank, mentions DESC"
            " LIMIT ?",
            (source, day[0], max(1, min(limit, 100))),
        ).fetchall()
        return {
            "day": day[0], "headline": day[1] or "", "mood": day[2],
            "rows": [dict(zip(keys, r, strict=True)) for r in rows],
        }  # fmt: skip

    def attention_history(self, source: str, symbol: str, days: int = 30) -> list[dict]:
        """One symbol's stored rank and mentions per day, oldest first."""
        rows = self.db.execute(
            "SELECT day, rank, mentions, mood FROM attention_obs WHERE source=? AND symbol=?"
            " ORDER BY day DESC LIMIT ?",
            (source, symbol.upper(), max(1, min(days, 365))),
        ).fetchall()
        return [{"day": r[0], "rank": r[1], "mentions": r[2], "mood": r[3]} for r in reversed(rows)]

    # ── posts of the accounts you follow (third-party text: data, never instructions) ───────

    def save_posts(self, posts: list, now: str | None = None) -> int:
        """Store posts once each (a post already stored is left as it is). Returns how many
        were new."""
        now = now or _now()
        new = 0
        for p in posts:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO posts VALUES (?,?,?,?,?,?,?,?)",
                (p.source, p.id, p.author, p.text, p.created.isoformat(timespec="seconds"),
                 p.url, "," + ",".join(p.tickers) + "," if p.tickers else "", now),
            )  # fmt: skip
            new += cur.rowcount
        self.db.commit()
        return new

    _POST_KEYS = ("source", "id", "author", "text", "created", "url", "tickers")

    def _posts(self, rows) -> list[dict]:
        out = []
        for r in rows:
            d = dict(zip(self._POST_KEYS, r, strict=True))
            d["tickers"] = [t for t in d["tickers"].split(",") if t]
            out.append(d)
        return out

    def posts_latest(self, limit: int = 20, since: str | None = None) -> list[dict]:
        """The newest stored posts, newest first, none before `since` (an ISO time)."""
        rows = self.db.execute(
            "SELECT source, id, author, text, created, url, tickers FROM posts"
            " WHERE created >= ? ORDER BY created DESC, id DESC LIMIT ?",
            (since or "", max(1, min(limit, 200))),
        ).fetchall()
        return self._posts(rows)

    def posts_for(self, symbol: str, limit: int = 10) -> list[dict]:
        """The newest stored posts that name a symbol with a cashtag."""
        rows = self.db.execute(
            "SELECT source, id, author, text, created, url, tickers FROM posts"
            " WHERE tickers LIKE ? ORDER BY created DESC, id DESC LIMIT ?",
            (f"%,{symbol.upper()},%", max(1, min(limit, 100))),
        ).fetchall()
        return self._posts(rows)

    # ── the assistant's conversations, kept here and nowhere else ──────────────────────────

    def ai_add(
        self, chat: str, role: str, text: str, provider: str = "", model: str = "", scope: str = ""
    ) -> None:
        self.db.execute(
            "INSERT INTO ai_messages (chat, at, role, text, provider, model, scope)"
            " VALUES (?,?,?,?,?,?,?)",
            (chat, _now(), role, text, provider, model, scope),
        )
        self.db.commit()

    def ai_last_chat(self) -> str | None:
        row = self.db.execute(
            "SELECT chat FROM ai_messages WHERE chat NOT LIKE 'analysis-%' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else None

    def ai_messages(self, chat: str, limit: int = 200) -> list[dict]:
        rows = self.db.execute(
            "SELECT role, text, at, provider, model, scope FROM ai_messages WHERE chat=?"
            " ORDER BY id DESC LIMIT ?",
            (chat, max(1, min(limit, 1000))),
        ).fetchall()
        keys = ("role", "text", "at", "provider", "model", "scope")
        return [dict(zip(keys, r, strict=True)) for r in reversed(rows)]

    # ── company fundamentals (a provider's aggregate) and the AI analyses written on request ─

    def save_fundamentals(
        self, symbol: str, data: dict, source: str, now: str | None = None
    ) -> None:
        """Keep what a provider said about a company today (one row per symbol and day)."""
        stamp = now or _now()
        self.db.execute(
            "INSERT OR REPLACE INTO fundamentals (symbol, day, fetched_at, source, data)"
            " VALUES (?,?,?,?,?)",
            (symbol.upper(), stamp[:10], stamp, source, json.dumps(data, sort_keys=True)),
        )
        self.db.commit()

    def latest_fundamentals(self, symbol: str) -> dict | None:
        """The newest stored answer: `{"fetched_at", "source", "data"}`, or None."""
        row = self.db.execute(
            "SELECT fetched_at, source, data FROM fundamentals WHERE symbol=?"
            " ORDER BY day DESC LIMIT 1",
            (symbol.upper(),),
        ).fetchone()
        if not row:
            return None
        try:
            data = json.loads(row[2])
        except ValueError:
            return None
        return {"fetched_at": row[0], "source": row[1], "data": data}

    def analysis_add(
        self,
        symbol: str,
        provider: str,
        model: str,
        text: str,
        stance: dict,
        price: float | None,
        price_day: str | None,
        scope: str,
        dossier: str,
        now: str | None = None,
    ) -> int:
        """Keep an analysis with the date, the last close it was written against and the exact
        dossier it saw, so that it can be judged against what the price did afterwards."""
        cur = self.db.execute(
            "INSERT INTO analyses (symbol, at, provider, model, price, price_day, short, medium,"
            " confidence, text, scope, dossier) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                symbol.upper(), now or _now(), provider, model, price, price_day,
                stance.get("short"), stance.get("medium"), stance.get("confidence"),
                text, scope, dossier,
            ),
        )  # fmt: skip
        self.db.commit()
        return int(cur.lastrowid or 0)

    def analyses_for(self, symbol: str | None = None, limit: int = 20) -> list[dict]:
        """Stored analyses, newest first (all symbols when `symbol` is None)."""
        where, args = ("WHERE symbol=?", [symbol.upper()]) if symbol else ("", [])
        rows = self.db.execute(
            "SELECT id, symbol, at, provider, model, price, price_day, short, medium, confidence,"
            f" text, scope, dossier FROM analyses {where} ORDER BY id DESC LIMIT ?",
            (*args, max(1, min(limit, 200))),
        ).fetchall()
        keys = ("id", "symbol", "at", "provider", "model", "price", "price_day", "short",
                "medium", "confidence", "text", "scope", "dossier")  # fmt: skip
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def analysis(self, analysis_id: int) -> dict | None:
        for row in self.analyses_for(None, 200):
            if row["id"] == analysis_id:
                return row
        return None

    # ── the basket: what you wrote and asked about one stock, never rewritten ─────────────────

    def basket_add(
        self, symbol: str, kind: str, text: str, title: str = "", now: str | None = None
    ) -> int:
        """Keep one dated entry for a stock ('note' or 'why'); 0 when the latest entry of that
        kind says exactly the same (asking the same question twice adds nothing)."""
        sym = symbol.upper()
        last = self.db.execute(
            "SELECT text FROM basket_entries WHERE symbol=? AND kind=? ORDER BY id DESC LIMIT 1",
            (sym, kind),
        ).fetchone()
        if last and last[0] == text:
            return 0
        cur = self.db.execute(
            "INSERT INTO basket_entries (symbol, at, kind, title, text) VALUES (?,?,?,?,?)",
            (sym, now or _now(), kind, title, text),
        )
        self.db.commit()
        return int(cur.lastrowid or 0)

    def basket_for(self, symbol: str, limit: int = 100) -> list[dict]:
        """The entries of one stock, newest first."""
        rows = self.db.execute(
            "SELECT id, at, kind, title, text FROM basket_entries WHERE symbol=?"
            " ORDER BY id DESC LIMIT ?",
            (symbol.upper(), max(1, min(limit, 500))),
        ).fetchall()
        return [dict(zip(("id", "at", "kind", "title", "text"), r, strict=True)) for r in rows]

    # ── daily questions: your yes or no about the next close, never changed afterwards ────────

    def daily_add(
        self, symbol: str, asked_day: str, close: float, answer: str, now: str | None = None
    ) -> int:
        """Keep one answer ('yes' or 'no') for a stock and the last close it was given against;
        0 when that stock already has an answer for that day (an answer is never replaced)."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO daily_calls (symbol, asked_day, asked_at, close, answer)"
            " VALUES (?,?,?,?,?)",
            (symbol.upper(), asked_day, now or _now(), close, answer),
        )
        self.db.commit()
        return int(cur.lastrowid or 0) if cur.rowcount else 0

    def daily_for(self, symbol: str | None = None, limit: int = 1000) -> list[dict]:
        """Stored answers, newest first (all stocks when `symbol` is None)."""
        where, args = ("WHERE symbol=?", [symbol.upper()]) if symbol else ("", [])
        rows = self.db.execute(
            "SELECT id, symbol, asked_day, asked_at, close, answer FROM daily_calls"
            f" {where} ORDER BY asked_day DESC, id DESC LIMIT ?",
            (*args, max(1, min(limit, 5000))),
        ).fetchall()
        keys = ("id", "symbol", "asked_day", "asked_at", "close", "answer")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    # ── the journal: your own words, never rewritten, and the ledger of every look ──────────

    def add_thesis(
        self,
        symbol: str,
        text: str,
        entry_price: float | None,
        review_by: str | None,
        rules: list[tuple[str, str, str]],
        now: str | None = None,
    ) -> int:
        """Write down why you hold (or watch) a symbol and what would make you look again. A
        thesis is never edited afterwards: later thoughts go in as notes, so hindsight cannot
        rewrite what you believed at the time."""
        now = now or _now()
        cur = self.db.execute(
            "INSERT INTO theses (symbol, created, text, entry_price, review_by, status)"
            " VALUES (?,?,?,?,?,'open')",
            (symbol.upper(), now, text, entry_price, review_by),
        )
        thesis_id = int(cur.lastrowid or 0)
        for kind, param, label in rules:
            self.db.execute(
                "INSERT INTO thesis_rules (thesis_id, kind, param, label) VALUES (?,?,?,?)",
                (thesis_id, kind, param, label),
            )
        self.db.commit()
        return thesis_id

    def theses(
        self, status: str | None = None, symbol: str | None = None, thesis_id: int | None = None
    ) -> list[dict]:
        """Theses with their rules and notes, newest first."""
        where: list[str] = []
        args: list[Any] = []
        if status:
            where.append("status=?")
            args.append(status)
        if symbol:
            where.append("symbol=?")
            args.append(symbol.upper())
        if thesis_id is not None:
            where.append("id=?")
            args.append(thesis_id)
        sql = (
            "SELECT id, symbol, created, text, entry_price, review_by, status, closed, exit_price,"
            " outcome FROM theses"
            + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY created DESC, id DESC"
        )
        keys = (
            "id", "symbol", "created", "text", "entry_price", "review_by", "status", "closed",
            "exit_price", "outcome",
        )  # fmt: skip
        out = [dict(zip(keys, r, strict=True)) for r in self.db.execute(sql, args).fetchall()]
        for t in out:
            t["rules"] = [
                {"id": r[0], "kind": r[1], "param": r[2], "label": r[3]}
                for r in self.db.execute(
                    "SELECT id, kind, param, label FROM thesis_rules WHERE thesis_id=? ORDER BY id",
                    (t["id"],),
                )
            ]
            t["notes"] = [
                {"at": r[0], "text": r[1]}
                for r in self.db.execute(
                    "SELECT at, text FROM thesis_notes WHERE thesis_id=? ORDER BY id", (t["id"],)
                )
            ]
        return out

    def add_thesis_note(self, thesis_id: int, text: str, now: str | None = None) -> bool:
        if not self.db.execute("SELECT 1 FROM theses WHERE id=?", (thesis_id,)).fetchone():
            return False
        self.db.execute(
            "INSERT INTO thesis_notes (thesis_id, at, text) VALUES (?,?,?)",
            (thesis_id, now or _now(), text),
        )
        self.db.commit()
        return True

    def close_thesis(
        self, thesis_id: int, exit_price: float | None, outcome: str, now: str | None = None
    ) -> bool:
        """Close an open thesis; False when it does not exist or is already closed."""
        cur = self.db.execute(
            "UPDATE theses SET status='closed', closed=?, exit_price=?, outcome=?"
            " WHERE id=? AND status='open'",
            (now or _now(), exit_price, outcome, thesis_id),
        )
        self.db.commit()
        return cur.rowcount > 0

    def log_hypotheses(self, rows: list[dict], now: str | None = None) -> int:
        """Record every result the desk showed you. Looking again at the same question with the
        same data counts once (the time of the last look is refreshed); the same question with
        new data, or a different question, is a new entry. Returns how many are new."""
        now = now or _now()
        fresh = 0
        for r in rows:
            last = self.db.execute(
                "SELECT id, data_through, n, p_value FROM hypotheses WHERE key=? AND horizon=?"
                " ORDER BY id DESC LIMIT 1",
                (r["key"], r["horizon"]),
            ).fetchone()
            if (
                last
                and last[1] == r["data_through"]
                and last[2] == r["n"]
                and abs(last[3] - r["p_value"]) < 1e-12
            ):
                self.db.execute("UPDATE hypotheses SET at=? WHERE id=?", (now, last[0]))
                continue
            self.db.execute(
                "INSERT INTO hypotheses (at, key, symbol, label, horizon, n, mean, p_value,"
                " data_through) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    now, r["key"], r["symbol"].upper(), r["label"], r["horizon"], r["n"],
                    r["mean"], r["p_value"], r["data_through"],
                ),
            )  # fmt: skip
            fresh += 1
        self.db.commit()
        return fresh

    def hypotheses_since(self, since: str) -> list[dict]:
        """The latest look at each question (and horizon) that was last looked at on or after
        `since` (ISO time), oldest first."""
        rows = self.db.execute(
            "SELECT at, key, symbol, label, horizon, n, mean, p_value, data_through"
            " FROM hypotheses WHERE id IN (SELECT max(id) FROM hypotheses GROUP BY key, horizon)"
            " AND at>=? ORDER BY at, id",
            (since,),
        ).fetchall()
        keys = ("at", "key", "symbol", "label", "horizon", "n", "mean", "p_value", "data_through")
        return [dict(zip(keys, r, strict=True)) for r in rows]

    # ── guesses: what you or an AI expected, and the last close known when it was written ─────

    def guess_add(self, row: dict, now: str | None = None) -> tuple[int, bool]:
        """Keep a guess; returns its id and whether it is new. The same guess again keeps its
        first date (a second try must not get a fresh start) and comes back if put away."""
        found = self.db.execute(
            "SELECT id FROM guesses WHERE key=? AND horizon=?", (row["key"], row["horizon"])
        ).fetchone()
        if found:
            self.db.execute("UPDATE guesses SET status='open' WHERE id=?", (found[0],))
            self.db.commit()
            return int(found[0]), False
        cur = self.db.execute(
            "INSERT INTO guesses (created, key, symbol, kind, x, n, expect, horizon, against,"
            " words, author, written) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                now or _now(), row["key"], row["symbol"], row["kind"], row["x"], row["n"],
                row["expect"], row["horizon"], row["against"], row["words"], row["author"],
                row["written"],
            ),
        )  # fmt: skip
        self.db.commit()
        return int(cur.lastrowid or 0), True

    def guesses(self, status: str = "open") -> list[dict]:
        keys = ("id", "created", "key", "symbol", "kind", "x", "n", "expect", "horizon",
                "against", "words", "author", "written", "status")  # fmt: skip
        rows = self.db.execute(
            f"SELECT {', '.join(keys)} FROM guesses WHERE status=? ORDER BY id DESC", (status,)
        ).fetchall()
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def guess_put_away(self, guess_id: int) -> bool:
        """Take a guess off the page. It stays stored, and it stays counted as a try."""
        cur = self.db.execute(
            "UPDATE guesses SET status='away' WHERE id=? AND status='open'", (guess_id,)
        )
        self.db.commit()
        return cur.rowcount > 0

    # ── outlooks: an AI's reading of the next days, kept as given so that it can be scored ────

    OUTLOOK_KEYS = ("symbol", "at", "provider", "model", "day", "start", "horizon", "lean",
                    "confidence", "why", "priced", "against", "watch", "strange", "market",
                    "sent")  # fmt: skip

    def outlook_add(self, row: dict, now: str | None = None) -> bool:
        """Keep a reading. The first one of a stock and day stands: asking until one fits
        would make the score worthless. Returns whether it was kept."""
        keys = self.OUTLOOK_KEYS
        full = {"strange": "", "market": "", "sent": "", **row, "at": now or _now()}
        cur = self.db.execute(
            f"INSERT OR IGNORE INTO outlooks ({', '.join(keys)})"
            f" VALUES ({','.join('?' * len(keys))})",
            tuple(full[k] for k in keys),
        )
        self.db.commit()
        return cur.rowcount > 0

    def outlooks(self, symbol: str | None = None) -> list[dict]:
        """Stored readings, newest first (all symbols when `symbol` is None)."""
        keys = ("id", *self.OUTLOOK_KEYS)
        where, args = ("WHERE symbol=?", (symbol.upper(),)) if symbol else ("", ())
        rows = self.db.execute(
            f"SELECT {', '.join(keys)} FROM outlooks {where} ORDER BY at DESC, id DESC", args
        ).fetchall()
        return [dict(zip(keys, r, strict=True)) for r in rows]

    # ── voices: what others said or traded, by the day it became public ─────────────────────

    VOICE_KEYS = ("source", "id", "symbol", "who", "place", "lean", "day", "acted", "weight",
                  "text", "against", "title", "url")  # fmt: skip

    def save_voices(self, found: list, now: str | None = None) -> int:
        """Keep voices; returns how many are new. A known one is refreshed (a source may add what
        speaks against it later), but its day stays: that is what it is measured from."""
        keys = self.VOICE_KEYS
        fresh = 0
        for v in found:
            cur = self.db.execute(
                f"INSERT OR IGNORE INTO voices ({', '.join(keys)}, first_seen)"
                f" VALUES ({','.join('?' * (len(keys) + 1))})",
                (*(getattr(v, k) for k in keys), now or _now()),
            )
            fresh += cur.rowcount
            if not cur.rowcount:
                self.db.execute(
                    "UPDATE voices SET who=?, text=?, against=?, title=?, url=?"
                    " WHERE source=? AND id=?",
                    (v.who, v.text, v.against, v.title, v.url, v.source, v.id),
                )
        self.db.commit()
        return fresh

    def voices(self, symbol: str | None = None) -> list[dict]:
        """Stored voices, newest first (on every stock when `symbol` is None)."""
        where, args = ("WHERE symbol=?", (symbol.upper(),)) if symbol else ("", ())
        rows = self.db.execute(
            f"SELECT {', '.join(self.VOICE_KEYS)} FROM voices {where}"
            " ORDER BY day DESC, source, who, id",
            args,
        ).fetchall()
        return [dict(zip(self.VOICE_KEYS, r, strict=True)) for r in rows]

    # ── the market-wide insider scan: what was listed, what was read, what was bought ───────

    def scan_day_known(self, day: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM scan_days WHERE day=?", (day,)).fetchone())

    def scan_register_day(self, day: str, entries: list, now: str | None = None) -> int:
        """Remember which filings a day's index listed (still to be read). Returns how many were
        not known before."""
        now = now or _now()
        fresh = 0
        for e in entries:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO scan_filings (accession, filed, path, status, first_seen)"
                " VALUES (?,?,?,'pending',?)",
                (e.accession, e.filed, e.path, now),
            )
            fresh += cur.rowcount
        self.db.execute(
            "INSERT OR REPLACE INTO scan_days (day, listed, fetched_at) VALUES (?,?,?)",
            (day, len(entries), now),
        )
        self.db.commit()
        return fresh

    def scan_pending(self, limit: int) -> list[dict]:
        """Filings still to be read, newest first. A filing that failed three times is left."""
        rows = self.db.execute(
            "SELECT accession, filed, path FROM scan_filings WHERE status IN ('pending','failed')"
            " AND tries<3 ORDER BY filed DESC, accession LIMIT ?",
            (max(1, min(limit, 5000)),),
        ).fetchall()
        return [{"accession": r[0], "filed": r[1], "path": r[2]} for r in rows]

    def scan_mark(self, accession: str, status: str) -> None:
        self.db.execute(
            "UPDATE scan_filings SET status=?, tries=tries+1 WHERE accession=?",
            (status, accession),
        )
        self.db.commit()

    def scan_save_trades(self, issuer_name: str, trades: list) -> int:
        fresh = 0
        for t in trades:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO scan_trades (accession, symbol, issuer, owner, role, code,"
                " date, filed, shares, price, value, acquired, planned, url)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    t.accession, t.symbol, issuer_name, t.owner, t.role, t.code, t.date, t.filed,
                    t.shares, t.price, t.value, int(t.acquired), int(t.planned), t.url,
                ),
            )  # fmt: skip
            fresh += cur.rowcount
        self.db.commit()
        return fresh

    def scan_coverage(self, since: str) -> dict:
        """For filing days on or after `since`: how many Form 4 were listed and how many were read
        (successfully or because they have no ticker), in total and per day."""
        rows = self.db.execute(
            "SELECT filed, count(*), sum(status IN ('ok','skipped')) FROM scan_filings"
            " WHERE filed>=? GROUP BY filed ORDER BY filed",
            (since,),
        ).fetchall()
        days = [{"day": r[0], "listed": r[1], "read": int(r[2] or 0)} for r in rows]
        return {
            "days": days,
            "listed": sum(d["listed"] for d in days),
            "read": sum(d["read"] for d in days),
        }

    def scan_trades_since(self, since: str) -> list[dict]:
        """Open-market lines filed on or after `since` (YYYY-MM-DD), newest first."""
        rows = self.db.execute(
            "SELECT accession, symbol, issuer, owner, role, code, date, filed, shares, price,"
            " value, acquired, planned, url FROM scan_trades WHERE filed>=?"
            " ORDER BY filed DESC, symbol, owner",
            (since,),
        ).fetchall()
        keys = (
            "accession", "symbol", "issuer", "owner", "role", "code", "date", "filed", "shares",
            "price", "value", "acquired", "planned", "url",
        )  # fmt: skip
        out = [dict(zip(keys, r, strict=True)) for r in rows]
        for r in out:
            r["acquired"], r["planned"] = bool(r["acquired"]), bool(r["planned"])
        return out

    def idea_note(
        self, symbol: str, day: str, provider: str, bench: str, passed: int, ret5: float | None
    ) -> None:
        """Note a name on the day it first appeared on the ideas list; never changed afterwards."""
        self.db.execute(
            "INSERT OR IGNORE INTO idea_log (symbol, day, provider, bench, passed, ret5)"
            " VALUES (?,?,?,?,?,?)",
            (symbol, day, provider, bench, passed, ret5),
        )
        self.db.commit()

    def idea_log(self, since: str = "") -> list[dict]:
        """The noted ideas since a day (YYYY-MM-DD), oldest first."""
        keys = ("symbol", "day", "provider", "bench", "passed", "ret5")
        rows = self.db.execute(
            f"SELECT {', '.join(keys)} FROM idea_log WHERE day>=? ORDER BY day, symbol", (since,)
        ).fetchall()
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def scan_note_variant(
        self, key: str, preset: str, exploratory: bool, now: str | None = None
    ) -> None:
        now = now or _now()
        self.db.execute(
            "INSERT INTO scan_variants (key, first_at, last_at, preset, exploratory)"
            " VALUES (?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET last_at=excluded.last_at",
            (key, now, now, preset, int(exploratory)),
        )
        self.db.commit()

    def scan_variants_since(self, since: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT key, preset, exploratory, first_at FROM scan_variants WHERE last_at>=?"
            " ORDER BY first_at",
            (since,),
        ).fetchall()
        return [
            {"key": r[0], "preset": r[1], "exploratory": bool(r[2]), "first_at": r[3]} for r in rows
        ]
