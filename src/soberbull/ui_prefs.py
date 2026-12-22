"""Layout preferences of the local dashboard, kept next to the profile in `ui.json`.

They live on this machine, not in a browser cookie, so the choices are the same in every
browser and on every address (127.0.0.1 or localhost) and survive a restart of the server.
Only known keys with known values are accepted; anything else is ignored (an old file that still
names a "look" is read without it: there is one look).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import profile as profile_mod

OPTIONS: dict[str, tuple[tuple[str, str], ...]] = {
    "density": (("comfortable", "Comfortable"), ("compact", "Compact")),
    "ticker": (("moving", "Moving"), ("still", "Still"), ("off", "Off")),
    "overview": (("table", "Table"), ("tiles", "Tiles")),
}
LABELS = {"density": "Density", "ticker": "Price ticker", "overview": "Overview"}
DEFAULTS = {"density": "comfortable", "ticker": "moving", "overview": "table"}


def path() -> Path:
    env = os.environ.get("SOBERBULL_UI")
    return Path(env) if env else profile_mod.default_path().parent / "ui.json"


def clean(raw: object) -> dict[str, str]:
    """The known keys of `raw` with valid values, the rest at their defaults."""
    out = dict(DEFAULTS)
    if isinstance(raw, dict):
        for key, choices in OPTIONS.items():
            value = raw.get(key)
            if isinstance(value, str) and value in {v for v, _ in choices}:
                out[key] = value
    return out


def load() -> dict[str, str]:
    try:
        return clean(json.loads(path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save(changes: dict[str, str]) -> dict[str, str]:
    """Merge valid `changes` into the stored preferences and write them (atomically)."""
    valid = {
        k: v
        for k, v in changes.items()
        if k in OPTIONS and isinstance(v, str) and v in {c for c, _ in OPTIONS[k]}
    }  # an invalid value must not wipe the choice made before
    merged = clean({**load(), **valid})
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    return merged
