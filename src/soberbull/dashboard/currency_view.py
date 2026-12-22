"""Currency on the Portfolio page: the choice of the currency everything is shown in, the choice of
the currency one position is quoted in, and the sentences that say how a conversion was done."""

from __future__ import annotations

from .. import fx
from ..analytics.portfolio import PortfolioView, conversion_words
from .widgets import esc

BASE_CHOICES = ("EUR", *fx.ECB_CURRENCIES)
NAMES = {
    "EUR": "Euro", "USD": "US dollar", "GBP": "Pound sterling", "CHF": "Swiss franc",
    "JPY": "Japanese yen", "CAD": "Canadian dollar", "AUD": "Australian dollar",
    "GBX": "British pence", "SEK": "Swedish krona", "NOK": "Norwegian krone",
    "DKK": "Danish krone", "PLN": "Polish zloty", "CZK": "Czech koruna", "HKD": "Hong Kong dollar",
}  # fmt: skip


def _label(code: str) -> str:
    return f"{code} · {NAMES[code]}" if code in NAMES else code


def select(name: str, chosen: str, choices: tuple[str, ...], auto: str = "") -> str:
    """A currency drop-down. `auto` adds a first entry that stores nothing (the guess)."""
    options = (
        f'<option value=""{" selected" if not chosen else ""}>{esc(auto)}</option>' if auto else ""
    )
    options += "".join(
        f'<option value="{c}"{" selected" if c == chosen else ""}>{esc(_label(c))}</option>'
        for c in choices
    )
    return f'<select name="{name}" aria-label="Currency">{options}</select>'


def quoted_in(symbol: str, explicit: str | None) -> str:
    """The currency a position is quoted in, and whether it was set or guessed."""
    return f"{explicit} (set)" if explicit else f"{fx.guess(symbol)} (guessed)"


def position_select(chosen: str | None, symbol: str) -> str:
    """The choice on the add and manage forms: automatic (the guess) or one currency."""
    auto = f"Automatic ({fx.guess(symbol) if symbol else 'by symbol'})"
    return select("currency", chosen or "", fx.CHOICES, auto)


def currency_box(csrf: str, base: str) -> str:
    return (
        f'<details class="src" id="currency"><summary><b>Currency: everything is shown in '
        f"{esc(base)}</b></summary>"
        f'<form method="post" action="/portfolio/currency" class="formgrid">{csrf}'
        f"<label>Show values and totals in{select('currency', base, BASE_CHOICES)}</label>"
        "<button>Change currency</button></form>"
        '<p class="sub">Each position is converted from the currency its price is quoted in with '
        "the ECB's euro reference rates (free, one rate a day; the last known rate on days the "
        "ECB does not publish). The currency a position is quoted in is guessed from its symbol "
        "(<code>SAP.DEX</code> euro, <code>.LON</code> pence, otherwise US dollars) and can be "
        "set by hand under Manage positions. The gain against your cost stays the one in the "
        "stock's own currency: the exchange rate on the day you bought is not known.</p></details>"
    )


def conversion_note(view: PortfolioView, base: str) -> str:
    """Under the headline: how the numbers were converted, or only where to change the currency."""
    if view.conversions:
        text = esc(conversion_words(view, base))
    else:
        text = f"Shown in {esc(base)}."
    link = '<a href="/portfolio?open=manage#currency">Change currency</a>'
    return f'<p class="meta">{text} {link}</p>'


def unconverted_note(view: PortfolioView, base: str) -> str:
    if not view.unconverted:
        return ""
    return (
        f"No exchange rate stored yet for {', '.join(view.unconverted)} (quoted in another "
        f"currency than {base}): left out until the ECB's rates are fetched."
    )
