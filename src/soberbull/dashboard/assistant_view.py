"""The assistant page's parts: the disclosure, the setup, the conversation, the proposals.

Whether a question leaves this machine is said in a sentence at the top, and again next to the
Ask button, so it cannot be missed. AI text is labelled as the assistant's and set apart from
your own words.
"""

from __future__ import annotations

from urllib.parse import urlencode

from .. import demo as demo_mod
from ..ai import providers, settings
from ..ai.chat import Proposal, parse_proposals
from ..ai.context import EXACT, SECTIONS, Pack
from .widgets import chip, esc


def disclosure(cfg: providers.Config | None, here: bool = True) -> str:
    """Where the questions go, in one honest sentence. `here`: the provider can be chosen on
    this page; otherwise the sentence points to the Assistant page."""
    if cfg is None:
        where = "below" if here else 'on the <a href="/assistant">Assistant page</a>'
        return (
            '<div class="note" role="status">The assistant is off until you choose a provider '
            f"{where}. soberbull works fully without it.</div>"
        )
    if cfg.local:
        return (
            '<div class="note good" role="status"><b>On this machine.</b> '
            f"{esc(cfg.preset.name)} at {esc(cfg.host)}: your questions and the data you choose "
            "stay on this computer.</div>"
        )
    where = "another computer on your network" if cfg.host and not cfg.preset.base_url else ""
    return (
        '<div class="note err" role="status"><b>Not local anymore.</b> Your questions and the '
        f"data you tick below are sent to {esc(cfg.preset.name)} ({esc(cfg.host)}"
        f"{', ' + where if where else ''}) and are handled under that provider's terms. "
        "Use a model on this machine (Ollama or LM Studio) to keep everything here.</div>"
    )


def ai_missing(without: str) -> str:
    """What keeps the AI from being asked, as HTML with the place to fix it; empty when nothing
    does. `without` says what works anyway."""
    if demo_mod.is_demo():
        return f"Demo: asking an AI is switched off. {esc(without)}"
    cfg = settings.config()
    if cfg is None:
        return (
            'This needs an AI provider: <a href="/assistant#provider">choose one</a>. '
            f"{esc(without)}"
        )
    if cfg.preset.key_setting and not providers.key_for(cfg):
        return (
            f"No key is stored for {esc(cfg.preset.name)}: "
            f'<a href="/setup#key-{esc(cfg.preset.key_setting)}">add it in Setup</a>.'
        )
    return ""


def settings_form(
    csrf: str, saved: dict[str, str], key_states: dict[str, str], notes: bool = False
) -> str:
    """Provider, model and (for your own server) address. Keys are stored on Setup, not here."""
    opts = ""
    for p in providers.PRESETS.values():
        sel = " selected" if p.id == saved.get("provider") else ""
        opts += f'<option value="{esc(p.id)}"{sel}>{esc(p.name)}</option>'
    hints = "".join(
        f"<li><b>{esc(p.name)}</b>: {esc(p.model_hint)}"
        + (
            f" · key: {esc(key_states.get(p.key_setting, 'not set'))} "
            f'(<a href="/setup#key-{esc(p.key_setting)}">Setup</a>)'
            if p.key_setting
            else " · no key needed"
        )
        + "</li>"
        for p in providers.PRESETS.values()
    )
    return (
        f'<form method="post" action="/assistant/settings" class="askform">{csrf}'
        f"<label>Provider<select name=provider>{opts}</select></label>"
        f'<label>Model<input name="model" required maxlength="100" '
        f'value="{esc(saved.get("model", ""))}" placeholder="the model id" autocomplete="off">'
        "</label>"
        f'<label>Address (only for your own server)<input name="base_url" maxlength="200" '
        f'value="{esc(saved.get("base_url", ""))}" placeholder="http://localhost:11434/v1" '
        'autocomplete="off"></label>'
        '<label class="check wide"><input type="checkbox" name="share_notes" value="1"'
        f"{' checked' if notes else ''}> Include my notes about a stock in its analysis dossier"
        "</label>"
        '<p class="meta wide">Off by default. When on, the notes you wrote in a stock\'s basket '
        "(the newest ten) are part of the dossier on the analysis page, where you see them "
        "before anything is sent, and go to the provider with it. Theses, amounts and "
        "what you hold stay out either way.</p><button>Save</button></form>"
        '<p class="meta">Keys go into the vault on the Setup page, never into this file. '
        f'What each provider needs:</p><ul class="list">{hints}</ul>'
    )


def scope_boxes(chosen: set[str], exact: bool) -> str:
    """The sections the assistant may read, one checkbox each."""
    rows = ""
    for key, title, default in SECTIONS:
        on = (key in chosen) if chosen or exact else default
        rows += (
            f'<label class="check"><input type="checkbox" name="s" value="{esc(key)}"'
            f"{' checked' if on else ''}> {esc(title)}</label>"
        )
    ekey, etitle, _ = EXACT
    rows += (
        f'<label class="check"><input type="checkbox" name="{ekey}" value="1"'
        f"{' checked' if exact else ''}> {esc(etitle)}</label>"
    )
    return f'<div class="scope">{rows}</div>'


def proposal_cards(csrf: str, proposals: list[Proposal]) -> str:
    """Buttons for what the assistant proposed. Nothing is done until one is pressed."""
    out = ""
    for p in proposals:
        if p.kind == "add_ticker":
            out += (
                f'<form method="post" action="/portfolio/add" class="proposal">{csrf}'
                f'<input type="hidden" name="symbol" value="{esc(p.symbol)}">'
                '<input type="hidden" name="fetch" value="1">'
                '<input type="hidden" name="watchlist" value="portfolio">'
                f"<span>{chip('suggested', 'exp')} Add {esc(p.symbol)} to your watchlist and "
                "fetch its data</span><button>Add ticker</button></form>"
            )
        else:
            link = "/journal?" + urlencode(
                {"draft": "1", "symbol": p.symbol, "text": p.text, "rules": "\n".join(p.rules)}
            )
            rules = f" Tripwires: {esc(', '.join(p.rules))}." if p.rules else ""
            out += (
                f'<div class="proposal"><span>{chip("suggested", "exp")} A thesis draft for '
                f"{esc(p.symbol)}: “{esc(p.text[:160])}{'…' if len(p.text) > 160 else ''}”."
                f'{rules}</span><a class="button" href="{esc(link)}#new">Open it in the '
                "Journal to edit and write</a></div>"
            )
    return out


def conversation(csrf: str, messages: list[dict]) -> str:
    """Your questions and the assistant's answers, each labelled; proposals under the last answer."""
    if not messages:
        return (
            '<p class="sub">Nothing asked yet. Try: “What needs my attention today, and why?” '
            "or “Which of my tripwires is closest, and what would I check first?”</p>"
        )
    out = ""
    last = len(messages) - 1
    for i, m in enumerate(messages):
        if m["role"] == "user":
            out += f'<div class="msg you"><b>You</b><p>{esc(m["text"])}</p></div>'
            continue
        text, proposals = parse_proposals(m["text"])
        who = f"Assistant ({esc(m.get('provider') or '')}, {esc(m.get('model') or '')})"
        body = "".join(f"<p>{esc(par)}</p>" for par in text.split("\n\n") if par.strip())
        cards = proposal_cards(csrf, proposals) if i == last else ""
        out += (
            f'<div class="msg ai"><b>{who}</b><span class="meta"> · written by an AI, not '
            f"checked by soberbull</span>{body}{cards}</div>"
        )
    return out


def preview(pack: Pack, cfg: providers.Config | None) -> str:
    """The exact text a question would carry, with its size and where it would go."""
    dest = (
        "stays on this machine"
        if cfg and cfg.local
        else f"would be sent to {esc(cfg.preset.name) if cfg else 'the provider you choose'}"
    )
    cut = " Some sections were shortened to fit." if pack.cut else ""
    return (
        "<h2>What would be sent</h2>"
        f'<p class="sub">{pack.chars:,} characters (about {pack.tokens:,} tokens). It {dest}. '
        f"No key and no file path is part of it.{cut}</p>"
        f"<pre>{esc(pack.text)}</pre>"
    )
