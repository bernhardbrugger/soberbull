"""The dashboard is a package: one module per page, a shared context and guard. These tests keep
the URLs stable, the modules small and the imports free of cycles."""

from __future__ import annotations

import importlib
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

import soberbull.dashboard as dashboard
from soberbull.dashboard import pages
from soberbull.dashboard.app import create_app

PACKAGE = Path(dashboard.__file__).parent
MAX_LINES = 600  # a module that grows past this wants to be split again
PAGES = ("analysis", "ask", "assistant", "basket", "brief", "daily", "desk", "explore", "glossary",
         "hypotheses", "ideas", "industries", "journal", "lab", "lab_scripts", "more", "outlook",
         "overview", "peers",
         "portfolio", "portfolio_import", "profile", "runs", "scan", "search", "setup", "symbol",
         "today", "voices")  # fmt: skip
URLS = {
    ("/", "GET"), ("/brief", "GET"), ("/setup", "GET"), ("/setup/test", "POST"),
    ("/setup/key", "POST"), ("/setup/key/remove", "POST"), ("/profile", "GET"),
    ("/profile/add", "POST"), ("/explore", "GET"), ("/explore/explain", "POST"),
    ("/explore/events", "POST"), ("/explore/macro", "POST"), ("/explore/markets", "POST"),
    ("/assistant", "GET"), ("/assistant/settings", "POST"), ("/assistant/ask", "POST"),
    ("/assistant/new", "POST"), ("/analyze", "GET"), ("/analyze/{symbol}", "GET"),
    ("/analyze/{symbol}/refresh", "POST"), ("/analyze/{symbol}/run", "POST"),
    ("/analyze/{symbol}/ask", "POST"), ("/search", "GET"),
    ("/ask", "GET"), ("/today", "GET"), ("/more", "GET"), ("/lab", "GET"),
    ("/lab/{symbol}", "GET"), ("/lab/scripts", "GET"),
    ("/lab/scripts/switch", "POST"), ("/lab/scripts/save", "POST"),
    ("/lab/scripts/delete", "POST"), ("/lab/{symbol}/run", "POST"),
    ("/search/world", "POST"), ("/static/desk.js", "GET"), ("/static/live.js", "GET"),
    ("/desk/add", "POST"),
    ("/desk/fetch-attention", "POST"), ("/desk/fetch-trends", "POST"), ("/desk/fetch-x", "POST"),
    ("/desk/widget", "GET"),
    ("/desk/remove", "POST"),
    ("/desk/move", "POST"), ("/desk/size", "POST"), ("/desk/reset", "POST"),
    ("/desk/save", "POST"), ("/desk/view", "POST"), ("/desk/view/new", "POST"),
    ("/desk/view/delete", "POST"), ("/portfolio/import", "POST"),
    ("/portfolio/import/apply", "POST"), ("/glossary", "GET"), ("/runs", "GET"),
    ("/runs/start", "POST"),
    ("/portfolio", "GET"), ("/portfolio/add", "POST"),
    ("/portfolio/currency", "POST"), ("/portfolio/position", "POST"),
    ("/portfolio/position/remove", "POST"), ("/scan", "GET"),
    ("/journal", "GET"), ("/journal/add", "POST"), ("/journal/note", "POST"),
    ("/journal/close", "POST"), ("/s/{symbol}", "GET"), ("/s/{symbol}/basket", "GET"),
    ("/basket/note", "POST"), ("/daily", "GET"), ("/daily/answer", "POST"), ("/peers", "GET"),
    ("/ideas", "GET"), ("/ideas/read", "POST"),
    ("/hypotheses", "GET"), ("/hypotheses/test", "POST"), ("/hypotheses/draft", "POST"),
    ("/hypotheses/suggest", "POST"), ("/hypotheses/away", "POST"),
    ("/next", "GET"), ("/next/{symbol}", "GET"), ("/next/{symbol}/ask", "POST"),
    ("/industries", "GET"), ("/industries/find", "POST"), ("/industries/save", "POST"),
    ("/industries/remove", "POST"),
    ("/voices", "GET"), ("/voices/switch", "POST"),
    ("/peers/find", "POST"), ("/peers/save", "POST"), ("/layout", "POST"),
}  # fmt: skip


def modules() -> list[str]:
    names = ["soberbull.dashboard"]
    for info in pkgutil.walk_packages([str(PACKAGE)], "soberbull.dashboard."):
        names.append(info.name)
    return sorted(names)


def test_the_urls_are_the_ones_the_dashboard_always_had():
    app = create_app("token")
    found = {(r.path, m) for r in app.routes for m in r.methods if m not in ("HEAD", "OPTIONS")}
    assert found == URLS


def test_there_is_one_module_per_page_and_each_offers_its_routes():
    names = {m.name for m in pkgutil.iter_modules(pages.__path__)}
    assert names == set(PAGES)
    for name in PAGES:
        module = importlib.import_module(f"soberbull.dashboard.pages.{name}")
        assert callable(module.routes), name


def test_the_package_exports_what_the_rest_of_the_project_uses():
    for name in ("create_app", "run", "probe", "heat_tiles", "price_chart", "treemap"):
        assert callable(getattr(dashboard, name)), name
    assert set(dashboard.__all__) >= {"create_app", "run", "probe"}


def test_no_dashboard_module_has_grown_past_the_limit():
    too_long = {}
    for path in PACKAGE.rglob("*.py"):
        n = len(path.read_text(encoding="utf-8").splitlines())
        if n > MAX_LINES:
            too_long[str(path.relative_to(PACKAGE))] = n
    assert too_long == {}, f"split these (over {MAX_LINES} lines): {too_long}"


@pytest.mark.parametrize("module", modules())
def test_every_module_imports_first_in_a_fresh_interpreter(module):
    """A cycle shows only for one order of imports; each module gets to be the first."""
    done = subprocess.run(
        [sys.executable, "-c", f"import {module}"], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr[-600:]
