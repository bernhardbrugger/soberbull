"""A recognisable mark and colour for each outside service a widget draws on.

A desk fills with data from Reddit, Google, X and others; each belongs to a place of its own, so
a glance tells which is which. A service gets a small mark and a tint of its own colour (the
widget's accent edge and title chip). The marks are simple drawings made for this program in the
colours the services are known by: they are not the services' official logos, they say nothing
about endorsement, and they only name where the data comes from.
"""

from __future__ import annotations

from dataclasses import dataclass

from .widgets import esc


@dataclass(frozen=True)
class Brand:
    name: str
    color: str  # the service's colour, for its mark and its accent
    glyph: str  # SVG shapes on a 24 x 24 canvas, drawn in white over the colour


BRANDS: dict[str, Brand] = {
    "reddit": Brand(
        "Reddit",
        "#ff4500",
        '<ellipse cx="12" cy="14" rx="7" ry="5" fill="#fff"/><circle cx="5.7" cy="12.2" r="1.6" '
        'fill="#fff"/><circle cx="18.3" cy="12.2" r="1.6" fill="#fff"/><circle cx="9.3" cy="13.3" '
        'r="1.2" fill="#ff4500"/><circle cx="14.7" cy="13.3" r="1.2" fill="#ff4500"/>'
        '<path d="M9.6 16.3c1.3.9 3.5.9 4.8 0" stroke="#ff4500" stroke-width="1" fill="none" '
        'stroke-linecap="round"/><path d="M12 9V6.8l4-.9" stroke="#fff" stroke-width="1.1" '
        'fill="none" stroke-linecap="round"/><circle cx="17.3" cy="6" r="1.4" fill="#fff"/>',
    ),
    "x": Brand(
        "X",
        "#0f1419",
        '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="#fff" stroke-width="2.3" '
        'stroke-linecap="round"/>',
    ),
    "google": Brand(
        "Google Trends",
        "#4285f4",
        '<path d="M5.5 16.5l4.2-4.8 3.3 2.8 5.5-6.4" stroke="#fff" stroke-width="2.2" '
        'fill="none" stroke-linecap="round" stroke-linejoin="round"/><path d="M14.5 8.1h4v4" '
        'stroke="#fff" stroke-width="2.2" fill="none" stroke-linecap="round" '
        'stroke-linejoin="round"/>',
    ),
    "coingecko": Brand(
        "CoinGecko",
        "#6fb23a",
        '<circle cx="12" cy="12" r="6.6" fill="#fff"/><circle cx="13.6" cy="11" r="2.4" '
        'fill="#2b5d1e"/><circle cx="14.2" cy="10.4" r=".8" fill="#fff"/>',
    ),
    "hackernews": Brand(
        "Hacker News",
        "#ff6600",
        '<path d="M7 6.5l5 7 5-7M12 13.5v5" stroke="#fff" stroke-width="2.2" fill="none" '
        'stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "telegram": Brand(
        "Telegram",
        "#26a5e4",
        '<path d="M18.6 6L5.4 11.2l4 1.5 1.5 4.8 2.4-3 3.7 2.7z" fill="#fff"/>',
    ),
    "binance": Brand(
        "Binance",
        "#f0b90b",
        '<path d="M12 5l2.2 2.2L12 9.4 9.8 7.2zM7.2 9.8L9.4 12l-2.2 2.2L5 12zM16.8 9.8L19 12'
        'l-2.2 2.2-2.2-2.2zM12 14.6l2.2 2.2L12 19l-2.2-2.2zM12 10.4l1.6 1.6-1.6 1.6-1.6-1.6z" '
        'fill="#0b0e11"/>',
    ),
}


def mark(key: str, size: int = 24) -> str:
    """The service's mark: its colour as a rounded chip with the drawing on it. Decorative (the
    name always stands next to it), so it is hidden from screen readers."""
    b = BRANDS.get(key)
    if b is None:
        return ""
    return (
        f'<span class="bmark" data-brand="{esc(key)}" style="--b:{b.color};width:{size}px;'
        f'height:{size}px" aria-hidden="true"><svg viewBox="0 0 24 24" width="{size}" '
        f'height="{size}" focusable="false">{b.glyph}</svg></span>'
    )


def heading(key: str, title: str) -> str:
    """A widget title with the service's mark in front of it."""
    return f'<h2 class="brandh">{mark(key)}<span>{esc(title)}</span></h2>'


def accent(key: str) -> str:
    """The inline style that gives a widget its service's colour (empty for no service)."""
    b = BRANDS.get(key)
    return f"--b:{b.color}" if b else ""


# SoberBull's own mark: a bull with half-closed eyes (the files are in docs/brand/)
LOGO = (
    '<svg class="logo" viewBox="0 0 96 96" aria-hidden="true">'
    '<path fill="currentColor" d="M30 33H66C69 45 66 56 60 66L57 78C56 83 53 86 48 86S40 83 39 78L36 66C30 56 27 45 30 33Z"/>'
    '<path fill="var(--accent)" d="M10 13C8 31 19 41 36 41H60C77 41 88 31 86 13C83 23 74 28 62 28H34C22 28 13 23 10 13Z"/>'
    '<path fill="currentColor" d="M27 43L13 47C14 54 21 57 29 54ZM69 43L83 47C82 54 75 57 67 54Z"/>'
    '<path fill="none" stroke="var(--bg)" stroke-width="3.4" stroke-linecap="round" d="M35.500 54H43M53 54H60.500"/>'
    '<path fill="none" stroke="var(--bg)" stroke-width="3" stroke-linecap="round" d="M43.500 76.500H44M52 76.500H52.500"/>'
    "</svg>"
)
