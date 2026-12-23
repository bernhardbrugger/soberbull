"""Look at every dashboard page the way a visitor does: a phone and a desktop, light and dark.

Starts the dashboard on the invented demo data (nothing of yours is touched), opens each page at
390 and 1280 px in both colour schemes, and reports what a screenshot alone would not say:
a page that does not answer 200, a script error in the console, a page wider than the window
(horizontal scroll), and an element that sticks out of the window outside a scrolling frame.
The screenshots are written to `ui-audit/` (git-ignored) so they can be opened and read.

    python scripts/ui_audit.py                  # all pages, all four looks
    python scripts/ui_audit.py --pages /,/portfolio --widths 390
    python scripts/ui_audit.py --out some/folder

Needs the extras for the README pictures: pip install -e ".[screenshots]" and a Chromium
(python -m playwright install chromium). Exit code 1 when a problem was found.
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

PAGES = (
    "/today", "/more", "/", "/?edit=1", "/s/ACMEX", "/s/ACMEX?edit=1", "/portfolio", "/journal",
    "/scan", "/brief",
    "/explore", "/explore?symbol=ACMEX&run=1", "/setup", "/profile", "/peers?symbol=ACMEX",
    "/ideas",
    "/hypotheses",
    "/next",
    "/next/ACMEX",
    "/next/HOOLI",
    "/industries",
    "/voices",
    "/assistant", "/analyze/ACMEX", "/lab/ACMEX", "/lab/scripts", "/search?q=acme",
    "/ask", "/ask?q=how+is+ACMEX+doing%3F",
    "/s/ACMEX/basket", "/daily", "/runs", "/glossary",
)  # fmt: skip
WIDTHS = (390, 1280)
SCHEMES = ("light", "dark")
INSIDE_A_SCROLLING_FRAME = (
    ".tablewrap,.tape,nav,.jump,.tools,pre,.chartbox,svg,.wres,.views,.symacts"
)
FIND_OVERFLOW = """(skip) => {
  const vw = window.innerWidth, out = [];
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0 || el.closest(skip)) continue;
    if (r.right > vw + 1) {
      out.push(el.tagName.toLowerCase() + '.' + String(el.className).slice(0, 40));
    }
  }
  return {wide: document.documentElement.scrollWidth > vw + 1, sticking: out.slice(0, 5)};
}"""


def slug(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", path).strip("-") or "home"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Screenshots and layout checks of every page.")
    ap.add_argument("--out", default=str(HERE.parent / "ui-audit"), help="folder for the pictures")
    ap.add_argument("--pages", help="comma separated paths (default: all)")
    ap.add_argument("--widths", help="comma separated widths in px (default: 390,1280)")
    ap.add_argument("--chromium", help="path to a Chromium (else SOBERBULL_CHROMIUM or the usual)")
    args = ap.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('error: pip install -e ".[screenshots]" and python -m playwright install chromium')
        return 2
    import screenshots as shots

    pages = tuple(args.pages.split(",")) if args.pages else PAGES
    widths = tuple(int(w) for w in args.widths.split(",")) if args.widths else WIDTHS
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="soberbull-audit-") as tmp:
        with shots.DemoServer(Path(tmp) / "demo") as server, sync_playwright() as pw:
            launch = ["--no-sandbox"] if hasattr(__import__("os"), "geteuid") else []
            browser = pw.chromium.launch(
                executable_path=shots.find_chromium(args.chromium), args=launch
            )
            for width in widths:
                for scheme in SCHEMES:
                    ctx = browser.new_context(
                        viewport={"width": width, "height": 900}, color_scheme=scheme
                    )
                    page = ctx.new_page()
                    where = f"{width}px {scheme}"
                    errors: list[str] = []
                    page.on("pageerror", lambda e, errors=errors: errors.append(str(e)[:120]))
                    page.on(
                        "console",
                        lambda m, errors=errors: (
                            errors.append(m.text[:120]) if m.type == "error" else None
                        ),
                    )
                    page.goto(f"{server.url}/?token={server.token}")
                    for path in pages:
                        errors.clear()
                        response = page.goto(server.url + path)
                        page.wait_for_timeout(700)
                        if response is None or response.status != 200:
                            problems.append(
                                f"{where} {path}: answered {response and response.status}"
                            )
                            continue
                        found = page.evaluate(FIND_OVERFLOW, INSIDE_A_SCROLLING_FRAME)
                        if found["wide"]:
                            problems.append(f"{where} {path}: the page scrolls sideways")
                        if found["sticking"]:
                            problems.append(
                                f"{where} {path}: sticks out: {', '.join(found['sticking'])}"
                            )
                        problems += [f"{where} {path}: console: {e}" for e in errors]
                        page.screenshot(
                            path=str(out / f"{slug(path)}-{width}-{scheme}.png"),
                            full_page=True,
                            animations="disabled",  # lines drawn, not caught mid-way
                        )
                    ctx.close()
            browser.close()
    count = len(pages) * len(widths) * len(SCHEMES)
    print(f"{count} pictures in {out}")
    for line in problems:
        print("PROBLEM", line)
    print("clean" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
