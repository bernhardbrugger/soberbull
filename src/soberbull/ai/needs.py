"""What is still missing before an analysis can be written, as one short checklist.

Writing an analysis needs several separate things in several places: prices for the stock, an
AI provider and model, that provider's key in the vault and, for a fuller dossier, the Alpha
Vantage key and the company data it fetches. Each used to be named only where it failed. This
puts them in one list, in the order to do them, each with where to do it. Pure: it looks at
facts handed to it and changes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from .providers import Config


@dataclass(frozen=True)
class Need:
    label: str
    done: bool
    required: bool
    how: str  # what to do, in a few words
    href: str = ""  # where (a local path), empty when the step waits for another one


def analysis_needs(
    symbol: str,
    *,
    has_prices: bool,
    cfg: Config | None,
    key_ok: bool,
    alpha_key: bool,
    has_fundamentals: bool,
) -> list[Need]:
    """The steps for one stock, in the order to do them."""
    steps = [
        Need(
            f"Prices for {symbol}",
            has_prices,
            True,
            "Find it and fetch its prices",
            f"/search?q={symbol}",
        ),
        Need(
            "An AI provider and model",
            cfg is not None,
            True,
            "Choose them on the Assistant page",
            "/assistant",
        ),
    ]
    if cfg is None:
        steps.append(Need("The provider's key", False, True, "Comes after choosing the provider"))
    elif cfg.preset.key_setting:
        steps.append(
            Need(
                f"The {cfg.preset.name} key",
                key_ok,
                True,
                "Store it in the vault on the Setup page",
                f"/setup#key-{cfg.preset.key_setting}",
            )
        )
    steps += [
        Need(
            "The Alpha Vantage key, for company data",
            alpha_key,
            False,
            "Store it in the vault on the Setup page",
            "/setup#key-ALPHAVANTAGE_API_KEY",
        ),
        Need(
            "Company data fetched",
            has_fundamentals,
            False,
            "Press “Fetch company data” below"
            if alpha_key
            else "Needs the Alpha Vantage key first",
            "#actions" if alpha_key else "",
        ),
    ]
    return steps


def summary(needs: list[Need]) -> str:
    """One sentence on where things stand."""
    required = sum(not n.done for n in needs if n.required)
    optional = sum(not n.done for n in needs if not n.required)
    if required:
        word = "step is" if required == 1 else "steps are"
        return f"{required} {word} missing before the analysis can be written."
    if optional:
        word = "optional step" if optional == 1 else "optional steps"
        return f"Ready to write. {optional} {word} would make the dossier fuller."
    return "Everything is in place."
