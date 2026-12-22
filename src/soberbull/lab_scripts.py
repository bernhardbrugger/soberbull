"""Your own scripts for the lab: where they live, the switch that allows them, and the rules.

A script is code you wrote or trust. It runs as you, on this machine, with nothing stopping it from
reading your files or using the network (`script_runner.py` says what it does limit). So the whole
feature is off until you switch it on, never runs in the demo, and a script is only ever started by
a button you press on a page that holds the dashboard's token and form check."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import demo
from . import profile as profile_mod

NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
MAX_BYTES = 64 * 1024
MAX_SCRIPTS = 20
SWITCH = "scripts-on"


class ScriptError(ValueError):
    """Something wrong with a script or its name, in words for the person who sent it."""


@dataclass(frozen=True)
class Script:
    name: str
    size: int
    sha: str  # the first 8 hex characters of the content's SHA-256: an edit is a new script


def folder() -> Path:
    """Next to the profile, in its own folder (`SOBERBULL_CONFIG` moves it, as in the demo)."""
    return profile_mod.default_path().parent / "lab_scripts"


def enabled() -> bool:
    """True only when you switched scripts on, and never in the demo."""
    return not demo.is_demo() and (folder() / SWITCH).is_file()


def set_enabled(on: bool) -> None:
    flag = folder() / SWITCH
    if on:
        folder().mkdir(parents=True, exist_ok=True)
        flag.write_text("Scripts of the lab are switched on. Delete this file to switch off.\n")
    elif flag.exists():
        flag.unlink()


def clean_name(raw: str) -> str:
    """A file name or a typed name as a script name: lower case, `.py` dropped, spaces to dashes."""
    name = os.path.basename(raw.strip().replace("\\", "/"))
    name = re.sub(r"\.py$", "", name, flags=re.IGNORECASE).strip().lower().replace(" ", "-")
    if not NAME.match(name):
        raise ScriptError(
            "A script's name uses letters, digits, dashes and underscores, starts with a letter "
            "or digit and is at most 40 characters long."
        )
    return name


def _path(name: str) -> Path:
    return folder() / f"{clean_name(name)}.py"


def sha(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:8]


def listing() -> list[Script]:
    try:
        files = sorted(folder().glob("*.py"))
    except OSError:
        return []
    out = []
    for f in files:
        if NAME.match(f.stem):
            code = f.read_text(encoding="utf-8", errors="replace")
            out.append(Script(f.stem, f.stat().st_size, sha(code)))
    return out


def read(name: str) -> str:
    try:
        return _path(name).read_text(encoding="utf-8")
    except OSError:
        raise ScriptError(f"No script called {name!r}.") from None


def save(raw_name: str, data: bytes) -> Script:
    """Keep a script. It must be UTF-8 Python that compiles (nothing is run to find out), at most
    64 KB, and at most 20 scripts are kept."""
    name = clean_name(raw_name)
    if len(data) > MAX_BYTES:
        raise ScriptError(f"A script is at most {MAX_BYTES // 1024} KB; this one is longer.")
    try:
        code = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ScriptError("A script must be text in UTF-8.") from None
    if not code.strip():
        raise ScriptError("The script is empty.")
    try:
        compile(code, f"{name}.py", "exec")
    except (SyntaxError, ValueError) as exc:
        where = f" on line {exc.lineno}" if isinstance(exc, SyntaxError) and exc.lineno else ""
        raise ScriptError(f"This is not valid Python{where}: {getattr(exc, 'msg', exc)}.") from None
    if len(listing()) >= MAX_SCRIPTS and not _path(name).exists():
        raise ScriptError(f"At most {MAX_SCRIPTS} scripts are kept; delete one first.")
    folder().mkdir(parents=True, exist_ok=True)
    target = _path(name)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(code, encoding="utf-8")
    tmp.replace(target)
    return Script(name, len(data), sha(code))


def delete(name: str) -> None:
    _path(name).unlink(missing_ok=True)
