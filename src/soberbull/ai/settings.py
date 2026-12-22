"""Which provider and model the assistant uses, kept in `assistant.json` next to your profile.

Keys are never here: they live in the vault (Setup). This file holds only the choice, so it is
safe to look at and to back up. Anything invalid is ignored.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .. import profile as profile_mod
from .providers import PRESETS, Config

MODEL = re.compile(r"^[A-Za-z0-9._:/@+\-]{1,100}$")


def path() -> Path:
    env = os.environ.get("SOBERBULL_ASSISTANT")
    return Path(env) if env else profile_mod.default_path().parent / "assistant.json"


def valid_url(url: str) -> bool:
    return (
        bool(re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+(:\d+)?(/[A-Za-z0-9._~/\-]*)?$", url))
        and len(url) <= 200
    )


def clean(raw: object) -> dict[str, str]:
    out = {"provider": "", "model": "", "base_url": ""}
    if not isinstance(raw, dict):
        return out
    provider = raw.get("provider")
    if isinstance(provider, str) and provider in PRESETS:
        out["provider"] = provider
    model = raw.get("model")
    if isinstance(model, str) and MODEL.match(model.strip()):
        out["model"] = model.strip()
    url = raw.get("base_url")
    if isinstance(url, str) and url.strip() and valid_url(url.strip()):
        out["base_url"] = url.strip().rstrip("/")
    return out


def load() -> dict[str, str]:
    try:
        return clean(json.loads(path().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return clean(None)


def share_notes() -> bool:
    """Whether your own notes about a stock may go into the analysis dossier (and so to the
    provider you chose). Off until you switch it on."""
    try:
        raw = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(raw, dict) and raw.get("share_notes") is True


def save(provider: str, model: str, base_url: str = "", notes: bool = False) -> dict[str, str]:
    """Validate and write the choice (and whether notes may enter the dossier). Raises
    ValueError with the fix."""
    if provider not in PRESETS:
        raise ValueError("Pick one of the providers in the list.")
    if not MODEL.match((model or "").strip()):
        raise ValueError("The model name is empty or has odd characters.")
    url = (base_url or "").strip().rstrip("/")
    if url and not valid_url(url):
        raise ValueError("The address must look like http://localhost:11434/v1.")
    if provider == "custom" and not url:
        raise ValueError("An other server needs its address.")
    data = clean({"provider": provider, "model": model.strip(), "base_url": url})
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    written: dict[str, str | bool] = {**data}
    if notes:
        written["share_notes"] = True  # absent means no: the file stays as it was before
    tmp.write_text(json.dumps(written, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return data


def config() -> Config | None:
    """The chosen provider and model, or None until both are set."""
    data = load()
    if not data["provider"] or not data["model"]:
        return None
    return Config(data["provider"], data["model"], data["base_url"])
