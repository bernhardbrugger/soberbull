"""Journal: theses and tripwires, and the ledger of looks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import (
    journal,
)
from ...checks import check_symbol
from ...store import Store
from ...store import default_path as store_path
from ..context import Context
from ..desk.render import level_html
from ..journal_view import (
    attention_list,
    closed_table,
    glance_table,
    ledger_html,
    summary_sentence,
    thesis_body,
    tripwire_help_html,
)
from ..widgets import (
    chip,
    esc,
)


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    flash = ctx.flash
    read_form = ctx.read_form

    async def journal_page(request: Request, result: str = "", status: int = 200):
        try:
            prof = prov.profile()
        except ValueError as exc:
            return page("Journal", note(str(exc), "err"), "/journal", 400)
        now = datetime.now(UTC)
        have_store = store_path().exists()
        open_v, closed_v, looks, variants = [], [], [], 0
        if have_store:
            st = Store(store_path())
            try:
                open_v = journal.views(st, prof, now, "open")
                closed_v = journal.views(st, prof, now, "closed")
                looks = journal.ledger(st, now)
                since = (now - timedelta(days=journal.LEDGER_DAYS)).isoformat(timespec="seconds")
                variants = sum(1 for v in st.scan_variants_since(since) if v["exploratory"])
            finally:
                st.close()
        head = (
            '<div class="updaterow"><h1 class="grow">Journal</h1>'
            '<a class="button ghost" href="#new">Write a thesis</a></div>'
            '<p class="sub">Why you hold or watch a symbol, and what would make you look again.</p>'
        )
        how = (
            '<details class="src"><summary><b>How the journal works</b></summary>'
            "<p>Nothing you wrote can be edited later (add a note instead), and only evidence "
            "from after you wrote it counts, so hindsight cannot rewrite what you believed. Your "
            "words stay on this machine. It describes the past; it is not a forecast and not "
            "advice. A tripped tripwire says look again, not sell.</p></details>"
        )
        drafted = request.query_params.get("draft") == "1"
        pre_sym, pre_text, pre_rules = "", "", ""
        if drafted:
            try:
                pre_sym = check_symbol(request.query_params.get("symbol", ""))
            except ValueError:
                pre_sym = ""
            pre_text = request.query_params.get("text", "")[: journal.MAX_TEXT]
            pre_rules = request.query_params.get("rules", "")[:600]
        draft_note = (
            note(
                "This is a draft suggested by the assistant. Edit it until it is truly your "
                "view: once you write it, it is your thesis, in your words."
            )
            if drafted
            else ""
        )
        form = (
            f'<div class="src" id="new"><b>Write a thesis</b>{draft_note}'
            f'<form method="post" action="/journal/add" class="formgrid">{csrf()}'
            '<label>Symbol<input name="symbol" required maxlength="20" placeholder="MU" '
            f'value="{esc(pre_sym)}"></label>'
            '<label>Entry price<input name="entry" inputmode="decimal" '
            'placeholder="optional"></label>'
            '<label>Review by<input name="review" placeholder="2027-02-01, optional"></label>'
            '<label class="wide">Why do you hold or watch it?<textarea name="text" required '
            f'maxlength="{journal.MAX_TEXT}" placeholder="In your own words.">{esc(pre_text)}'
            "</textarea></label>"
            '<label class="wide">Tripwires, one per line<textarea name="rules" '
            'placeholder="below:70&#10;loss:20&#10;insider-sales:2&#10;filing:8-K">'
            f"{esc(pre_rules)}</textarea>"
            "</label><button>Write thesis</button></form>"
            f"{tripwire_help_html()}</div>"
        )
        cards = ""
        for v in open_v:
            chips = "".join(chip(f"tripped: {r.label}", "bad") for r in v.tripped)
            if v.overdue:
                chips += chip("review due", "bad")
            if v.held:
                chips += chip("held")
            cards += (
                f'<details class="src" id="t-{v.id}"{" open" if v.tripped or v.overdue else ""}>'
                f'<summary><b><a href="/s/{esc(v.symbol)}">{esc(v.symbol)}</a></b> #{v.id} · '
                f"{v.age_days} days {chips}</summary>"
                f"{thesis_body(v)}"
                f"<details><summary>The same as plain text</summary>"
                f"<pre>{esc(chr(10).join(journal.thesis_lines(v)))}</pre></details>"
                f'<form method="post" action="/journal/note" class="formgrid">{csrf()}'
                f'<input type="hidden" name="id" value="{v.id}">'
                '<label class="wide">Add a note (the thesis stays as written)'
                f'<textarea name="text" required maxlength="{journal.MAX_TEXT}"></textarea>'
                "</label><button>Add note</button></form>"
                f'<form method="post" action="/journal/close" class="formgrid">{csrf()}'
                f'<input type="hidden" name="id" value="{v.id}">'
                '<label>Exit price<input name="exit" inputmode="decimal" '
                'placeholder="optional; default: last close"></label>'
                '<label class="wide">What happened, what did you learn?'
                f'<textarea name="outcome" maxlength="{journal.MAX_TEXT}"></textarea></label>'
                '<button class="ghost">Close thesis</button></form></details>'
            )
        opened = (
            f'<h2>Open theses</h2><div class="src-grid one">{cards}</div>'
            if cards
            else note("No open theses yet. Write the first one below.")
        )
        done = ""
        if closed_v:
            score = journal.scorecard(closed_v)
            done = (
                "<h2>Closed theses</h2>"
                + (f'<p class="sub">{esc(" ".join(score))}</p>' if score else "")
                + closed_table(closed_v)
            )
        ledger = (
            "<h2>Ledger of looks</h2>"
            '<p class="sub">Every study you run counts as a question you asked. The more you '
            "ask, the more answers look good by luck; the ledger counts them and corrects for "
            "it.</p>" + ledger_html(looks, journal.LEDGER_DAYS, variants)
            if looks
            else ""
        )
        if not open_v and not closed_v:  # nothing yet: the first thing to do is the form
            body = f"{head}{result}{opened}{form}{ledger}{how}"
            return page("Journal", body, "/journal", status)
        glance = (
            glance_table(open_v) if open_v else note("No open theses. Write the next one below.")
        )
        body = (
            f"{head}{result}"
            f"{level_html(1)}"
            f'<div class="lead-card"><p>{esc(summary_sentence(open_v, len(closed_v)))}</p></div>'
            f"{glance}"
            f"{level_html(2)}{attention_list(open_v)}"
            f"{level_html(3)}{opened}<h2>New thesis</h2>{form}"
            f"{level_html(4)}{done}{ledger}{how}"
        )
        return page("Journal", body, "/journal", status)

    async def journal_get(request: Request):
        return await journal_page(request, flash(request))

    def optional_price(text: str, what: str) -> float | None:
        text = (text or "").strip().replace(",", ".")
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            raise ValueError(f"The {what} must be a number.") from None

    async def journal_add(request: Request):
        data = await read_form(request)
        try:
            prof = prov.profile()
            sym = check_symbol(data.get("symbol", ""))
            entry = optional_price(data.get("entry", ""), "entry price")
            held = prof.portfolio.positions.get(sym)
            if entry is None and held is not None and held.cost:
                entry = held.cost
            rules = [ln.strip() for ln in data.get("rules", "").splitlines() if ln.strip()]
            st = Store(store_path())
            try:
                journal.write_thesis(
                    st,
                    sym,
                    data.get("text", ""),
                    entry,
                    (data.get("review") or "").strip() or None,
                    rules,
                    datetime.now(UTC),
                )
            finally:
                st.close()
        except ValueError as exc:
            return await journal_page(request, note(str(exc), "err"), 400)
        return RedirectResponse("/journal?msg=thesis-added", status_code=303)

    async def journal_note(request: Request):
        data = await read_form(request)
        try:
            text = journal.clean_text(data.get("text", ""), "note")
            st = Store(store_path())
            try:
                if not st.add_thesis_note(int(data.get("id", "")), text):
                    raise ValueError("No such thesis.")
            finally:
                st.close()
        except ValueError as exc:
            return await journal_page(request, note(str(exc), "err"), 400)
        return RedirectResponse("/journal?msg=thesis-noted", status_code=303)

    async def journal_close(request: Request):
        data = await read_form(request)
        try:
            exit_price = optional_price(data.get("exit", ""), "exit price")
            st = Store(store_path())
            try:
                journal.close_thesis(
                    st,
                    prov.profile(),
                    int(data.get("id", "")),
                    exit_price,
                    data.get("outcome", ""),
                    datetime.now(UTC),
                )
            finally:
                st.close()
        except ValueError as exc:
            return await journal_page(request, note(str(exc), "err"), 400)
        return RedirectResponse("/journal?msg=thesis-closed", status_code=303)

    return [
        Route("/journal", journal_get),
        Route("/journal/add", journal_add, methods=["POST"]),
        Route("/journal/note", journal_note, methods=["POST"]),
        Route("/journal/close", journal_close, methods=["POST"]),
    ]
