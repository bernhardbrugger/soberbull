"""The AI's part in a hypothesis: wording, never judging.

It turns a guess in your own words into the fixed form the desk can test, or proposes guesses of
its own. It is told which stocks have data and how much, but no price, no weight, no thesis and
no result: an AI that saw the results would only propose what already fits. Its answer is read as
data: every field goes through the same checks as the form, and what fails them is dropped."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from ..analytics import hypothesis as hyp
from ..hypotheses import MAX_WORDS, Fact
from .providers import AIError, Config, chat, key_for

IDEAS = 3
MAX_TOKENS = 1200


@dataclass(frozen=True)
class Draft:
    guess: hyp.Guess
    words: str = ""  # why, or what was left out of your guess


class CannotTest(Exception):
    """The guess does not fit the fixed form; the message says why."""


def _range(n: hyp.Num) -> str:
    return f"{n.label.lower()}, {n.low:g} to {n.high:g}, usually {n.default:g}"


def vocabulary() -> str:
    out = []
    for k in hyp.KINDS.values():
        plain = k.plain.replace("{over}", "over n days").replace("{day}", "weekday n")
        nums = [f"{name} ({_range(v)})" for name, v in (("x", k.x), ("n", k.n)) if v]
        out.append(f'- "{k.id}": the stock {plain}' + (f"; {', '.join(nums)}" if nums else ""))
    return "\n".join(out)


def system() -> str:
    return f"""You help a retail trader write hypotheses that a program can test on past prices.
You only word the test. You never judge it, never predict, and never say what to buy or sell.
Every hypothesis has this form: when EVENT happens to SYMBOL, the stock does better or worse than
usual over the next HORIZON trading days.
Fields:
- "symbol": one of the symbols in the data section, nothing else.
- "event": one of the events below. "x" and "n" are its numbers; leave out what it does not take.
- "expect": "better" or "worse".
- "horizon": trading days afterwards, 1 to {hyp.MAX_HORIZON}.
- "against": "usual" (its own usual move) or "market" (its move minus the market's; only when the
  data section names a market for the symbol).
- "why": one short sentence in plain words.
Events:
{vocabulary()}
Answer with exactly one fenced block and nothing else:
```hypotheses
[{{"symbol": "ABC", "event": "fall", "x": 3, "n": 1, "expect": "better", "horizon": 5,
  "against": "usual", "why": "..."}}]
```"""


def facts_text(facts: list[Fact], done: list[str]) -> str:
    """Exactly what is sent about your desk: symbols and amounts of data, no result."""
    out = ["# Data"]
    for f in facts:
        events = ", ".join(f"{n} days with {k}" for k, n in f.events.items() if n)
        out.append(
            f"- {f.symbol}: {f.days} days of prices ({f.first} to {f.last}); "
            f"market: {f.market or 'none stored'}; {events or 'no dated events stored'}"
        )
    if done:
        out += ["", "# Already tested, do not repeat", *[f"- {s}" for s in done]]
    return "\n".join(out)


_BLOCK = re.compile(r"```(?:hypotheses|json)?\s*(.*?)```", re.S | re.I)


def _items(text: str) -> list[dict]:
    found = _BLOCK.search(text or "")
    try:
        raw = json.loads(found.group(1) if found else text)
    except (ValueError, TypeError):
        raise AIError("the answer did not have the expected shape") from None
    raw = [raw] if isinstance(raw, dict) else raw
    return [i for i in raw if isinstance(i, dict)] if isinstance(raw, list) else []


def read(text: str, facts: list[Fact]) -> tuple[list[Draft], list[str]]:
    """The drafts that pass every check, and why the others did not."""
    known = {f.symbol: f for f in facts}
    out: list[Draft] = []
    refused: list[str] = []
    for item in _items(text):
        if item.get("cannot"):
            refused.append(_short(item["cannot"]))
            continue
        sym = str(item.get("symbol", "")).strip().upper()
        try:
            if sym not in known:
                raise ValueError(f"no prices of {sym[:20] or 'the stock'} are stored")
            g = hyp.make(sym, str(item.get("event", "")), item.get("x"), item.get("n"),
                         str(item.get("expect", "")), item.get("horizon"),
                         str(item.get("against") or "usual"))  # fmt: skip
            needs_market = g.against == "market" or hyp.KINDS[g.kind].needs == "market"
            if needs_market and not known[sym].market:
                raise ValueError(f"no market prices are stored for {sym}")
        except ValueError as exc:
            refused.append(str(exc))
            continue
        if all((d.guess.key, d.guess.horizon) != (g.key, g.horizon) for d in out):
            out.append(Draft(g, _short(item.get("why"))))
    return out, refused


def _short(value: object) -> str:
    return " ".join(str(value or "").split())[:240]


def translate(cfg: Config, facts: list[Fact], words: str) -> Draft:
    """Your sentence in the fixed form. Raises CannotTest with the reason when it does not fit."""
    if not words.strip() or len(words) > MAX_WORDS:
        raise CannotTest(f"Write your guess in up to {MAX_WORDS} characters.")
    ask = (
        f"{facts_text(facts, [])}\n\n# The trader's guess\n{words.strip()}\n\n"
        "Put this guess into the form: one item, as close to their words as the form allows. In "
        '"why", say in one sentence what you had to choose or leave out, in the language of the '
        'guess. If it cannot be tested this way, answer with one item {"cannot": "the reason in '
        'one sentence, in the language of the guess"} in the block instead.'
    )
    reply = chat(cfg, system(), [{"role": "user", "content": ask}], key_for(cfg), MAX_TOKENS)
    drafts, refused = read(reply.text, facts)
    if not drafts:
        raise CannotTest(refused[0] if refused else "The AI found no way to test this guess.")
    return drafts[0]


def suggest(cfg: Config, facts: list[Fact], done: list[str]) -> list[Draft]:
    """A few guesses of the AI's own, before anyone has looked at a result."""
    ask = (
        f"{facts_text(facts, done)}\n\nPropose {IDEAS} different hypotheses worth testing here. "
        "Prefer ones with a reason why people might behave that way, events that happen often "
        "enough to give at least 20 cases in the stored days, and different kinds of events."
    )
    reply = chat(cfg, system(), [{"role": "user", "content": ask}], key_for(cfg), MAX_TOKENS)
    drafts, refused = read(reply.text, facts)
    fresh = [d for d in drafts if d.guess.sentence not in done][:IDEAS]
    if not fresh:
        raise AIError(refused[0] if refused else "the AI proposed nothing new that can be tested")
    return fresh
