"""PostToolUse hook for Edit and Write: a fast check of the one file that was just changed.

Python files under src, tests and scripts are formatted with ruff and linted without fixing
(F401 and F841 are left out: they are normal in the middle of an edit, and the full lint in the
Definition of Done catches them). Hand-written JavaScript under a `static` folder gets a syntax
check with node if node exists. No full build, no mypy, no tests: those are for the end of a task.

It never blocks and never fails the workflow: a missing tool or a timeout means silence. Lint
findings go to stderr with exit code 2, which hands them to Claude to fix. Standard library only,
so it runs the same on Windows and Linux.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

TIMEOUT = 15


def run(cmd: list[str]) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None


def ruff_command() -> list[str] | None:
    probe = run([sys.executable, "-m", "ruff", "--version"])
    if probe is not None and probe.returncode == 0:
        return [sys.executable, "-m", "ruff"]
    found = shutil.which("ruff")
    return [found] if found else None


def check_python(path: str) -> int:
    ruff = ruff_command()
    if ruff is None:
        return 0
    run([*ruff, "format", "--quiet", path])
    done = run(
        [*ruff, "check", "--no-fix", "--extend-ignore", "F401,F841", "--output-format", "concise", path]
    )
    if done is not None and done.returncode != 0:
        sys.stderr.write(f"ruff found problems in {path}:\n{(done.stdout + done.stderr).strip()}\n")
        return 2
    return 0


def check_javascript(path: str) -> int:
    node = shutil.which("node")
    if node is None:
        return 0
    done = run([node, "--check", path])
    if done is not None and done.returncode != 0:
        sys.stderr.write(f"node found a syntax error in {path}:\n{done.stderr.strip()}\n")
        return 2
    return 0


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        path = str((payload.get("tool_input") or {}).get("file_path") or "")
    except (ValueError, AttributeError):
        return 0
    if not path or not os.path.isfile(path):
        return 0
    norm = path.replace("\\", "/")
    if norm.endswith(".py") and any(f"/{part}/" in norm for part in ("src", "tests", "scripts")):
        return check_python(path)
    if norm.endswith(".js") and "/static/" in norm:
        return check_javascript(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
