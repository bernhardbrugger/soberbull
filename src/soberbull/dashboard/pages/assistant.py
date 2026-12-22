"""Assistant: ask an AI about your own desk, with a say in what it may read."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import demo as demo_mod
from ... import envvars
from ...ai import chat as ai_chat
from ...ai import context as ai_context
from ...ai import providers, settings
from ...store import Store
from ...store import default_path as store_path
from ..assistant_view import conversation, disclosure, preview, scope_boxes, settings_form
from ..context import Context
from ..widgets import esc

SCOPE_KEYS = {key for key, _, _ in ai_context.SECTIONS}
MAX_QUESTION = 2000


def routes(ctx: Context) -> list[Route]:
    prov = ctx.prov
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    flash = ctx.flash
    read_form = ctx.read_form

    def chosen(values: list[str]) -> set[str]:
        return {v for v in values if v in SCOPE_KEYS}

    def current_chat(st: Store | None) -> str:
        override = getattr(ctx.app.state, "ai_chat", None)
        if override:
            return str(override)
        return (st.ai_last_chat() if st else None) or uuid.uuid4().hex

    async def assistant_page(
        request: Request, result: str = "", status: int = 200, asked: str = ""
    ):
        cfg = settings.config()
        saved = settings.load()
        key_states = {
            name: (envvars.source_of(name) or "not set") for name in providers.KEY_SETTINGS
        }
        messages: list[dict] = []
        pack_html = ""
        want = chosen(request.query_params.getlist("s"))
        exact = bool(request.query_params.get("exact"))
        question = request.query_params.get("q", asked)
        if store_path().exists():
            st = Store(store_path())
            try:
                messages = st.ai_messages(current_chat(st))
                if request.query_params.get("preview"):
                    try:
                        prof = prov.profile()
                    except ValueError as exc:
                        return page("Assistant", note(str(exc), "err"), "/assistant", 400)
                    pack = ai_context.build(
                        st, prof, datetime.now(UTC), want or set(), exact, question
                    )
                    pack_html = preview(pack, cfg)
                if not want and messages:  # the last question's choices are the next default
                    last = next((m for m in reversed(messages) if m["role"] == "user"), None)
                    if last and last.get("scope"):
                        want = set(last["scope"].split(","))
                        exact = "exact" in want
            finally:
                st.close()
        key_ok = cfg is None or not cfg.preset.key_setting or bool(providers.key_for(cfg))
        warn = (
            note(
                f"No key stored for {cfg.preset.name} yet. Add it on the Setup page "
                f"(setting {cfg.preset.key_setting}).",
                "err",
            )
            if cfg and not key_ok
            else ""
        )
        demo = (
            note("Demo: asking is switched off here. You can still preview what would be sent.")
            if demo_mod.is_demo()
            else ""
        )
        ask_form = (
            f'<form method="post" action="/assistant/ask" class="askform wide">{csrf()}'
            f'<label class="wide">Your question<textarea name="q" required '
            f'maxlength="{MAX_QUESTION}" placeholder="What needs my attention today, and why?">'
            f"{esc(question)}</textarea></label>"
            f"<fieldset><legend>What the assistant may read for this question</legend>"
            f"{scope_boxes(want, exact)}</fieldset>"
            f"<button{' disabled' if cfg is None else ''}>Ask</button> "
            f'<button class="ghost" formmethod="get" formaction="/assistant" name="preview" '
            f'value="1">Preview what would be sent</button></form>'
        )
        body = (
            "<h1>Assistant</h1>"
            '<p class="sub">Ask an AI about your own desk: the watchlist, your theses, the '
            "ledger, the collection logs. It describes and suggests; you decide. It can propose "
            "a ticker or a thesis draft, and nothing happens until you press the button.</p>"
            f"{flash(request)}{result}{disclosure(cfg)}{warn}{demo}"
            f'<h2>Conversation</h2><div class="chat">{conversation(csrf(), messages)}</div>'
            f"{ask_form}{pack_html}"
            '<form method="get" action="/analyze" class="askform"><label>Analyze a stock'
            '<input name="symbol" required maxlength="20" placeholder="for example NVDA" '
            'autocomplete="off"></label><button>Open the analysis</button></form>'
            f'<details class="src" id="provider"{" open" if cfg is None else ""}><summary>'
            "Provider and model"
            f"</summary>{settings_form(csrf(), saved, key_states, settings.share_notes())}</details>"
            '<form method="post" action="/assistant/new" class="inline">'
            f'{csrf()}<button class="ghost">Start a new conversation</button></form>'
            '<p class="meta">Nothing you ask is stored outside this machine by soberbull. '
            "A hosted provider receives it and may keep it. Statistics describe the past; the "
            "assistant's answers are not advice and not forecasts.</p>"
        )
        return page("Assistant", body, "/assistant", status)

    async def assistant_get(request: Request):
        return await assistant_page(request)

    async def assistant_settings(request: Request):
        data = await read_form(request)
        try:
            settings.save(
                data.get("provider", ""),
                data.get("model", ""),
                data.get("base_url", ""),
                notes=data.get("share_notes") == "1",
            )
        except ValueError as exc:
            return await assistant_page(request, note(str(exc), "err"), 400)
        return RedirectResponse("/assistant?msg=assistant-saved", status_code=303)

    async def assistant_new(request: Request):
        await read_form(request)
        ctx.app.state.ai_chat = uuid.uuid4().hex
        return RedirectResponse("/assistant", status_code=303)

    async def assistant_ask(request: Request):
        data = await read_form(request)
        form = await request.form()
        question = (data.get("q") or "").strip()
        want = chosen([str(v) for v in form.getlist("s")])
        exact = bool(data.get("exact"))
        if demo_mod.is_demo():
            return await assistant_page(
                request, note("Demo: asking is switched off.", "err"), 400, question
            )
        cfg = settings.config()
        if cfg is None:
            return await assistant_page(
                request, note("Choose a provider and model first.", "err"), 400, question
            )
        if not question or len(question) > MAX_QUESTION:
            return await assistant_page(
                request, note(f"Write a question of up to {MAX_QUESTION} characters.", "err"), 400
            )
        try:
            prof = prov.profile()
        except ValueError as exc:
            return await assistant_page(request, note(str(exc), "err"), 400, question)
        if not store_path().exists():
            return await assistant_page(
                request, note("Nothing is collected yet: the assistant has nothing to read.", "err"),
                400, question,
            )  # fmt: skip

        def work() -> tuple[str, str, str]:
            st = Store(store_path())
            try:
                chat_id = current_chat(st)
                history = [(m["role"], m["text"]) for m in st.ai_messages(chat_id)]
                pack = ai_context.build(st, prof, datetime.now(UTC), want, exact, question)
                reply, _clean, _props = ai_chat.ask(cfg, pack, history, question)
                scope = ",".join(sorted(want) + (["exact"] if exact else []))
                st.ai_add(chat_id, "user", question, scope=scope)
                st.ai_add(chat_id, "assistant", reply.text, cfg.provider, cfg.model)
                return chat_id, reply.text, scope
            finally:
                st.close()

        try:
            await asyncio.to_thread(work)
        except providers.AIError as exc:
            return await assistant_page(
                request, note(f"The assistant could not answer: {exc}.", "err"), 502, question
            )
        return RedirectResponse("/assistant#chat-end", status_code=303)

    return [
        Route("/assistant", assistant_get),
        Route("/assistant/settings", assistant_settings, methods=["POST"]),
        Route("/assistant/ask", assistant_ask, methods=["POST"]),
        Route("/assistant/new", assistant_new, methods=["POST"]),
    ]
