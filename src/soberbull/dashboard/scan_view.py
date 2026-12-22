"""The insider scan in plain words: companies to look at first, how much was read, then the filters.

The scan answers one question: who inside a company is buying or selling its shares, across the
whole US market? The page starts from the answer (the companies), says plainly how much of the
market was read (a partly read period can miss companies), and keeps the exact text of every
filter folded beneath. A match is a list to look at, never a finding.
"""

from __future__ import annotations

from .. import scan as scan_mod
from .widgets import chip, esc

INTRO = (
    "Who inside a company is buying or selling its shares, across the whole US market? "
    "Company insiders must report their trades to the SEC within two business days (a "
    "“Form 4”). Four fixed questions are asked of those reports. They were decided before "
    "looking, so they cannot be tuned to find something. Only trades on the open market count "
    "(shares bought or sold with the person's own money, not awards or option exercises)."
)


def coverage_sentence(listed: int, read: int, missing_days: list[str], days: int) -> str:
    """How much of the market was read, and what that means for the results."""
    if not listed:
        return "Nothing has been read yet. Run `soberbull scan sync` to read the latest filings."
    share = read / listed
    text = (
        f"{read:,} of {listed:,} insider reports have been read ({share:.0%}), "
        f"over {days} filing day{'s' if days != 1 else ''}."
    )
    if read < listed or missing_days:
        bits = []
        if read < listed:
            bits.append(f"{listed - read:,} are still unread")
        if missing_days:
            bits.append(
                f"{len(missing_days)} business day{'s' if len(missing_days) != 1 else ''} "
                "were never listed"
            )
        text += (
            " " + " and ".join(bits).capitalize() + ", so a company may be missing below: "
            "treat every count as “at least”."
        )
    else:
        text += " Everything listed was read."
    return text


def group_by_company(results: list[scan_mod.ScanResult]) -> list[dict]:
    """One entry per company, with every filter that found it. Biggest total first."""
    found: dict[str, dict] = {}
    for res in results:
        for c in res.candidates:
            entry = found.setdefault(c.symbol, {"candidate": c, "filters": []})
            entry["filters"].append(res.filter.title)
            if len(c.insiders) > len(entry["candidate"].insiders):
                entry["candidate"] = c
    return sorted(found.values(), key=lambda e: -e["candidate"].total)


def side_word(res_filters: list[str]) -> str:
    return "selling" if any("selling" in t for t in res_filters) else "buying"


def company_card(entry: dict) -> str:
    c = entry["candidate"]
    side = side_word(entry["filters"])
    verb = {"buying": "bought", "selling": "sold"}[side]
    money = f"${c.total:,.0f}" + (" or more" if c.price_missing else "")
    n = len(c.insiders)
    filed = c.first_filed if c.first_filed == c.last_filed else f"{c.first_filed} to {c.last_filed}"
    what = (
        f"{n} insider{'s' if n != 1 else ''} {verb} about {money} of its shares, reported {filed}."
    )
    delay = (
        f"Reports came in up to {c.max_delay} day{'s' if c.max_delay != 1 else ''} after the trade."
        if c.max_delay
        else "Reported the day of the trade."
    )
    people = "".join(
        f"<li>{esc(p['owner'])} <span class=meta>({esc(p['role'])})</span> "
        f'<span class="num-r">${p["value"]:,.0f}</span></li>'
        for p in c.insiders[:4]
    )
    if n > 4:
        people += f"<li class=meta>and {n - 4} more</li>"
    chips = "".join(chip(t) for t in entry["filters"]) + "".join(chip(f, "exp") for f in c.flags)
    return (
        f'<div class="src"><div class="head"><h4>{esc(c.issuer)} '
        f'<span class="meta">{esc(c.symbol)}</span></h4></div>'
        f"<p>{esc(what)}</p>"
        f'<ul class="list">{people}</ul>'
        f'<p class="meta">{esc(delay)}</p><div class="chips">{chips}</div></div>'
    )


def filter_html(res: scan_mod.ScanResult) -> str:
    f = res.filter
    n = len(res.candidates)
    side = "bought" if f.side == "buy" else "sold"
    partly = chip("partly read", "exp") if not res.complete else ""
    names = ", ".join(c.issuer for c in res.candidates[:6])
    verdict = (
        f"{n} compan{'y' if n == 1 else 'ies'} meet{'s' if n == 1 else ''} it: {names}."
        if n
        else "No company meets it in this window."
    )
    sums = (
        f"{res.issuers_any} companies had insider trades in the window; "
        f"{res.issuers_side} of them {side} shares."
    )
    variant = ""
    if res.exploratory_variants:
        variant = (
            f'<p class="meta">You ran {res.exploratory_variants} exploratory variant'
            f"{'s' if res.exploratory_variants != 1 else ''} of these filters in the last "
            f"{scan_mod.VARIANT_DAYS} days. Each is another way to find something; a match "
            "from the fifth variant means less than from the first.</p>"
        )
    why = f'<p class="meta">{esc(f.note)}</p>' if f.note else ""
    return (
        f'<details class="src"{" open" if n else ""}><summary><b>{esc(f.title)}</b> · '
        f"{n} match{'es' if n != 1 else ''} {partly}</summary>"
        f"<p>{esc(f.describe()[:1].upper() + f.describe()[1:])}.</p><p>{esc(verdict)} {esc(sums)}</p>{why}{variant}"
        "<details><summary>The exact result text</summary>"
        f"<pre>{esc(scan_mod.result_text(res, compact=True))}</pre></details></details>"
    )


def days_table(days: list[dict]) -> str:
    rows = ""
    for d in days[-10:]:
        pct = d["read"] / d["listed"] if d["listed"] else 0.0
        rows += (
            f"<tr><td class=mono>{esc(d['day'])}</td>"
            f'<td class="num-r">{d["read"]:,} of {d["listed"]:,}</td>'
            f'<td class="num-r">{pct:.0%}</td></tr>'
        )
    return (
        '<details><summary>Day by day</summary><div class="tablewrap"><table><tr><th>Filing day</th>'
        f'<th class="num-r">Reports read</th><th class="num-r">Share</th></tr>{rows}</table>'
        "</div></details>"
    )


def read_this_way() -> str:
    return (
        '<p class="meta">A list to look at, not a finding. Nothing here measures what happens '
        "afterwards, so a match says nothing about how the shares will do; purchases are public "
        "and many people watch them. Names and amounts are as filed. To test whether such events "
        "preceded outperformance for one company, add it as a ticker "
        "(<code>soberbull config add-ticker SYMBOL</code>), then run "
        "<code>soberbull study SYMBOL insiders</code>; that test is counted in the ledger on the "
        "Journal page.</p>"
    )


def filing_days(days: list[dict]) -> int:
    return len({d["day"] for d in days})


# ── the page in the reading order ──────────────────────────────────────────────────────────


def answer_html(
    companies: list[dict], window_days: int, listed: int, read: int, partly: bool
) -> str:
    """Where you stand: how many companies, and how much of the market this rests on."""
    n = len(companies)
    if n:
        lead = (
            f"{n} compan{'y' if n == 1 else 'ies'} met at least one filter in the last "
            f"{window_days} days."
        )
    else:
        lead = f"No company meets any of the four filters in the last {window_days} days."
    if listed:
        coverage = chip(
            f"read {read / listed:.0%} of {listed:,} reports", "exp" if partly else "ok"
        )
    else:
        coverage = chip("nothing read yet", "exp")
    caveat = ""
    if partly and listed:
        caveat = (
            '<p class="meta">Partly read: a company may be missing, treat every count as '
            "“at least”.</p>"
        )
    return f'<div class="lead-card"><p><b>{esc(lead)}</b> {coverage}</p>{caveat}</div>'
