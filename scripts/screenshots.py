#!/usr/bin/env python3
"""Retake the README screenshots from `soberbull demo`.

    pip install -e ".[screenshots]"
    playwright install chromium          # once
    python scripts/screenshots.py

It builds the demo (invented companies, in a temporary folder), serves the dashboard on a free
port with every live request switched off, opens each page in a headless browser, crops it to a
fixed size, shrinks the PNGs (256 colours, no dithering) and rebuilds the animated tour. Nothing
of your own profile, store or keys is used: the process points at the temporary demo folder, and
the script refuses to save a page that does not carry the demo banner.

The pictures are written to `docs/screenshots/`. The README refers to them by name; a test keeps
the two lists in step. Retake them whenever a page changes (the dates and clock times in the
pictures are today's, because the dashboard reads the real clock).
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

WIDTH = 1280
# name, path, height of the cropped picture in pixels
PAGES = (
    ("today", "/today", 1180),
    ("overview", "/", 1180),
    ("editor", "/?edit=1", 1000),
    ("why", "/explore?symbol=ACMEX", 1500),
    ("symbol", "/s/ACMEX", 1180),
    ("portfolio", "/portfolio", 1180),
    ("scan", "/scan", 1180),
    ("hypotheses", "/hypotheses", 1180),
    ("next", "/next/ACMEX", 1180),
    ("voices", "/voices", 1180),
    ("journal", "/journal", 800),
)
# things to do on a page before it is photographed: ("click", text selector)
STEPS = {"why": (("click", "text=Explain the move"),)}
# a picture that starts at an element instead of at the top of the page
ANCHORS = {"why": "#result", "editor": "#editbar"}
TOUR = "tour.gif"
NOT_IN_TOUR = ("editor", "voices", "journal")  # the file stays under 1 MB
TOUR_WIDTH = 920
TOUR_COLOURS = 128
TOUR_SECONDS = 3.2
PNG_COLOURS = 256
SETTLE_MS = 1000  # the pages fade in
CHROMIUM_GUESSES = ("/opt/pw-browsers/chromium",)


def outputs() -> list[str]:
    """The file names this script writes, which the README may refer to."""
    return [f"{name}.png" for name, _, _ in PAGES] + [TOUR]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


# ── pictures ──────────────────────────────────────────────────────────────────────────────────


def shrink(src: Path, dst: Path, colours: int = PNG_COLOURS) -> int:
    """A palette PNG without dithering: flat dark screens lose nothing visible. Returns bytes."""
    from PIL import Image

    img = Image.open(src).convert("RGB")
    img.quantize(colors=colours, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(
        dst, optimize=True
    )
    return dst.stat().st_size


def make_tour(
    images: list[Path],
    dst: Path,
    width: int = TOUR_WIDTH,
    colours: int = TOUR_COLOURS,
    seconds: float = TOUR_SECONDS,
) -> int:
    """An endless animated GIF of the pictures, each `seconds` long. Frames are padded to one
    size with the page's own background colour. Returns bytes."""
    from PIL import Image

    frames = []
    for path in images:
        img = Image.open(path).convert("RGB")
        frames.append(img.resize((width, round(img.height * width / img.width)), Image.LANCZOS))
    tallest = max(f.height for f in frames)
    padded = []
    for f in frames:
        canvas = Image.new("RGB", (width, tallest), f.getpixel((2, f.height - 2)))
        canvas.paste(f, (0, 0))
        padded.append(
            canvas.quantize(
                colors=colours, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
            )
        )
    padded[0].save(
        dst,
        save_all=True,
        append_images=padded[1:],
        duration=int(seconds * 1000),
        loop=0,
        optimize=True,
        disposal=2,
    )
    return dst.stat().st_size


# ── the demo, served ──────────────────────────────────────────────────────────────────────────


class DemoServer:
    """The dashboard on the demo data, in a thread of this process, on a free port."""

    def __init__(self, folder: Path):
        from soberbull import demo, demo_sources
        from soberbull.dashboard import create_app

        demo.build(folder)
        demo.use(folder)
        self.port = free_port()
        self.token = "screenshots-token"
        self.app = create_app(self.token, self.port, demo_sources.DemoProviders())
        self.server = None
        self.thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> DemoServer:
        import uvicorn

        config = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.time() + 20
        while not self.server.started:
            if time.time() > deadline:
                raise RuntimeError("the demo dashboard did not start")
            time.sleep(0.05)
        return self

    def __exit__(self, *exc) -> None:
        if self.server is not None:
            self.server.should_exit = True
        if self.thread is not None:
            self.thread.join(timeout=10)


def find_chromium(explicit: str | None) -> str | None:
    """A browser to use: the one asked for, then SOBERBULL_CHROMIUM, then Playwright's own."""
    for candidate in (explicit, os.environ.get("SOBERBULL_CHROMIUM"), *CHROMIUM_GUESSES):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def capture(base: str, token: str, raw: Path, names: set[str], chromium: str | None, light: bool):
    """One full-page picture per page, cropped from the top. Refuses a page that is not the demo."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        args = ["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []
        browser = pw.chromium.launch(executable_path=chromium, args=args)
        try:
            context = browser.new_context(
                viewport={"width": WIDTH, "height": 900},
                color_scheme="light" if light else "dark",
                device_scale_factor=1,
            )
            page = context.new_page()
            page.goto(f"{base}/?token={token}")
            for name, path, height in PAGES:
                if name not in names:
                    continue
                response = page.goto(base + path)
                if response is None or response.status != 200:
                    raise RuntimeError(
                        f"{path} answered {response.status if response else 'nothing'}"
                    )
                for action, target in STEPS.get(name, ()):
                    if action == "click":
                        page.click(target)
                        page.wait_for_load_state()
                if "every company, price and filing here is invented" not in page.content():
                    raise RuntimeError(f"{path} does not carry the demo banner: not saving it")
                page.wait_for_timeout(SETTLE_MS)
                page.evaluate("window.scrollTo(0, 0)")  # the sticky header belongs at the top
                top = 0
                if name in ANCHORS:
                    box = page.locator(ANCHORS[name]).bounding_box()
                    if box is None:
                        raise RuntimeError(f"{ANCHORS[name]} is not on {path}")
                    top = max(0, int(box["y"]) - 6)
                page.screenshot(
                    path=str(raw / f"{name}.png"),
                    full_page=True,
                    animations="disabled",  # a full-page picture would catch drawing lines mid-way
                    clip={"x": 0, "y": top, "width": WIDTH, "height": height},
                )
        finally:
            browser.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Retake the README screenshots from the demo.")
    ap.add_argument("--out", default=str(ROOT / "docs" / "screenshots"), help="where to write them")
    ap.add_argument("--only", help="comma separated: " + ", ".join(n for n, _, _ in PAGES))
    ap.add_argument("--no-tour", action="store_true", help="do not rebuild the animated tour")
    ap.add_argument("--light", action="store_true", help="light colour scheme instead of dark")
    ap.add_argument("--chromium", help="path to a Chromium to use (else SOBERBULL_CHROMIUM)")
    args = ap.parse_args(argv)

    known = {n for n, _, _ in PAGES}
    names = set(args.only.split(",")) if args.only else known
    if names - known:
        print(f"error: unknown page(s) {sorted(names - known)}; choose from {sorted(known)}")
        return 2
    try:
        import PIL  # noqa: F401
        import playwright  # noqa: F401
    except ImportError:
        print('error: pip install -e ".[screenshots]" and run `playwright install chromium`')
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    chromium = find_chromium(args.chromium)
    with tempfile.TemporaryDirectory(prefix="soberbull-shots-") as tmp:
        work = Path(tmp)
        raw = work / "raw"
        raw.mkdir()
        with DemoServer(work / "demo") as demo_server:
            capture(demo_server.url, demo_server.token, raw, names, chromium, args.light)
        for name, _, _ in PAGES:
            if name in names:
                size = shrink(raw / f"{name}.png", out / f"{name}.png")
                print(f"  {name}.png  {size / 1024:.0f} KB")
        if not args.no_tour:
            names = [n for n, _, _ in PAGES if n not in NOT_IN_TOUR]
            frames = [out / f"{n}.png" for n in names if (out / f"{n}.png").exists()]
            size = make_tour(frames, out / TOUR)
            print(f"  {TOUR}  {size / 1024:.0f} KB  ({len(frames)} pictures)")
    print(f"Written to {out}. Look at them before you commit them.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
