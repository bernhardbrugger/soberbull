"""Which industries to follow: proposes them from the SEC industry codes of your stocks and writes
your choice into the profile.

A code like 3674 comes with an official name ("Semiconductors & Related Devices") that no headline
uses. The table below gives the common ones a plain name and a search text; any other code falls
back to the first words of its official name. Both are only a start: you can change the text.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import onboard
from . import profile as profile_mod
from .collector import watched
from .profile import ProfileError

MAX_ASKED = 40  # stocks looked up at the SEC in one go, one small request each

# SIC code -> (name in the profile, words of which a headline must name one)
PLAIN = {
    "1000": ("metal-mining", "mining, copper, iron ore"),
    "1040": ("gold-mining", "gold mining, gold miner, bullion"),
    "1311": ("oil-and-gas", "crude oil, oil prices, OPEC, natural gas"),
    "2080": ("beverages", "beverage, soft drink, brewer"),
    "2834": ("pharma", "drugmaker, pharmaceutical, drug prices, FDA"),
    "2836": ("biotech", "biotech, gene therapy, FDA"),
    "2911": ("oil-refining", "refinery, refiner, fuel prices"),
    "3571": ("computers", "smartphone, laptop, personal computer"),
    "3572": ("data-storage", "data storage, flash memory, hard drive"),
    "3576": ("network-equipment", "network equipment, telecom equipment, data center"),
    "3674": ("semiconductors", "semiconductor, chip, chipmaker"),
    "3711": ("car-makers", "carmaker, automaker, electric vehicle"),
    "3721": ("aircraft", "aircraft, planemaker, jet orders"),
    "3841": ("medical-devices", "medical device, medtech"),
    "4512": ("airlines", "airline, air travel, jet fuel"),
    "4813": ("telecoms", "telecom, broadband, mobile operator"),
    "4911": ("electric-utilities", "power grid, electricity, utilities"),
    "5812": ("restaurants", "restaurant, fast food"),
    "5961": ("online-retail", "online retail, e-commerce, online shopping"),
    "6021": ("banks", "banking, lender, bank rules"),
    "6022": ("banks", "banking, lender, bank rules"),
    "6211": ("brokers", "investment bank, brokerage, Wall Street"),
    "6331": ("insurers", "insurer, reinsurance, insurance"),
    "6798": ("real-estate-trusts", "commercial real estate, REIT, office vacancy"),
    "7372": ("software", "software, cloud computing"),
}


@dataclass(frozen=True)
class Proposal:
    name: str
    query: str
    symbols: tuple[str, ...]  # the ones to write: with an existing industry also its present ones
    new: tuple[str, ...]  # the ones that are not followed yet
    official: str  # "Semiconductors & Related Devices (SIC 3674)"
    exists: bool = False


def label(name: str) -> str:
    """`gold-mining` -> "Gold mining"."""
    words = name.replace("-", " ").replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def key_of(text: str) -> str:
    """A name a person typed as a profile key: "Gold mining" -> `gold-mining`."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")


def plain(code: str, official: str) -> tuple[str, str]:
    """(name, search text) for an industry code."""
    if code in PLAIN:
        return PLAIN[code]
    words = re.sub(r"[^\w ]+", " ", re.split(r"[,&(\-/]", official)[0]).split()
    first = " ".join(words).lower()[:40].strip()
    return (key_of(first), first) if len(first) >= 3 else (f"sic-{code}", "industry")


def stocks(prof: profile_mod.Profile) -> list[str]:
    """The stocks to look up, held ones first. Coins have no industry."""
    names = dict.fromkeys([*prof.portfolio.positions, *watched(prof)])
    return [s for s in names if not onboard.is_crypto(s)][:MAX_ASKED]


def propose(prof: profile_mod.Profile, source, ask: bool = False) -> list[Proposal]:
    """The industries of your stocks you do not follow yet. Without `ask` only from stored
    answers, which costs no request."""
    covered = {s for w in prof.industries.values() for s in w.symbols}
    groups: dict[tuple[str, str], list[str]] = {}
    official: dict[tuple[str, str], str] = {}
    for sym, found in source.codes([s for s in stocks(prof) if s not in covered], ask).items():
        if found is None:
            continue
        code, words = found
        key = plain(code, words)
        groups.setdefault(key, []).append(sym)
        official.setdefault(key, f"{words} (SIC {code})")
    out = []
    for (name, query), new in groups.items():
        has = prof.industries.get(name)
        now = has.symbols if has else ()
        out.append(
            Proposal(name, has.query if has else query, (*now, *new), tuple(new),
                     official[(name, query)], has is not None)
        )  # fmt: skip
    return sorted(out, key=lambda p: -len(p.new))


def text(found: list[Proposal]) -> str:
    """The proposals as plain text, for the terminal."""
    if not found:
        return "The SEC names no further industry for your stocks."
    out = ["Industries of your stocks (the search text is a proposal, change it as you like)", ""]
    for p in found:
        out.append(f"  {label(p.name)}: {', '.join(p.new)}; SEC: {p.official}")
        out.append(
            f'    soberbull industries --add {p.name} --query "{p.query}" '
            f"--symbols {','.join(p.symbols)}"
        )
    return "\n".join(out)


# ── the lines in the profile ──────────────────────────────────────────────────────────────────


def _block(lines: list[str], name: str) -> tuple[int, int] | None:
    """Where `[industries.name]` starts and where the next table starts."""
    head = re.compile(rf'^\s*\[industries\.(?:{re.escape(name)}|"{re.escape(name)}")\]', re.I)
    start = next((i for i, line in enumerate(lines) if head.match(line)), None)
    if start is None:
        return None
    stop = (i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("["))
    return start, next(stop, len(lines))


def _write(path: Path, original: str, text: str) -> Path:
    """Write the file; when the result is not a valid profile it is put back as it was."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        profile_mod.parse(text, path)
    except ProfileError:
        path.write_text(original, encoding="utf-8") if original else path.unlink()
        raise
    return path


def _read(path: str | Path | None) -> tuple[Path, str, profile_mod.Profile]:
    p = Path(path) if path else profile_mod.default_path()
    original = p.read_text(encoding="utf-8-sig") if p.exists() else ""
    return p, original, profile_mod.parse(original, p) if original else profile_mod.Profile()


def _own_lines(lines: list[str], start: int, end: int, name: str, p: Path) -> dict[str, int]:
    """The line of `query` and of `symbols`; a list over several lines is left to its owner."""
    at = {}
    for i in range(start + 1, end):
        m = re.match(r"\s*(query|symbols)\s*=", lines[i])
        if m:
            if m.group(1) == "symbols" and "]" not in lines[i].split("#")[0]:
                raise ProfileError(f"{name}: edit it in {p}; its list runs over several lines")
            at[m.group(1)] = i
    return at


def save(name: str, query: str, symbols: list[str], path: str | Path | None = None) -> Path:
    """Add an industry or change its search text and stocks. Every other line stays as it is."""
    key = key_of(name)
    if not key:
        raise ProfileError("give the industry a name, for example Semiconductors")
    query = " ".join(query.split())
    chosen = list(dict.fromkeys(s.upper() for s in symbols if s))
    p, original, prof = _read(path)
    entries = {
        "query": f"query = {json.dumps(query)}",
        "symbols": f"symbols = {json.dumps(chosen)}",
    }
    lines = original.splitlines()
    if key not in prof.industries:
        if len(prof.industries) >= profile_mod.MAX_INDUSTRIES:
            raise ProfileError(f"at most {profile_mod.MAX_INDUSTRIES} industries; remove one first")
        gap = [""] if lines and lines[-1].strip() else []
        lines += [*gap, f"[industries.{key}]", *entries.values()]
    else:
        block = _block(lines, key)
        if block is None:
            raise ProfileError(f"{key}: edit it in {p}; it is not written in the usual way")
        at = _own_lines(lines, *block, key, p)
        for field, entry in entries.items():
            if field in at:
                _, mark, comment = lines[at[field]].partition("  #")
                lines[at[field]] = entry + mark + comment
            else:
                lines.insert(block[0] + 1, entry)
                at = {k: i + 1 for k, i in at.items()}
    return _write(p, original, "\n".join(lines) + "\n")


def remove(name: str, path: str | Path | None = None) -> Path:
    """Stop following an industry: its header and two lines go, comments around them stay. News
    already stored are kept."""
    key = key_of(name)
    p, original, prof = _read(path)
    if key not in prof.industries:
        raise ProfileError(f"{key or name!r} is not one of your industries")
    lines = original.splitlines()
    block = _block(lines, key)
    if block is None:
        raise ProfileError(f"{key}: edit it in {p}; it is not written in the usual way")
    gone = {block[0], *_own_lines(lines, *block, key, p).values()}
    return _write(p, original, "\n".join(x for i, x in enumerate(lines) if i not in gone) + "\n")
