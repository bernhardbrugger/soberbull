"""The desk is a list of widgets: what exists, and which of them you have put on yours.

A widget has an id, a title, a category and a default width (in columns of a 12-column grid).
Your layout is a short list of `(id, width)` in `desk.json` next to your profile; with no file you get the default order, and an
unknown id (a widget that was removed from the program) is ignored, so an old file never breaks
the page.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ... import profile as profile_mod

CATEGORIES = (
    "Overview",
    "Portfolio",
    "Market",
    "Insiders and filings",
    "Macro and mood",
    "Attention",
    "Journal",
    "System",
)
PAGES = ("overview", "symbol")  # the pages that have a desk; a symbol desk is shared by all symbols
MIN_SPAN, MAX_SPAN = 3, 12  # the desk is 12 columns wide; a widget takes 3 to 12 of them
PRESETS = ((4, "⅓"), (6, "½"), (8, "⅔"), (12, "Full"))  # the widths offered as buttons
MAX_WIDGETS = 40


@dataclass(frozen=True)
class Widget:
    id: str
    title: str
    category: str
    blurb: str  # one sentence for the toolbox
    render: Callable[[Any], str]  # DeskData -> HTML; "" when there is nothing to show
    span: int = 12  # the width, in columns of 12, it is added with
    page: str = "overview"  # which page's desk it belongs to
    brand: str = ""  # the outside service it draws on (dashboard/brand.py), for its colour


REGISTRY: dict[str, Widget] = {}


def widget(
    id: str,
    title: str,
    category: str,
    blurb: str,
    span: int = 12,
    page: str = "overview",
    brand: str = "",
) -> Callable[[Callable[[Any], str]], Callable[[Any], str]]:
    """Register a render function as a widget of one page's desk."""

    def wrap(fn: Callable[[Any], str]) -> Callable[[Any], str]:
        if (
            category not in CATEGORIES
            or page not in PAGES
            or not MIN_SPAN <= span <= MAX_SPAN
            or id in REGISTRY
        ):
            raise ValueError(f"widget {id!r}: bad category, page, width or a duplicate id")
        REGISTRY[id] = Widget(id, title, category, blurb, fn, span, page, brand)
        return fn

    return wrap


# The reading order a page may name with small numbered headings (`render.level_html`). A desk is
# cards side by side, so its order is their place and it has no headings.
LEVELS = {
    1: "Where you stand",
    2: "What needs a look",
    3: "The details",
    4: "The evidence",
}

# Short names for the "On this page" bar; a widget without one is not offered there.
JUMP_LABELS = {
    "glance": "Your stocks", "coming_up": "Coming up", "watchlist": "Watchlist",
    "side_by_side": "Side by side",
    "changes": "What changed", "reddit_board": "Reddit", "search_interest": "Searches",
    "context": "Markets", "sym_changes": "What changed", "sym_chart": "Chart",
    "sym_checks": "Checks", "sym_news": "Headlines", "sym_filings": "Filings",
    "sym_insiders": "Insiders", "sym_thesis": "Thesis", "sym_after": "After events",
    "sym_attention": "Chatter", "x_feed": "X", "trending": "Trending", "sym_posts": "On X",
    "sym_moments": "Big days", "sym_compare": "Compare", "sym_voices": "Voices",
}  # fmt: skip

Placed = tuple[str, int]  # (widget id, width in columns)

DEFAULT_SYMBOL: tuple[Placed, ...] = (
    ("sym_chart", 8),
    ("sym_changes", 4),
    ("sym_status", 12),
    ("sym_checks", 7),
    ("sym_thesis", 5),
    ("sym_news", 7),
    ("sym_moments", 5),
    ("sym_filings", 6),
    ("sym_posts", 6),
    ("sym_insiders", 7),
    ("sym_attention", 5),
    ("sym_voices", 12),
    ("sym_compare", 12),
    ("sym_after", 12),
)

DEFAULT: tuple[Placed, ...] = (
    ("portfolio_chart", 8),
    ("coming_up", 4),
    ("glance", 12),
    ("changes", 7),
    ("context", 5),
    ("side_by_side", 12),
    ("watchlist", 12),
    ("status", 6),
    ("setup_hint", 6),
)


def path() -> Path:
    env = os.environ.get("SOBERBULL_DESK")
    return Path(env) if env else profile_mod.default_path().parent / "desk.json"


def span_of(value: object, default: int) -> int:
    """A width from a file or a form: a whole number from 3 to 12, else the default. The words
    of the first version ("full", "half") still read."""
    if value in ("full", "half"):
        return 12 if value == "full" else 6
    try:
        n = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return default
    return min(MAX_SPAN, max(MIN_SPAN, n))


def widgets_for(page: str) -> list[Widget]:
    return [w for w in REGISTRY.values() if w.page == page]


def clean(raw: object, page: str = "overview") -> list[Placed]:
    """The known widgets of `raw` that belong to `page`, once each, with a valid width; the rest
    is dropped."""
    out: list[Placed] = []
    seen: set[str] = set()
    items = raw.get("widgets") if isinstance(raw, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        wid = item.get("id")
        if (
            isinstance(wid, str)
            and wid in REGISTRY
            and REGISTRY[wid].page == page
            and wid not in seen
        ):
            seen.add(wid)
            out.append((wid, span_of(item.get("span", item.get("size")), REGISTRY[wid].span)))
        if len(out) >= MAX_WIDGETS:
            break
    return out


def _read() -> dict:
    try:
        raw = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return _upgraded(raw) if isinstance(raw, dict) else {}


VERSION = 4
SPLIT_FROM_CHART = ("sym_moments", "sym_compare")  # part of the price chart until version 4


def _upgraded(raw: dict) -> dict:
    """A file from before version 4 with the two widgets the price chart was split into put right
    after it, in every symbol layout, so nothing you had on the page goes missing."""
    old = raw.get("version")
    if isinstance(old, int) and old >= VERSION:
        return raw

    def split(entry: object) -> object:
        if not isinstance(entry, list):
            return entry
        out: list = []
        for item in entry:
            out.append(item)
            if isinstance(item, dict) and item.get("id") == "sym_chart":
                out += [{"id": wid} for wid in SPLIT_FROM_CHART]
        return out

    raw = {**raw, "version": VERSION}
    pages, views = _dict(raw, "pages"), _dict(raw, "views")
    if "symbol" in pages:
        raw["pages"] = {**pages, "symbol": split(pages["symbol"])}
    mine = _dict(views, "symbol")
    if mine:
        raw["views"] = {**views, "symbol": {name: split(v) for name, v in mine.items()}}
    return raw


MAIN = "Main"  # the view every page has; it lives where layouts always lived
MAX_VIEWS = 8  # per page, Main included
VIEW_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,23}$")


def _dict(raw: dict, key: str) -> dict:
    value = raw.get(key)
    return value if isinstance(value, dict) else {}


def _views(raw: dict, page: str) -> dict:
    stored = raw.get("views")
    mine = stored.get(page) if isinstance(stored, dict) else None
    return mine if isinstance(mine, dict) else {}


def view_names(page: str = "overview") -> list[str]:
    """The views of a page: Main first, then the ones you made, in the order you made them."""
    return [MAIN, *[n for n in _views(_read(), page) if VIEW_NAME.match(str(n)) and n != MAIN]]


def active_view(page: str = "overview") -> str:
    """The view in use on a page (Main when the stored one is gone)."""
    raw = _read()
    active = raw.get("active")
    name = active.get(page) if isinstance(active, dict) else None
    return name if name in view_names(page) else MAIN


def load(page: str = "overview") -> list[Placed]:
    """Your layout for a page, in the view in use; the default when there is none (or it holds
    nothing we know). Main is the file's own `widgets` (the Overview) or `pages` (the others)."""
    raw = _read()
    view = active_view(page)
    if view != MAIN:
        entry = _views(raw, page).get(view)
        return clean({"widgets": entry}, page) if isinstance(entry, list) else reset(page)
    if page == "overview":
        return clean(raw) if "widgets" in raw else reset()
    entry = (raw.get("pages") or {}).get(page) if isinstance(raw.get("pages"), dict) else None
    return clean({"widgets": entry}, page) if isinstance(entry, list) else reset(page)


def _write(raw: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)


def _put(raw: dict, page: str, view: str, items: list[dict]) -> None:
    """Set one view's list inside the raw file content, creating what is missing."""
    if view != MAIN:
        views = _dict(raw, "views")
        mine = dict(_views({"views": views}, page))
        mine[view] = items
        raw["views"] = {**views, page: mine}
    elif page == "overview":
        raw["widgets"] = items
    else:
        stored = raw.get("pages")
        raw["pages"] = {**(stored if isinstance(stored, dict) else {}), page: items}


def save(placed: list[Placed], page: str = "overview", view: str | None = None) -> list[Placed]:
    """Write the layout of a view, atomically, keeping everything else: the one named (the page
    the layout was drawn on says which), else the one in use. An empty desk is allowed: it is a
    choice."""
    placed = clean({"widgets": [{"id": i, "span": s} for i, s in placed]}, page)
    raw = _read()
    raw["version"] = VERSION
    target = view if view in view_names(page) else active_view(page)
    _put(raw, page, target, [{"id": i, "span": s} for i, s in placed])
    _write(raw)
    return placed


def _set_active(raw: dict, page: str, name: str) -> None:
    raw["active"] = {**_dict(raw, "active"), page: name}


def switch_view(page: str, name: str) -> str:
    """Use another view of the page; an unknown name changes nothing. Returns the view in use."""
    if name in view_names(page):
        raw = _read()
        raw["version"] = VERSION
        _set_active(raw, page, name)
        _write(raw)
    return active_view(page)


def add_view(page: str, name: str) -> str | None:
    """Make a view from the one in use (so it starts as what you see) and switch to it. None, with
    nothing changed, when the name is bad, taken, or there are too many views."""
    name = " ".join(str(name).split())
    names = view_names(page)
    if not VIEW_NAME.match(name) or name.lower() in (n.lower() for n in names):
        return None
    if len(names) >= MAX_VIEWS:
        return None
    current = load(page)
    raw = _read()
    raw["version"] = VERSION
    _put(raw, page, name, [{"id": i, "span": s} for i, s in current])
    _set_active(raw, page, name)
    _write(raw)
    return name


def delete_view(page: str, name: str) -> bool:
    """Remove a view you made (never Main). The page goes back to Main if it was the one in use."""
    if name == MAIN or name not in view_names(page):
        return False
    raw = _read()
    views = _dict(raw, "views")
    mine = {k: v for k, v in _views({"views": views}, page).items() if k != name}
    raw["views"] = {**views, page: mine}
    if active_view(page) == name:
        _set_active(raw, page, MAIN)
    _write(raw)
    return True


def parse_layout(text: str, page: str = "overview") -> list[Placed]:
    """`glance:12,context:6` from the page's script -> the layout, unknown ids dropped."""
    items = []
    for part in (text or "").split(","):
        wid, _, width = part.partition(":")
        items.append({"id": wid.strip(), "span": width.strip() or None})
    return clean({"widgets": items}, page)


# ── editing, as plain functions of the list ────────────────────────────────────────────────


def add(
    placed: list[Placed], wid: str, span: int | None = None, page: str | None = None
) -> list[Placed]:
    if wid not in REGISTRY or any(i == wid for i, _ in placed):
        return list(placed)
    if page is not None and REGISTRY[wid].page != page:  # a widget of another page's desk
        return list(placed)
    return [*placed, (wid, span_of(span, REGISTRY[wid].span))][:MAX_WIDGETS]


def remove(placed: list[Placed], wid: str) -> list[Placed]:
    return [p for p in placed if p[0] != wid]


def move(placed: list[Placed], wid: str, direction: str) -> list[Placed]:
    order = list(placed)
    idx = next((n for n, (i, _) in enumerate(order) if i == wid), None)
    if idx is None:
        return order
    target = idx - 1 if direction == "up" else idx + 1
    if 0 <= target < len(order):
        order[idx], order[target] = order[target], order[idx]
    return order


def resize(placed: list[Placed], wid: str, span: object = None) -> list[Placed]:
    """Set the width, or step through the presets (full, two thirds, half, third) when none is
    given."""
    steps = [12, 8, 6, 4]
    out = []
    for i, s in placed:
        if i == wid:
            if span in (None, ""):
                s = steps[(steps.index(s) + 1) % len(steps)] if s in steps else 12
            else:
                s = span_of(span, s)
        out.append((i, s))
    return out


def reorder(placed: list[Placed], order: list[str], page: str | None = None) -> list[Placed]:
    """Apply an order: the listed widgets in that order, keeping each one's width; a listed
    widget that is not on the desk yet is added with its own width; an unlisted one is dropped."""
    widths = dict(placed)
    out: list[Placed] = []
    for wid in order:
        if (
            wid in REGISTRY
            and (page is None or REGISTRY[wid].page == page)
            and all(wid != i for i, _ in out)
        ):
            out.append((wid, widths.get(wid, REGISTRY[wid].span)))
    return out[:MAX_WIDGETS]


def reset(page: str = "overview") -> list[Placed]:
    base = DEFAULT_SYMBOL if page == "symbol" else DEFAULT
    return [p for p in base if p[0] in REGISTRY]
