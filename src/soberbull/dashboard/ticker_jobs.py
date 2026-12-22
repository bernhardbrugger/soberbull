"""The cards that show a batch of newly added tickers being fetched: which is done, which is
still running and how far, which came only partly and why, and what to do next.

The jobs are plain dicts kept in memory (`symbol`, `state`, `setup`, `outcomes`, `missing`, and
`done` of `total` for the progress). A state is fetching, done, partly (some of it, usually
because a daily budget ran out), failed, busy (another collection holds the lock), error or off
(not started yet)."""

from __future__ import annotations

from ..onboard import FetchOutcome
from .widgets import chip, esc

CHIPS = {
    "fetching": ("fetching…", ""),
    "done": ("fetched", "ok"),
    "partly": ("partly fetched", "exp"),
    "failed": ("nothing fetched", "bad"),
    "busy": ("in the next collection", "bad"),
    "error": ("fetch failed", "bad"),
    "off": ("not fetched", ""),
}
BUDGET_HINT = (
    "The daily request budget of a source is used up (the line above says how much). Prices come "
    "first, so what is missing is usually news or filings; it is fetched on the next collection "
    'after midnight UTC. To spend fewer requests per stock, set <code>news = "none"</code> in '
    "its profile block."
)


def outcome_line(o: FetchOutcome) -> str:
    return f"{o.label}: {o.status}" + (f" ({o.detail})" if o.detail else "")


def _progress(job: dict) -> str:
    total = int(job.get("total") or 0)
    if job["state"] != "fetching" or total <= 0:
        return ""
    done = min(int(job.get("done") or 0), total)
    return (
        f'<progress value="{done}" max="{total}" aria-label="Fetched for {esc(job["symbol"])}">'
        f'</progress> <span class="meta">{done} of {total} things</span>'
    )


def _next_steps(job: dict) -> str:
    """Once something is fetched, the two things to do with the stock."""
    if job["state"] not in ("done", "partly"):
        return ""
    sym = esc(job["symbol"])
    return (
        f'<div class="acts"><a class="button ghost" href="/s/{sym}">Open {sym}</a>'
        f'<a class="button" href="/analyze/{sym}">Analyze {sym}</a></div>'
    )


def _card(job: dict) -> str:
    label, kind = CHIPS.get(job["state"], (job["state"], ""))
    lines = "".join(f"<li>{esc(o)}</li>" for o in job["outcomes"])
    missing = "".join(f' <a href="/setup#key-{esc(m)}">Set {esc(m)}</a>' for m in job["missing"])
    notes = ""
    if job["state"] == "busy":
        notes += (
            '<div class="sub">A collection is already running. This ticker is in your profile '
            'and will be included next time. <a href="/runs">Open Runs</a>.</div>'
        )
    if any("daily budget" in o for o in job["outcomes"]):
        notes += f'<p class="meta">{BUDGET_HINT}</p>'
    return (
        f'<div class="job {esc(job["state"])}"><div class="head"><b>'
        f'<a href="/s/{esc(job["symbol"])}">{esc(job["symbol"])}</a></b>{chip(label, kind)}</div>'
        f'<div class="sub">{esc(job["setup"])}</div>{_progress(job)}'
        + (f"<ul>{lines}</ul>" if lines else "")
        + (f'<div class="sub">Still missing:{missing}</div>' if missing else "")
        + notes
        + _next_steps(job)
        + "</div>"
    )


def summary(jobs: list[dict]) -> str:
    """One line on top: how many tickers are finished, and the bar for it."""
    finished = sum(j["state"] != "fetching" for j in jobs)
    if len(jobs) < 2 or finished == len(jobs):
        return ""
    return (
        f'<p class="sub"><progress value="{finished}" max="{len(jobs)}" '
        'aria-label="Tickers finished"></progress> '
        f"{finished} of {len(jobs)} tickers finished; the others are being fetched now.</p>"
    )


def jobs_html(jobs: list[dict], budget_lines: list[str], button: str) -> str:
    """The whole 'New tickers' block. `button` is the fetch button for jobs not started yet."""
    if not jobs:
        return ""
    fetching = any(j["state"] == "fetching" for j in jobs)
    footer = (
        "This page updates itself every few seconds until the fetch is done."
        if fetching
        else 'Done: <a href="/">see it on the Overview</a>.'
        if all(j["state"] == "done" for j in jobs)
        else ""
    )
    budget = "".join(f'<p class="meta">{esc(line)}</p>' for line in budget_lines)
    return (
        f'<h2 id="new-tickers">New tickers</h2><div data-live="jobs">{summary(jobs)}{budget}'
        '<div class="jobs" role="status">'
        + "".join(_card(j) for j in jobs)
        + "</div>"
        + (button if any(j["state"] == "off" for j in jobs) else "")
        + f"<p class=sub>{footer} Everything fetched lands in the local store at once, so a "
        "ticker shows up on the Overview, in the Brief, on its own page and here without any "
        "further step.</p></div>"
    )
