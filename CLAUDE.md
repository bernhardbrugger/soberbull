# soberbull

A local research desk for retail traders: connectors -> local SQLite store -> analytics -> plain-text builders -> CLI, MCP server, Telegram and a Starlette dashboard. Read-only, local-first, honest statistics, never a signal or advice. Code, UI text and commit messages are English.

Principles and layers: `docs/ARCHITECTURE.md`. The questions it answers: `docs/USE_CASES.md`.

## Commands (CI runs exactly these, Linux and Windows, Python 3.11 and 3.13)
```
python -m pip install -e ".[dev]"            # browser tests also: ".[screenshots]" + python -m playwright install chromium
soberbull demo --no-open --port 8765         # dashboard on invented data (rebuilt each start); `soberbull dashboard` = real data
python -m ruff check src tests scripts       # never --fix blindly (see Pitfalls)
python -m ruff format src tests scripts      # CI uses --check
python -m mypy                               # config in pyproject: files=src
python -m pytest -q -n auto                  # all cores, ~2 min; one test: `-k name` without `-n auto`; tests/test_desk_browser.py skips without Playwright+Chromium
python scripts/screenshots.py --only overview,editor   # retake README pictures when a page changed
python scripts/ui_audit.py                   # screenshots at 1280 and 390 px, light and dark, plus overflow report
```
A hook formats a Python file after each Edit/Write and reports lint errors; if an Edit says the text is not found, re-read the file.

## Architecture rails
- Connectors fetch and parse only (one contract: id, kind, needs, terms, limits, status in `connectors/builtin.py`); the store, analytics and builders know nothing of screens. All interfaces call the same plain-text builders.
- Dashboard: one module per page with `routes(ctx)`; HTML lives in Python strings, third-party text always through `esc`. Pages are widgets (`dashboard/desk/`): a function `Data -> HTML` plus `@widget(...)`, optional `JUMP_LABELS`, `brand=`. Both desks (Overview and symbol page) draw widgets as cards (`.desk.cards`): use container queries, a widget can be 3 to 12 columns wide.
- No scripts on any page except two files from this server (`script-src 'self'`): `static/desk.js` on the edit pages and `static/live.js` on a page that waits for a fetch or while a collection runs (progress swap, plain reload in `<noscript>` as fallback; on pages without their own reload it only offers a reload link when done, so typing is never lost). No inline scripts, no external hosts, no new JS file without the maintainer's say.
- Billed or limited APIs get a cache, a daily budget (`[collect.budgets]`) and a monthly ledger (`connectors/spend.py`); a key never appears in a URL, log or message.
- Modules stay under 600 lines (a test enforces it). New dependencies need a reason; today: httpx, numpy, pandas.

## Conventions
- Python 3.11 compatible: no nested same-quote f-strings, no backslash inside f-string expressions, `pathlib`, nothing POSIX-only.
- `from __future__ import annotations`; typed; line length 100 (E501 is off only under `dashboard/`).
- Words for people, not jargon: plain labels, a glossary term for the rest (`glossary.TERMS`). Describe the past; never "signal", "buy" or a forecast (the two exceptions are asked for by a click and labelled: the AI analysis in `ai/analysis.py` and the AI reading in `ai/outlook.py`, which is scored later; an AI's tendency, never an order, never invented price targets). Say what is not known.
- A source is `experimental` until it ran live; fixtures come from real answers or are hand-made and labelled so. Demo data is invented and says so.
- Signed numbers go through `readable.signed` (no `-0.0`); percent/colour for a figure that rounds to zero is neutral.

## Pitfalls we hit
- `ruff check --fix` deletes an import added before its use. Add import and use together.
- CSS is stacked constants (`style.py` CSS, APPLE_CSS, LAYOUT_CSS, then `desk_css.py`): later rules win, bare element rules (`nav`, `label`, `.check`) leak into new components. Scope selectors; check phone width and dark mode.
- Sticky offsets use `var(--hh)` (header with ticker is ~90 px), not magic numbers.
- Adding a route -> `tests/test_dashboard_structure.py` URL list; a connector -> its env key in `tests/test_registry.py`; a source kind -> `registry.KINDS`, `setup_plain`, `readable`; a page -> `NAV` in `dashboard/context.py` (README picture list: `PAGES` in `scripts/screenshots.py` and its test).
- Tests run on a clean machine (`conftest.py` strips keys and env); a test sets what it needs. Browser tests: poll with `wait_js`, wait for the 180 ms debounced save and for smooth scrolling.
- The sandbox cannot reach most live hosts: say "not run live", never "works".

## UI standard (no generic AI look)
- One reading order per page: 1 where you stand (number and line first), 2 what needs a look, 3 details, 4 evidence. Hierarchy by size and space, not decoration.
- Every widget has all states: loading (pages refresh while a collection runs), empty (say what is missing and give one next step: button, Setup link or profile snippet), error (reason in words via `failure_words`, `note err`), hover, `:focus-visible`, disabled.
- Responsive from 390 to 1280 px with no horizontal page scroll; light and dark; keyboard reachable; labels and `aria-*` on controls; text contrast kept.
- Motion is CSS only, inside `prefers-reduced-motion: no-preference`, short and calm. Services get their mark and colour from `dashboard/brand.py` only.
- No abstraction for a single use; no dead code; no feature flags.

## Definition of Done
1. `ruff check`, `ruff format --check`, `mypy` and the full `pytest` are green (browser tests too where Playwright exists).
2. New behaviour has tests, including empty and error cases; a fixed bug has a regression test.
3. UI change: looked at in screenshots (1280 and 390 px, light and dark; `scripts/ui_audit.py`), README pictures retaken if a page changed.
4. Docs match: README and `docs/ARCHITECTURE.md` where users or structure are affected.
5. Honest labels: what ran live, what did not, what is experimental.
6. No secrets or user data committed. Work on a branch and open a pull request.
