"""The widgets about attention: what Reddit, Google searches, the accounts you follow on X and the
trending lists say. Each draws on an outside service and wears its mark and colour.

They only format what `DeskData` holds; everything strangers wrote goes through `esc`. Counts of
talk and searches are interest, never buying, and none of it is a signal.
"""

from __future__ import annotations

from ...readable import signed
from ..brand import heading
from ..widgets import chip, esc, open_link, spark
from .data import DeskData
from .model import widget

H_REDDIT = heading("reddit", "What Reddit is talking about")
H_GOOGLE = heading("google", "What people search for")
SOURCE_WORDS = {"reddit-board": "the what-reddit-is-buying board", "apewisdom": "ApeWisdom"}


def _move(row: dict) -> str:
    """The rank move against the day before: `▲2`, `▼1`, `new` or `–`."""
    now, prev = row.get("rank"), row.get("rank_prev")
    if now is None:
        return "–"
    if prev is None:
        return "new" if row.get("mentions_prev") is not None else "–"
    step = prev - now
    return f"▲{step}" if step > 0 else f"▼{-step}" if step < 0 else "–"


def _mentions(row: dict) -> str:
    n = row.get("mentions")
    if n is None:
        return "n/a"
    prev = row.get("mentions_prev")
    if prev:
        change = (n / prev - 1) * 100
        return f'{n:,} <span class="meta">{signed(change, 0)}%</span>'
    return f"{n:,}"


def _mood(row: dict) -> str:
    m = row.get("mood")
    if m is None:
        return '<span class="muted">–</span>'
    kind = "ok" if m >= 0.55 else "bad" if m <= 0.45 else ""
    return chip(f"{m * 100:.0f}% bullish", kind)


@widget(
    "reddit_board",
    "What Reddit is talking about",
    "Attention",
    "The most mentioned tickers on Reddit today: mentions, rank moves and mood. Chatter, not buying.",
    brand="reddit",
)
def reddit_board(d: DeskData) -> str:
    csrf = d.ctx.csrf()
    if not d.attention:
        error = getattr(d.ctx.app.state, "attention_error", "")
        why = f'<div class="note err" role="status">{esc(error)}</div>' if error else ""
        return (
            H_REDDIT
            + '<p class="sub">Nothing fetched yet. This shows the most mentioned tickers on Reddit '
            "and how they moved, from ApeWisdom (no key) and the what-reddit-is-buying board. "
            "It is chatter, not purchases.</p>"
            f'{why}<form method="post" action="/desk/fetch-attention" class="inline">{csrf}'
            "<button>Fetch it now</button></form>"
            '<p class="meta">To keep it up to date with every collection, add '
            '<code>attention = ["apewisdom", "reddit-board"]</code> under '
            "<code>[collect]</code> in your profile.</p>"
        )
    source = "reddit-board" if "reddit-board" in d.attention else next(iter(d.attention))
    board = d.attention[source]
    watched = set(d.watched)
    trs = ""
    for r in board["rows"]:
        sym = esc(r["symbol"])
        name = f'<div class="meta">{esc(r["name"])}</div>' if r.get("name") else ""
        link = f'<a href="/s/{sym}">{sym}</a>' if r["symbol"] in watched else sym
        mark = " " + chip("yours", "exp") if r["symbol"] in watched else ""
        trs += (
            f'<tr><td class="num-r">{r["rank"] if r["rank"] is not None else ""}</td>'
            f'<td class="muted">{esc(_move(r))}</td><td><b>{link}</b>{mark}{name}</td>'
            f'<td class="num-r">{_mentions(r)}</td><td>{_mood(r)}</td></tr>'
        )
    headline = f"<p><b>{esc(board['headline'])}</b></p>" if board.get("headline") else ""
    others = [SOURCE_WORDS.get(s, s) for s in d.attention if s != source]
    also = f" Also stored: {esc(', '.join(others))}." if others else ""
    return (
        H_REDDIT
        + f'<p class="sub">From {esc(SOURCE_WORDS.get(source, source))}, {esc(board["day"])}.{also}'
        "</p>"
        f"{headline}"
        '<div class="tablewrap"><table><tr><th class="num-r">#</th><th>Move</th><th>Ticker</th>'
        '<th class="num-r">Mentions</th><th>Mood</th></tr>'
        f"{trs}</table></div>"
        '<p class="meta">This counts talk, not buying: there is no position data behind it and no '
        "test that mentions or mood say anything about later prices. Mood, where shown, is a "
        "model's reading of forum snippets. Not a signal.</p>"
        f'<form method="post" action="/desk/fetch-attention" class="inline">{csrf}'
        '<button class="ghost">Fetch again</button></form>'
    )


def _trend_change(row: dict) -> str:
    week = row.get("week")
    if week is None:
        return '<span class="muted">–</span>'
    step = row["latest"] - week
    if abs(step) < 1:
        return '<span class="muted">unchanged</span>'
    return f'<span class="meta">{signed(step, 0)} points</span>'


@widget(
    "search_interest",
    "What people search for",
    "Attention",
    "How much people search Google for the words you track, with a small line per word. "
    "Relative interest, not counts.",
    span=6,
    brand="google",
)
def search_interest(d: DeskData) -> str:
    from ...connectors import trends as trends_mod

    csrf = d.ctx.csrf()
    keyed = any(s.id == "google-trends" for s in d.ready)
    error = getattr(d.ctx.app.state, "trends_error", "")
    why = f'<div class="note err" role="status">{esc(error)}</div>' if error else ""
    if not d.trends:
        if not keyed:
            body = (
                "Shows how much people search Google for a word you track, such as a company "
                "name. It needs your own SerpApi key (a small free allowance, every search "
                'counts): add it on the <a href="/setup">Setup page</a>.'
            )
        elif not d.trend_terms:
            body = (
                "Add the words to track under <code>[collect]</code> in your profile, for "
                'example <code>macro = ["google-trends:Micron_Technology"]</code> (underscores '
                "stand for spaces). One word is one search per collection."
            )
        else:
            n = len(d.trend_terms)
            body = (
                f"{n} word{'' if n == 1 else 's'} tracked, nothing fetched yet. Fetching uses "
                f"{n} of your SerpApi searches."
                f'</p>{why}<form method="post" action="/desk/fetch-trends" class="inline">{csrf}'
                "<button>Fetch it now</button></form><p>"
            )
        return f'{H_GOOGLE}<p class="sub">{body}</p>'
    trs = ""
    for r in d.trends:
        term = esc(r["term"])
        label = "search interest for " + r["term"]
        trs += (
            f"<tr><td><b>{term}</b></td>"
            f'<td class="spark-cell">{spark(r["values"], label, neutral=True)}</td>'
            f'<td class="num-r" style="white-space:nowrap">{r["latest"]:.0f}'
            '<span class="meta"> of 100</span></td>'
            f"<td>{_trend_change(r)}</td></tr>"
        )
    newest = max(r["date"] for r in d.trends)
    spent = ""
    if keyed:
        spent = (
            f" {trends_mod.searches_used()} of {trends_mod.monthly_limit()} searches used "
            "this month."
        )
    fetch = (
        f'<form method="post" action="/desk/fetch-trends" class="inline">{csrf}'
        '<button class="ghost">Fetch again</button></form>'
        if keyed
        else ""
    )
    return (
        H_GOOGLE + f'<p class="sub">Google Trends via SerpApi, up to {esc(newest)}.{esc(spent)}</p>'
        f"{why}"
        '<div class="tablewrap"><table><tr><th>Word</th><th>Last 3 months</th>'
        '<th class="num-r">Now</th><th>Vs. a week ago</th></tr>'
        f"{trs}</table></div>"
        '<p class="meta">100 is the word\'s own busiest day in these three months, so two words '
        "cannot be compared with each other. It measures interest, not buying, and there is no "
        "test that it says anything about later prices. Not a signal.</p>"
        f"{fetch}"
    )


def _ago(iso: str, now) -> str:
    """`3 h ago`, `2 days ago`: how long since a stored time."""
    from datetime import datetime

    try:
        hours = (now - datetime.fromisoformat(iso)).total_seconds() / 3600
    except ValueError:
        return ""
    if hours < 1:
        return f"{max(1, round(hours * 60))} min ago"
    if hours < 48:
        return f"{round(hours)} h ago"
    return f"{round(hours / 24)} days ago"


def post_html(p: dict, now, watched: set[str]) -> str:
    """One post of an account you follow: who, when, the text (third-party text, escaped), the
    tickers it names with a $, and a way to the original."""
    tags = "".join(
        f'<a class="chip tick" href="/s/{esc(t)}">${esc(t)}</a>'
        if t in watched
        else f'<span class="chip">${esc(t)}</span>'
        for t in p["tickers"]
    )
    return (
        f'<li class="xpost"><div class="meta"><b>@{esc(p["author"])}</b> · '
        f"{esc(_ago(p['created'], now))}{open_link(p['url'])}</div>"
        f"<p>{esc(p['text'])}</p>{f'<div class=chips>{tags}</div>' if tags else ''}</li>"
    )


H_X = heading("x", "Traders you follow on X")


@widget(
    "x_feed",
    "Traders you follow on X",
    "Attention",
    "The latest posts of the accounts you follow on X, with the tickers they name. Their words, "
    "not facts.",
    brand="x",
)
def x_feed(d: DeskData) -> str:
    from ...connectors import social

    csrf = d.ctx.csrf()
    keyed = any(s.id == "x" for s in d.ready)
    error = getattr(d.ctx.app.state, "x_error", "")
    why = f'<div class="note err" role="status">{esc(error)}</div>' if error else ""
    if not d.posts:
        if not keyed:
            body = (
                "Shows the latest posts of the accounts you follow on X, with the tickers they "
                "name. It needs your own X bearer token (X bills what it returns; the free tier "
                'reads almost nothing): add it on the <a href="/setup">Setup page</a>.'
            )
        elif not d.x_accounts:
            body = (
                "Add the accounts to follow under <code>[collect]</code> in your profile, for "
                'example <code>x = ["naval", "unusual_whales"]</code>.'
            )
        else:
            n = len(d.x_accounts)
            body = (
                f"{n} account{'' if n == 1 else 's'} followed, nothing fetched yet. Fetching asks "
                f"X up to {2 * n} times the first time (an account's id is looked up once)."
                f'</p>{why}<form method="post" action="/desk/fetch-x" class="inline">{csrf}'
                "<button>Fetch it now</button></form><p>"
            )
        return f'{H_X}<p class="sub">{body}</p>'
    watched = set(d.watched)
    items = "".join(post_html(p, d.now, watched) for p in d.posts)
    spent = ""
    fetch = ""
    if keyed:
        spent = f" {social.requests_used()} of {social.monthly_limit()} requests used this month."
        fetch = (
            f'<form method="post" action="/desk/fetch-x" class="inline">{csrf}'
            '<button class="ghost">Fetch again</button></form>'
        )
    return (
        f"{H_X}"
        f'<p class="sub">{esc(", ".join("@" + a for a in d.x_accounts))}.{esc(spent)}</p>'
        f'{why}<ul class="xposts">{items}</ul>'
        '<p class="meta">These are other people\'s words: opinions and claims, not facts, and a '
        "$ticker is only a label the author chose. It says nothing about the company and is not "
        "a signal.</p>"
        f"{fetch}"
    )


H_TRENDING = heading("coingecko", "Trending coins")


@widget(
    "trending",
    "Trending coins",
    "Attention",
    "The coins people search for most on CoinGecko today. Interest, not a verdict.",
    brand="coingecko",
)
def trending(d: DeskData) -> str:
    csrf = d.ctx.csrf()
    error = getattr(d.ctx.app.state, "trending_error", "")
    why = f'<div class="note err" role="status">{esc(error)}</div>' if error else ""
    fetch = (
        f'<form method="post" action="/desk/fetch-attention" class="inline">{csrf}'
        '<input type="hidden" name="sources" value="coingecko">'
    )
    board = d.attention.get("coingecko")
    if not board:
        return (
            f'{H_TRENDING}<p class="sub">Nothing fetched yet. This shows the coins trending on '
            "CoinGecko today, without a key.</p>"
            f"{why}{fetch}<button>Fetch it now</button></form>"
            '<p class="meta">To keep it up to date, add <code>"coingecko"</code> to '
            "<code>attention = [...]</code> under <code>[collect]</code> in your profile.</p>"
        )
    watched = set(d.watched)
    rows = ""
    for r in board["rows"][:8]:
        sym = esc(r["symbol"])
        link = f'<a href="/s/{sym}">{sym}</a>' if r["symbol"] in watched else sym
        mine = " " + chip("yours", "exp") if r["symbol"] in watched else ""
        nm = f'<span class="meta"> {esc(r["name"])}</span>' if r.get("name") else ""
        rows += f'<li><span class="rk">{r["rank"] or ""}</span><b>{link}</b>{mine}{nm}</li>'
    return (
        f'{H_TRENDING}<p class="meta">{esc(board["day"])}</p><ol class="trendlist">{rows}</ol>'
        f"{why}"
        '<p class="meta">Trending means people are looking, not why and not what comes next. '
        f'Not a signal.</p>{fetch}<button class="ghost">Fetch again</button></form>'
    )
