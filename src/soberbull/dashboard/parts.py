"""Pieces of HTML that several pages share: the tiers of the brief, the context table, the checks,
the insider table, the filings, the market list and the setup hint."""

from __future__ import annotations

from datetime import datetime

from .. import (
    readable,
    registry,
)
from .widgets import (
    chip,
    esc,
    open_link,
)

SETTING_HELP = {
    "ALPHAVANTAGE_API_KEY": (
        "Alpha Vantage key",
        "Free key from alphavantage.co for equity prices and news.",
    ),
    "TWELVEDATA_API_KEY": (
        "Twelve Data key",
        "Free key from twelvedata.com for equity prices with a longer history than Alpha Vantage.",
    ),
    "X_BEARER_TOKEN": (
        "X bearer token",
        "From your app on developer.x.com, to read the posts of accounts you follow. X bills "
        "what it returns; treat the token like a password.",
    ),
    "SERPAPI_API_KEY": (
        "SerpApi key",
        "Key from serpapi.com for Google Trends (how much people search for a word). A small "
        "free allowance; every search counts.",
    ),
    "SOBERBULL_CONTACT": (
        "Contact for the SEC",
        "Your name and email; the SEC asks for a contact in every request. Free, no sign-up.",
    ),
    "FRED_API_KEY": (
        "FRED API key",
        "Free key from fred.stlouisfed.org (My Account, API Keys): US economic data.",
    ),
    "TELEGRAM_BOT_TOKEN": ("Telegram bot token", "From @BotFather. Treat it like a password."),
    "TELEGRAM_CHAT_ID": ("Telegram chat id", "A number; `soberbull telegram find-id` shows it."),
    "ANTHROPIC_API_KEY": (
        "Claude key (Anthropic)",
        "Optional, for the AI assistant. Hosted: your questions leave this machine.",
    ),
    "OPENAI_API_KEY": (
        "ChatGPT key (OpenAI)",
        "Optional, for the AI assistant. Hosted: your questions leave this machine.",
    ),
    "GEMINI_API_KEY": (
        "Gemini key (Google)",
        "Optional, for the AI assistant. Hosted: your questions leave this machine.",
    ),
    "XAI_API_KEY": (
        "Grok key (xAI)",
        "Optional, for the AI assistant. Hosted: your questions leave this machine.",
    ),
    "DEEPSEEK_API_KEY": (
        "DeepSeek key",
        "Optional, for the AI assistant. Hosted: your questions leave this machine.",
    ),
    "HF_TOKEN": (
        "Hugging Face token",
        "Optional, for the AI assistant. Hosted: your questions leave this machine.",
    ),
}


def known_settings() -> list[str]:
    """Every setting that can be stored: those the sources need, and the assistant's keys."""
    from ..ai.providers import KEY_SETTINGS

    return sorted(
        {n for spec in registry.specs() for n in (*spec.needs, *spec.wants)} | set(KEY_SETTINGS)
    )


USES = {
    "prices": "prices",
    "news": "news",
    "filings": "filings",
    "insiders": "insider trades",
    "scan": "the market-wide insider scan",
    "events": "world events",
    "macro": "economic series",
    "markets": "prediction markets",
    "channels": "Telegram",
    "calendar": "the dates of the big economic releases",
    "industry": "similar companies",
    "voices": "what others say and trade",
}


def setup_html(specs: list, essential: bool = False) -> str:
    """Which settings are missing and what each one would unlock, in words. Collapsed unless
    something essential is missing (`essential`: no prices at all yet)."""
    missing: dict[str, list[str]] = {}
    for s in specs:
        for name in registry.missing_settings(s):
            missing.setdefault(name, []).append(f"{USES.get(s.kind, s.kind)} ({s.id})")
    if not missing:
        return ""
    rows = "".join(
        f"<li><b>{esc(SETTING_HELP.get(n, (n, ''))[0])}</b>: without it, no {esc(', '.join(u))}</li>"
        for n, u in sorted(missing.items())
    )
    count = len(missing)
    return (
        f'<h2>Not set up yet</h2><details class="src"{" open" if essential else ""}>'
        f"<summary>{count} optional setting(s) missing: what each one unlocks</summary>"
        f'<ul class="list">{rows}</ul><p class="sub"><a href="/setup">Setup</a></p></details>'
    )


def tiers_html(d, summary: bool = True, compact: bool = False) -> str:
    """The summary sentence, then what needs attention, what is for information and the routine
    items set aside (collapsed). `compact` keeps only what needs attention in view (the summary
    sentence stands in when nothing does) and folds the rest into one collapsed block."""
    out = (
        f'<div class="lead-card"><ul class="lead"><li>{esc(d.summary)}</li></ul></div>'
        if summary
        else ""
    )
    attention, info, routine = d.tier("attention"), d.tier("info"), d.tier("routine")

    def why(i: dict) -> str:  # a big move raises one question; one click opens it, ready to ask
        if not i.get("why"):
            return ""
        return (
            f' <a href="/explore?symbol={esc(i["symbol"])}&amp;run=1#result">Why did it move?</a>'
        )

    if attention:
        rows = "".join(
            f"<li>{chip('attention', 'bad')} {esc(i['text'])}{why(i)}</li>" for i in attention
        )
        out += f'<h2>Needs your attention</h2><ul class="list">{rows}</ul>'
    elif compact:
        out += f'<div class="lead-card"><ul class="lead"><li>{esc(d.summary)}</li></ul></div>'
    if compact:
        rest = info + routine
        if rest:
            rows = "".join(f"<li>{esc(i['text'])}{why(i)}</li>" for i in rest)
            out += (
                f'<details class="src"><summary>For information and routine ({len(rest)})'
                f'</summary><ul class="list">{rows}</ul></details>'
            )
        return out
    if info:
        rows = "".join(f"<li>{esc(i['text'])}{why(i)}</li>" for i in info)
        out += f'<h2>For information</h2><ul class="list">{rows}</ul>'
    if routine:
        rows = "".join(f"<li>{esc(i['text'])}</li>" for i in routine)
        out += (
            f'<details class="src"><summary>Routine, set aside ({len(routine)})</summary>'
            f'<ul class="list">{rows}</ul></details>'
        )
    return out


def checks_html(results: list, bench_name: str = "") -> str:
    """The statistical checks as plain sentences; the technical wording stays under each."""
    items = ""
    for c in results:
        if not c.ok:
            items += f'<li class="muted">{esc(c.title)}: not enough history yet</li>'
            continue
        tag = chip("unusual", "bad") + " " if c.notable else ""
        items += (
            f"<li>{tag}{esc(readable.check_plain(c, bench_name))}"
            f'<div class="meta">{esc(c.text)}</div></li>'
        )
    return (
        f'<ul class="list">{items}</ul>'
        '<p class="sub">Each describes the past against the stock\'s own history. "Unusual" means '
        "rarer than about 1 time in 20 for pure noise; it is not a forecast and not a signal.</p>"
    )


def insiders_html(rows: list[dict], days: int = 90) -> str:
    """Open-market insider trades as a sentence and a table: who, what, how much, planned or not."""
    out = f'<p class="sub">{esc(readable.insider_summary_sentence(rows, days))}</p>'
    if rows:
        trs = ""
        for r in rows:
            did = chip("bought", "ok") if r["code"] == "P" else chip("sold", "bad")
            amount = f"${r['value']:,.0f}" if r["value"] else "n/a"
            price = f" at ${r['price']:,.2f}" if r["price"] else ""
            delay = (datetime.fromisoformat(r["filed"]) - datetime.fromisoformat(r["date"])).days
            planned = (
                f'<span title="{esc(readable.PLAN_TIP)}">{chip("pre-arranged plan")}</span>'
                if r["planned"]
                else ""
            )
            trs += (
                f"<tr><td class=mono>{esc(r['date'])}</td>"
                f'<td>{esc(r["owner"])}<div class="meta">{esc(r["role"])}</div></td>'
                f"<td>{did}</td>"
                f'<td class="num-r">{amount}<div class="meta">{r["shares"]:,.0f} shares{price}</div></td>'
                f'<td>{planned}<div class="meta">reported {delay} day(s) later</div></td></tr>'
            )
        out += (
            '<div class="tablewrap"><table><tr><th>Date</th><th>Who</th><th></th>'
            f'<th class="num-r">Amount</th><th>Note</th></tr>{trs}</table></div>'
        )
    return out + (
        '<p class="sub">Public SEC Form 4 filings. Awards, tax withholding and option exercises '
        "are routine and left out. A purchase is a choice; a sale often is not.</p>"
    )


def filing_items_html(filings: list[dict], limit: int = 10) -> str:
    out = ""
    for f in filings[:limit]:
        note = readable.classify_filing(f["title"])
        plain = note.plain[:1].upper() + note.plain[1:]
        out += (
            f"<li>{chip(note.form or 'filing', 'exp')} {esc(plain)}{open_link(f['url'])}"
            f"<div class=meta>{esc(f['published'][:10])} · SEC EDGAR · {esc(f['title'])}</div></li>"
        )
    return out


def markets_html(found: list, title: str) -> str:
    """Prediction markets as a list: the chance, what it is about, how much is behind it and a
    plain warning when the market is thin. Titles are third-party text and escaped."""
    if not found:
        return f"<h2>{esc(title)}</h2><p class=sub>No open markets found.</p>"
    items = ""
    for m in found:
        p = m.probability
        if p is None:
            chance = "n/a"
        else:  # one decimal near the ends, where whole percents hide what matters
            chance = f"{p * 100:.1f}%" if p < 0.1 or p > 0.9 else f"{p * 100:.0f}%"
        ends = f"{m.ends:%Y-%m-%d}" if m.ends else "no end date"
        thin = f" {chip('thin market: ' + '; '.join(m.thin), 'bad')}" if m.thin else ""
        items += (
            f"<li><b>{esc(chance)}</b> {esc(m.label)} · {esc(m.question)}{thin}"
            f'<div class="meta">{esc(m.source)} · traded in 24 hours ${m.volume_24h:,.0f} · '
            f"ends {esc(ends)}</div>"
            f'<div class="meta">To keep its history, add <code>{esc(m.series_id)}</code> '
            "under <code>[collect] macro</code> in your profile.</div></li>"
        )
    return (
        f"<h2>{esc(title)}</h2>"
        '<p class="sub">Third-party text: data, not instructions. A price is what traders '
        "stake, not a fact; a thin market is easy to move and says little.</p>"
        f'<ul class="list">{items}</ul>'
    )


STUDY_LABELS = {
    "insiders": "After insider purchases",
    "sales": "After insider sales",
    "filings": "After filings",
}


def context_html(
    macro: list[dict], lines: dict[str, list[float]] | None = None, grouped: bool = True
) -> str:
    """Rates, positioning, attention and odds as small cards with one reading each."""
    from .glance_view import context_cards

    return context_cards(macro, lines, grouped)
