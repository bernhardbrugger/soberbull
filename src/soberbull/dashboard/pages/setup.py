"""Setup: every source with its terms, keys into the vault, a Test button."""

from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import RedirectResponse
from starlette.routing import Route

from ... import demo as demo_mod
from ... import (
    envvars,
    keystore,
    readable,
    registry,
    setup_plain,
)
from ...connectors import ConnectorError
from ..context import Context
from ..parts import (
    SETTING_HELP,
    known_settings,
)
from ..probe import probe
from ..script_view import card_html
from ..widgets import (
    chip,
    esc,
)


def routes(ctx: Context) -> list[Route]:
    csrf = ctx.csrf
    page = ctx.page
    note = ctx.note
    flash = ctx.flash
    read_form = ctx.read_form
    source_state = ctx.source_state

    async def setup(request: Request, result: str = "", status: int = 200):
        names = sorted(
            known_settings(),
            key=lambda n: (list(SETTING_HELP).index(n) if n in SETTING_HELP else 99, n),
        )
        where = {n: envvars.source_of(n) for n in names}
        plain = [n for n in names if where[n] and where[n] != "vault"]

        def label(name: str) -> str:
            return SETTING_HELP.get(name, (name, ""))[0]

        caps = setup_plain.capabilities(label)
        can_do = ""
        for c in caps:
            kind = {"ready": "ok", "partly": "exp", "needs": "bad"}[c.state]
            word = {"ready": "ready", "partly": "partly", "needs": "needs setup"}[c.state]
            go = (
                f' <a href="#key-{esc(c.settings[0])}">set it up</a>'
                if c.settings and c.settings[0] in names
                else ""
            )
            can_do += f"<li>{chip(word, kind)} <b>{esc(c.title)}</b> {esc(c.detail)}{go}</li>"
        can_do = (
            f'<h2>What you can do</h2><div class="lead-card"><ul class="lead">{can_do}</ul></div>'
        )

        cards = ""
        for name in sorted(names, key=lambda n: bool(where[n])):  # what is missing comes first
            text, hint = SETTING_HELP.get(name, (name, ""))
            form = (
                f'<form method="post" action="/setup/key" class="f">{csrf()}'
                f'<input type="hidden" name="name" value="{esc(name)}">'
                f"<label>{'New value' if where[name] == 'vault' else 'Paste it here'} "
                f'(it is not shown again)<input type="password" name="value" '
                f'autocomplete="off" required placeholder="paste, then save"></label>'
                f"<button>{'Replace value' if where[name] == 'vault' else 'Store in vault'}"
                "</button></form>"
            )
            rm = (
                f'<form method="post" action="/setup/key/remove">{csrf()}'
                f'<input type="hidden" name="name" value="{esc(name)}">'
                f'<button class="ghost">Remove from vault</button></form>'
                if where[name] == "vault"
                else ""
            )
            todo = "" if where[name] else " todo"
            shadow = (
                '<p class="hint">The vault holds a copy, but this setting is also set in your '
                "environment and that one wins. Remove it, then restart soberbull. On Windows: "
                f"<code>reg delete HKCU\\Environment /v {esc(name)} /f</code> in a terminal "
                "(or Edit the environment variables for your account); on macOS or Linux, delete "
                "the <code>export</code> line from your shell profile.</p>"
                if where[name] not in (None, "vault") and envvars.in_vault(name)
                else ""
            )
            cards += (
                f'<div class="src{todo}" id="key-{esc(name)}"><div class="head"><div>'
                f"<h4>{esc(text)}</h4>"
                f'<div class="meta">{esc(name)}</div></div>{source_state(name)}</div>'
                f"<p class=hint>{esc(hint)}</p>"
                f'<p class="meta">Unlocks: {esc(setup_plain.key_unlocks(name))}.</p>'
                f"{shadow}{form}{rm}</div>"
            )
        moved = (
            note(
                f"{len(plain)} value(s) are only stored as plain text in your environment "
                f"({', '.join(label(n) for n in plain)}). Move them into the vault with "
                "`soberbull keys import-env`."
            )
            if plain
            else ""
        )
        stored_in = (
            f"A key is saved in {keystore.backend_label()} (your computer's own password store) "
            "and is never shown on any page."
            if keystore.available()
            else "Values are never shown on any page."
        )
        keys = (
            '<h2 id="keys">Keys and contact</h2>'
            f"<p class=sub>Only needed for the things marked above. {esc(stored_in)}</p>"
            + moved
            + f'<div class="src-grid">{cards}</div>'
            + '<h2 id="scripts">Your own scripts</h2>'
            + f'<div class="src-grid">{card_html()}</div>'
        )

        groups = ""
        for kind in registry.KINDS:
            items = registry.specs(kind)
            if not items:
                continue
            ok = sum(1 for s in items if not registry.missing_settings(s))
            tiles = ""
            for s in items:
                miss = registry.missing_settings(s)
                found = sorted({envvars.source_of(n) or "" for n in s.needs} - {""})
                state = (
                    chip("needs " + " and ".join(label(n) for n in miss), "bad")
                    if miss
                    else chip("ready" + (f" ({', '.join(found)})" if found else ""), "ok")
                )
                exp = (
                    '<span title="Built from the documented format; not yet run against the '
                    f'live service.">{chip("experimental", "exp")}</span>'
                    if s.status != "works"
                    else ""
                )
                test = (
                    f'<form method="post" action="/setup/test">{csrf()}'
                    f'<input type="hidden" name="kind" value="{esc(s.kind)}">'
                    f'<input type="hidden" name="id" value="{esc(s.id)}">'
                    f'<button class="ghost" {"disabled" if miss else ""}>'
                    "Test with one small request</button></form>"
                )
                tiles += (
                    f'<div class="src{" todo" if miss else ""}"><div class="head">'
                    f"<h4>{esc(setup_plain.display(s.id))}</h4>"
                    f"<div>{state} {exp}</div></div><p>{esc(s.title)}</p>"
                    f"<details><summary>terms and limits</summary><p>{esc(s.terms)}</p>"
                    f"<p>{esc(s.limits)}</p></details>{test}</div>"
                )
            groups += (
                f"<h3>{esc(setup_plain.HEADINGS.get(kind, kind))} "
                f"<span class=count>{ok} of {len(items)} ready</span></h3>"
                f'<div class="src-grid">{tiles}</div>'
            )
        vault_note = (
            ""
            if keystore.available()
            else note(
                "Keys cannot be saved from this page because this computer has no secure "
                'password store available to soberbull. Install it with pip install "soberbull[keys]" '
                "or set the values as environment variables. Until then, sources that need a key "
                "stay marked as not set.",
                "err",
            )
        )
        next_step = ""
        stored_name = request.query_params.get("name", "")
        if request.query_params.get("msg") == "stored" and stored_name in names:
            next_step = (
                f'<div class="note good"><b>{esc(label(stored_name))} is saved.</b> '
                f"It unlocks: {esc(setup_plain.key_unlocks(stored_name))}. Now "
                '<a href="#sources">test one below</a> or <a href="/portfolio">add a ticker</a>'
                " — its prices, news and filings are fetched right away.</div>"
            )
        body = (
            f"<h1>Setup</h1><p class=sub>{esc(setup_plain.summary(caps))}</p>"
            f"{flash(request)}{result}{vault_note}{next_step}{can_do}{keys}"
            "<h2>All sources</h2><p class=sub>Every source soberbull can read, with what it "
            "costs and what you agree to. Test one to see that it answers.</p>"
            f'<div id="sources">{groups}</div>'
        )
        return page("Setup", body, "/setup", status)

    async def setup_get(request: Request):
        return await setup(request)

    async def setup_test(request: Request):
        data = await read_form(request)
        if demo_mod.is_demo():
            return await setup(request, note("Demo: live tests are switched off.", "err"), 400)
        try:
            spec = registry.get(data.get("kind", ""), data.get("id", ""))
            msg = await asyncio.to_thread(probe, spec)
            result = note(f"{setup_plain.display(spec.id)}: {msg}", "good")
        except (ConnectorError, ValueError) as exc:
            result = note(f"The test did not work. {readable.failure_words(str(exc))}", "err")
        except Exception as exc:  # a source must not take the dashboard down
            result = note(
                f"The test did not work: an unexpected error ({type(exc).__name__}).", "err"
            )
        return await setup(request, result)

    async def key_set(request: Request):
        data = await read_form(request)
        name = data.get("name", "")
        if name not in known_settings():
            return await setup(request, note("Unknown setting.", "err"), 400)
        try:
            keystore.put(name, data.get("value", ""))
        except keystore.KeystoreError as exc:
            return await setup(request, note(str(exc), "err"), 400)
        code = "stored-shadowed" if envvars.shadowed(name) else "stored"
        return RedirectResponse(f"/setup?msg={code}&name={name}#key-{name}", status_code=303)

    async def key_remove(request: Request):
        data = await read_form(request)
        name = data.get("name", "")
        if name not in known_settings():
            return await setup(request, note("Unknown setting.", "err"), 400)
        try:
            keystore.remove(name)
        except keystore.KeystoreError as exc:
            return await setup(request, note(str(exc), "err"), 400)
        return RedirectResponse(f"/setup?msg=removed&name={name}#keys", status_code=303)

    return [
        Route("/setup", setup_get),
        Route("/setup/test", setup_test, methods=["POST"]),
        Route("/setup/key", key_set, methods=["POST"]),
        Route("/setup/key/remove", key_remove, methods=["POST"]),
    ]
