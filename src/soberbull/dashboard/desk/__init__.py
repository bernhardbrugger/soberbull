"""The desk: widgets, your layout of them, and the page parts that show and edit it."""

from . import attention, catalog, symbol  # noqa: F401  (registers the widgets)
from .data import DeskData, load
from .model import CATEGORIES, REGISTRY
from .model import load as load_layout
from .render import layout_html, toolbox_html

__all__ = [
    "CATEGORIES",
    "REGISTRY",
    "DeskData",
    "layout_html",
    "load",
    "load_layout",
    "toolbox_html",
]
