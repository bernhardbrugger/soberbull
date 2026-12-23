"""A glossary, and the tooltips that point into it.

The pages say things in plain words, but a few terms cannot be avoided because the data carry
them: a 10b5-1 plan, beta, a volatility regime, Form 4. Each is defined here once, in one or two
sentences. `decorate` wraps the first mention of each term on a page in a small element whose
definition appears on hover, on keyboard focus and on a tap (CSS only: the dashboard sends no
scripts). The Glossary page lists every term with its definition. Nothing here changes data.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Term:
    id: str
    name: str  # as shown on the Glossary page
    pattern: str  # regex for the words that trigger the tooltip (case-insensitive)
    meaning: str  # one or two sentences, no jargon of its own
    example: str = ""


TERMS = (
    Term(
        "walk-forward",
        "Walk-forward test",
        r"walk-forward",
        "A way to test a guessing rule on the past without cheating: on each day the rule sees "
        "only the days before it and guesses that day, and the guesses are scored afterwards. "
        "Nothing it has not yet seen leaks in.",
    ),
    Term(
        "shuffled-history",
        "Shuffled history",
        r"shuffled (?:copies|histories|history)",
        "The same daily changes in random order. Any real pattern in time is gone, so a rule that "
        "scores as well on a shuffled history is only lucky; how often that happens is the luck "
        "figure.",
    ),
    Term(
        "baseline",
        "Baseline (tomorrow is like today)",
        r"tomorrow is like today|the baseline",
        "The plainest guess there is: the price tomorrow equals the price today, a change of "
        "zero. A fancier model is only worth something if it does better than this, on days it "
        "never saw.",
    ),
    Term(
        "rsi",
        "RSI",
        r"RSI(?:\(14\))?",
        "A number from 0 to 100 for how one-sided the last two weeks were: above 70 the price "
        "mostly rose (people call that overbought), below 30 it mostly fell (oversold). The "
        "words name a zone; they do not say the price will turn.",
    ),
    Term(
        "volatility-regime",
        "Volatility regime",
        r"volatility regimes?",
        "Whether the recent swings of a price are unusually large or small compared with its own "
        "history. A jumpy stretch can calm down again; it is a description, not a prediction.",
    ),
    Term(
        "volatility",
        "Volatility",
        r"volatility",
        "How much a price typically swings up and down. A stock with high volatility makes big "
        "daily moves in both directions; one with low volatility is steadier.",
        "20% a year means the price usually ends a year within about 20% of where it started.",
    ),
    Term(
        "z-score",
        "z-score (z)",
        r"z-(?:scores?|values?)",
        "A move measured in typical moves. z = 2 means the day's move was twice as big as this "
        "stock's usual daily move over the last 60 days. Beyond 2 is unusual; it is a "
        "description, not a signal.",
    ),
    Term(
        "beta",
        "Beta",
        r"beta",
        "How strongly a stock normally follows its benchmark. Beta 1 means it moves as much as the "
        "benchmark, 2 means twice as much, 0.5 half as much.",
    ),
    Term(
        "benchmark",
        "Benchmark",
        r"benchmarks?",
        "A yardstick the stock is compared with, usually an index or a fund for its sector (SPY "
        "for the US market, SMH for chips). It answers: did the stock move because everything "
        "moved?",
    ),
    Term(
        "abnormal-return",
        "Abnormal return",
        r"abnormal returns?",
        "The part of a move that the benchmark does not explain. If the market rose 1% and a "
        "stock that normally follows it fell 5%, the abnormal return is about −6%.",
    ),
    Term(
        "percentile",
        "Percentile",
        r"percentiles?",
        "A rank out of 100. A move at the 95th percentile was bigger than 95% of the earlier "
        "daily moves.",
    ),
    Term(
        "drawdown",
        "Drawdown",
        r"drawdowns?",
        "How far a price has fallen from its highest point so far. “19.6% below its 60-day "
        "high” is a drawdown of 19.6%.",
    ),
    Term(
        "correlation",
        "Correlation",
        r"correlations?",
        "How alike two prices move, from −1 to 1. Near 1 they rise and fall together; near 0 "
        "they ignore each other; below 0 they move opposite ways. Holding two stocks that move "
        "together is less diversified than it looks.",
    ),
    Term(
        "effective-positions",
        "Effective positions",
        r"effective positions?",
        "How many equal-sized holdings your portfolio behaves like. Ten stocks where one is "
        "half the money behave like fewer than ten.",
    ),
    Term(
        "event-study",
        "Event study",
        r"event stud(?:y|ies)",
        "A look at what a stock did after past events of one kind (an insider purchase, a "
        "filing), averaged over the events. With fewer than 8 events it says nothing.",
    ),
    Term(
        "p-value",
        "p-value",
        r"p-values?",
        "How often luck alone would give a result at least this strong. A small p (0.05 or less) "
        "is surprising, but ask enough questions and some will pass by chance.",
    ),
    Term(
        "ledger",
        "Ledger of looks",
        r"ledger(?: of looks)?",
        "The count of every study you ran. Each is a question you asked the data; the more you "
        "ask, the more answers look good by luck, so the ledger corrects for how many there were.",
    ),
    Term(
        "benjamini-hochberg",
        "Benjamini–Hochberg correction",
        r"Benjamini[-–]Hochberg",
        "A standard way to correct for asking many questions: it limits how many of the answers "
        "that survive are expected to be false alarms (here 5%).",
    ),
    Term(
        "exploratory-variant",
        "Exploratory variant",
        r"exploratory variants?",
        "A filter whose numbers you changed from the fixed preset. Every variant is another way "
        "to find something, so a match from the fifth variant means less than from the first.",
    ),
    Term(
        "dtw",
        "Similar past paths (DTW)",
        r"similar past (?:20-day )?paths?|\bDTW\b",
        "Dynamic time warping, a way to find stretches in the stock's own history whose shape "
        "looks like the last 20 days. What followed is shown as a description; the sample is "
        "tiny and it is never a forecast.",
    ),
    Term(
        "form-4",
        "Form 4",
        r"Form 4",
        "The report a company insider (an executive, a director, a large owner) must file with "
        "the US SEC within two business days of trading their company's shares. It is public.",
    ),
    Term(
        "10b5-1",
        "Rule 10b5-1 plan",
        r"10b5-1(?: plans?)?",
        "A trading plan an insider sets up in advance, with dates and amounts fixed. Sales under "
        "it are scheduled, so they say little about what the insider thinks now; a purchase or an "
        "unplanned sale is a choice.",
    ),
    Term(
        "open-market",
        "Open-market trade",
        r"open[- ]market",
        "A purchase or sale on the stock exchange with the person's own money. Awards, tax "
        "withholding and option exercises are not open-market trades and are left out.",
    ),
    Term(
        "8-k",
        "8-K",
        r"8-Ks?",
        "A report a US-listed company files when something important happens: results, a change "
        "of officers, a restatement, an acquisition. The title says which items it covers.",
    ),
    Term(
        "13f",
        "13F",
        r"13F",
        "A quarterly list of the shares a large investment firm owns. When a company files one "
        "about its own investments it is not news about the company.",
    ),
    Term(
        "10-k",
        "10-K and 10-Q",
        r"10-[KQ]",
        "A company's annual (10-K) and quarterly (10-Q) report, with its accounts.",
    ),
    Term(
        "tripwire",
        "Tripwire",
        r"tripwires?",
        "A condition you wrote down that should make you look at a thesis again: a price level, "
        "a loss from your entry, several insiders selling, a filing with certain words. "
        "A tripped tripwire says look again, never sell.",
    ),
    Term(
        "sentiment",
        "Provider sentiment",
        r"(?:provider )?sentiment",
        "A score a news provider gives a headline, from negative to positive. It is the "
        "provider's own opinion, not ours, and it is not a cause or a forecast.",
    ),
    Term(
        "yield-curve",
        "Yield curve",
        r"yield curve",
        "What the US government pays to borrow for different lengths of time. When short-term "
        "rates are higher than long-term ones the curve is “inverted”, which has often come "
        "before slowdowns, though not reliably.",
    ),
    Term(
        "sofr",
        "SOFR",
        r"SOFR",
        "The overnight interest rate banks pay to borrow cash against US Treasuries. Loans and "
        "contracts are priced off it.",
    ),
)

BY_ID = {t.id: t for t in TERMS}
_ALL = re.compile(
    "|".join(f"(?P<t{i}>(?<![\\w-])(?:{t.pattern})(?![\\w-]))" for i, t in enumerate(TERMS)),
    re.IGNORECASE,
)
# elements whose text is not decorated: forms, headings, links, code, quotes and the like
SKIP = {"svg", 
    "a", "abbr", "button", "code", "pre", "h1", "h2", "h3", "h4", "label", "option", "select",
    "summary", "textarea", "title", "style", "script", "blockquote", "th", "kbd",
}  # fmt: skip
_TAG = re.compile(r"(<[^>]+>)")
_NAME = re.compile(r"^<(/?)([a-zA-Z][a-zA-Z0-9]*)")


def tip(term: Term, shown: str) -> str:
    """The element that carries a definition: hover, focus (keyboard) or tap shows it."""
    meaning = term.meaning.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    return (
        f'<span class="term" tabindex="0" data-tip="{meaning}" '
        f'aria-label="{shown}: {meaning}">{shown}</span>'
    )


def decorate(html: str) -> str:
    """Wrap the first mention of each term in running text with its tooltip. Text inside links,
    headings, code, forms and existing tooltips is left alone, and so is everything between
    angle brackets."""
    used: set[int] = set()
    depth = 0
    in_term = False  # inside an existing tooltip: its text stays as it is
    out = []
    for token in _TAG.split(html):
        if token.startswith("<"):
            m = _NAME.match(token)
            if m and m.group(2).lower() in SKIP and not token.endswith("/>"):
                depth = max(0, depth - 1) if m.group(1) else depth + 1
            elif m and m.group(2).lower() == "span":
                if m.group(1):
                    in_term = False
                elif 'class="term"' in token:
                    in_term = True
            out.append(token)
            continue
        if depth or in_term or not token.strip():
            out.append(token)
            continue

        def wrap(match: re.Match[str]) -> str:
            index = int(match.lastgroup[1:])  # type: ignore[index]
            if index in used:
                return match.group(0)
            used.add(index)
            return tip(TERMS[index], match.group(0))

        out.append(_ALL.sub(wrap, token))
    return "".join(out)
