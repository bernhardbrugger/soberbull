"""The desk stylesheet and the desk script agree on class names.

desk.js switches the edit, drag and resize states by adding classes; each of them only does
something visible if DESK_CSS has a rule for it. Renaming a class on one side alone would leave
the desk working but silently unstyled (no drop placeholder, no grid guides, no remove zone).
"""

from __future__ import annotations

import re
from pathlib import Path

from soberbull.dashboard.desk_css import DESK_CSS

DESK_JS = Path(__file__).resolve().parents[1] / "src/soberbull/dashboard/static/desk.js"
STATES = {
    "dnd",
    "compact",
    "fresh",
    "dragging-now",
    "guides",
    "w-clone",
    "ph",
    "drop-remove",
    "resizing",
}


def _js_state_classes() -> set[str]:
    """Every class name desk.js passes to classList.add/toggle, plus the savestate states."""
    js = DESK_JS.read_text(encoding="utf-8")
    names: set[str] = set()
    for method, args in re.findall(r"classList\.(add|toggle)\(([^)]*)\)", js):
        # toggle(name, condition): only the first argument is a class name
        names.update(re.findall(r'"([\w-]+)"', args.split(",")[0] if method == "toggle" else args))
    # setSave() writes className = "savestate" + " " + state; the states it is called with
    names.update(re.findall(r'setSave\("([\w-]+)"', js))
    return names


def _css_classes() -> set[str]:
    return set(re.findall(r"\.([A-Za-z][\w-]*)", re.sub(r"/\*.*?\*/", "", DESK_CSS, flags=re.S)))


def test_the_script_sets_the_states_this_test_relies_on():
    # if desk.js stops using these, the parsing above is out of date, not the stylesheet
    assert STATES <= _js_state_classes()


def test_every_class_the_script_sets_has_a_rule():
    missing = sorted(_js_state_classes() - {"saved"} - _css_classes())
    assert missing == [], f"desk.js sets classes without a DESK_CSS rule: {missing}"


def test_braces_balance():
    css = re.sub(r'"[^"]*"', "", DESK_CSS)  # content strings may hold any character
    depth = 0
    for ch in css:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        assert depth >= 0
    assert depth == 0


def test_small_screens_stack_widgets_and_hide_the_resize_handle():
    phone = re.search(r"@media \(max-width:760px\)\{(.*?)\}\s*$", DESK_CSS, re.M)
    assert phone, "the phone breakpoint is gone"
    assert ".w{grid-column:1/-1}" in phone.group(1) and ".wres{display:none}" in phone.group(1)
