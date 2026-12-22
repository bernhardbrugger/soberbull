"""Your own scripts in the lab: the switch, the list, the button on a lab page and the verdict."""

from __future__ import annotations

from .. import lab_scripts, script_runner
from ..readable import signed
from ..script_report import ScriptReport
from .lab_view import backtest_chart
from .widgets import chip, esc

WARNING = (
    "A script is code, and it runs as you on this machine: it can read your files and use the "
    "network, and nothing here can stop that. soberbull gives it a fresh empty folder with one "
    f"file of prices, no keys, no input and {script_runner.TIMEOUT} seconds, and judges what it "
    "answers. Only run code you wrote or trust, and never paste in a script from someone you do "
    "not know."
)

EXAMPLE = """import json
import pandas as pd

prices = pd.read_csv("prices.csv", index_col=0)  # date, open, high, low, close, volume
average = prices["close"].rolling(100).mean()
holding = (prices["close"] > average).astype(int).tolist()  # 1 = hold, 0 = stay out
print(json.dumps({"positions": holding, "note": "above the 100-day average"}))
"""

CONTRACT = (
    "<li>It reads <code>prices.csv</code>: one row per stored day, oldest first.</li>"
    '<li>It prints one JSON object, <code>{"positions": [...]}</code>, with a 1 (hold) or 0 '
    "(stay out) for every row: the position it takes at that day's close. Only days up to that "
    "close may be used.</li>"
    "<li>soberbull then judges it exactly as it judges the six rules: after 0.1% per switch, "
    "against buying and holding, against random timing, in both halves of the period, and "
    "counting every script and every edit you have tried on that symbol.</li>"
    "<li>It is run again on shorter histories: if its answer for the same days changes, it "
    "looked ahead or it is not repeatable, and it cannot count as held up.</li>"
    "<li>Pictures and anything else it prints are ignored.</li>"
)


def card_html() -> str:
    """The Setup card: where the switch lives, and what it is now."""
    from .. import demo

    if demo.is_demo():
        state, text = chip("off in the demo"), "The demo runs no code of yours."
    elif lab_scripts.enabled():
        state, text = chip("on", "ok"), "Scripts you saved can be run on a stock's lab page."
    else:
        state, text = chip("off"), "Nothing of yours runs. Switch it on to test your own ideas."
    return (
        '<div class="src" id="lab-scripts"><div class="head"><div><h4>Your own scripts (lab)</h4>'
        f'<div class="meta">Python you wrote, judged by the lab</div></div>{state}</div>'
        f'<p class="hint">{esc(text)}</p><p class="hint">{esc(WARNING)}</p>'
        '<p class="updaterow"><a class="button" href="/lab/scripts">Manage scripts</a></p></div>'
    )


def _switch(csrf: str, on: bool) -> str:
    if on:
        return (
            f'<form method="post" action="/lab/scripts/switch">{csrf}'
            '<input type="hidden" name="on" value="0"><button class="ghost">Switch scripts off'
            "</button></form>"
        )
    return (
        f'<form method="post" action="/lab/scripts/switch" class="f">{csrf}'
        '<input type="hidden" name="on" value="1">'
        '<label class="check"><input type="checkbox" name="understood" value="yes" required> '
        "I understand that a script runs as me, with my files and the network within its reach."
        "</label><button>Switch scripts on</button></form>"
    )


def manage_html(csrf: str, scripts: list[lab_scripts.Script], demo: bool) -> str:
    on = lab_scripts.enabled()
    status = chip("off in the demo") if demo else chip("on", "ok") if on else chip("off")
    out = (
        '<div class="updaterow"><h1 class="grow">Your scripts in the lab</h1>'
        '<a class="button ghost" href="/setup#lab-scripts">Setup</a></div>'
        '<p class="sub">Write your own idea for when to hold a stock, and let the lab judge it '
        f"as it judges its own rules. Scripts are {status}.</p>"
        f'<div class="note err" role="note"><b>Read this first.</b> {esc(WARNING)}</div>'
    )
    if demo:
        return out + '<p class="sub">Scripts are switched off in the demo.</p>'
    out += _switch(csrf, on)
    if not on:
        return out
    out += (
        '<h2>Add a script</h2><form method="post" action="/lab/scripts/save" '
        f'enctype="multipart/form-data" class="f stackf">{csrf}'
        '<label>A file (.py, at most 64 KB)<input type="file" name="file" accept=".py,text/x-python">'
        '</label><label>Or paste the code<textarea name="code" rows="10" spellcheck="false" '
        'placeholder="import json&#10;..."></textarea></label>'
        "<label>Name (letters, digits, dashes; taken from the file when empty)"
        '<input name="name" maxlength="40" autocomplete="off"></label>'
        "<button>Save script</button></form>"
        f'<details class="src"><summary><b>What a script has to do</b></summary><ul class="list">'
        f'{CONTRACT}</ul><p class="meta">An example:</p><pre>{esc(EXAMPLE)}</pre></details>'
        "<h2>Your scripts</h2>"
    )
    if not scripts:
        return out + '<p class="sub">None yet.</p>'
    items = "".join(
        f'<li class="hit"><div class="who"><b>{esc(s.name)}</b>'
        f'<span class="nm">{s.size / 1024:.1f} KB · version {esc(s.sha)}</span></div>'
        f'<div class="acts"><form method="post" action="/lab/scripts/delete">{csrf}'
        f'<input type="hidden" name="name" value="{esc(s.name)}">'
        f'<button class="ghost" aria-label="Delete script {esc(s.name)}">Delete</button></form>'
        "</div></li>"
        for s in scripts
    )
    return out + f'<ul class="hits">{items}</ul>'


def section_html(csrf: str, symbol: str, scripts: list[lab_scripts.Script], demo: bool) -> str:
    """The part of a lab page that offers your scripts, or says why not."""
    head = "<h2>Your own scripts</h2>"
    if demo:
        return head + '<p class="sub">Scripts are switched off in the demo.</p>'
    if not lab_scripts.enabled():
        return (
            head + '<p class="sub">Test your own idea for when to hold, judged like the rules '
            'above. It is off until you switch it on on the <a href="/lab/scripts">scripts page</a>.</p>'
        )
    if not scripts:
        return head + '<p class="sub">No script saved yet. <a href="/lab/scripts">Add one</a>.</p>'
    items = "".join(
        f'<li class="hit"><div class="who"><b>{esc(s.name)}</b>'
        f'<span class="nm">version {esc(s.sha)}</span></div><div class="acts">'
        f'<form method="post" action="/lab/{esc(symbol)}/run">{csrf}'
        f'<input type="hidden" name="name" value="{esc(s.name)}">'
        f"<button>Run on {esc(symbol)}</button></form></div></li>"
        for s in scripts
    )
    return (
        head + f'<p class="sub">Each run starts your code on this stock\'s stored prices and '
        f"takes up to a minute or two. {esc(WARNING)}</p>"
        f'<ul class="hits">{items}</ul><p class="meta"><a href="/lab/scripts">Manage scripts</a>'
        "</p>"
    )


def result_html(rep: ScriptReport, looks: int) -> str:
    sym, name = esc(rep.symbol), esc(rep.name)
    out = f"<h2>Your script '{name}' on {sym}</h2>"
    if rep.gap:
        return out + f'<div class="note"><b>What is missing</b><p>{esc(rep.gap)}</p></div>'
    c = rep.checked
    if c is None or c.answer.positions is None:
        why = c.answer.error if c else "It did not run."
        return out + f'<div class="note err" role="status"><b>No answer.</b> {esc(why)}</div>'
    o, b = rep.outcome, rep.backtest
    if o is None or b is None:
        return out + '<div class="note err">Too few days to judge.</div>'
    if c.moved or c.second_error:
        reason = (
            f"On {c.moved} day(s) its answer changed when later days were taken away (cuts of "
            f"{', '.join(str(x) for x in c.cuts)} days): it looks ahead, or it is not repeatable "
            "(a random number without a fixed seed). It cannot count as held up."
            if c.moved
            else f"A shorter run failed ({c.second_error}), so it could not be checked."
        )
        check = f'<div class="note err" role="status"><b>Not clean.</b> {esc(reason)}</div>'
    else:
        check = (
            '<p class="meta">Checked: when the last '
            f"{', '.join(str(x) for x in c.cuts)} days were taken away, its answer for the days "
            "left did not change. That rules out most peeking, not all of it.</p>"
        )
    verdict = chip("held up", "ok") if rep.holds else chip("no edge shown")
    halves = "ahead in both halves" if all(o.halves) else "not ahead in both halves"
    luck = 1.0 if o.luck is None else o.luck
    card = (
        '<ul class="hits"><li class="hit"><div class="who">'
        f"<b>{esc(b.hold.name)}</b>"
        f"{chip(f'total {signed(b.hold.total * 100, 0)}%')}"
        f"{chip(f'worst fall {b.hold.worst_fall * 100:.0f}%')}</div></li>"
        f'<li class="hit"><div class="who"><b>{name}</b>'
        f"{chip(f'total {signed(o.total * 100, 0)}%')}"
        f"{chip(f'worst fall {o.worst_fall * 100:.0f}%')}"
        f"{chip(f'in the market {o.time_in * 100:.0f}% of days')}{chip(f'{o.switches} switches')}"
        f"{chip(f'random timing as good {luck * 100:.1f}%')}{chip(halves)}</div>"
        f'<div class="acts">{verdict}</div></li></ul>'
    )
    said = f'<p class="sub">Your script says: {esc(c.answer.note)}</p>' if c.answer.note else ""
    adj = o.adjusted if o.adjusted is not None else 1.0
    method = (
        f'<p class="meta">{b.days} days ({b.first:%Y-%m-%d} to {b.last:%Y-%m-%d}), after 0.1% per '
        f"switch. Luck: {luck * 100:.1f}% of random placements of the same days in and out did "
        f"as well; {rep.trials} thing(s) tried on {sym} so far (every script and every edit "
        f"counts), so {adj * 100:.0f}% after counting. It held up only if it earned more than "
        "buying and holding, was ahead in both halves, stayed clean in the check above, and that "
        "last figure is under 5%. One history, once: a fact about the past, not a promise. "
        f"It ran for {c.answer.seconds:.1f} seconds. {looks} new look(s) went into your ledger "
        "of looks.</p>"
    )
    return (
        out
        + said
        + card
        + backtest_chart(rep, ("your script", "your script, held up"))
        + check
        + method
    )
