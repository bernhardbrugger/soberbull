"""scripts/screenshots.py retakes the README pictures from the demo. The pure parts are tested
everywhere; the part that needs a browser runs only where Playwright and a Chromium are present."""

from __future__ import annotations

import importlib.util
import re
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "screenshots_script", ROOT / "scripts" / "screenshots.py"
)
shots = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shots)  # type: ignore[union-attr]

DEMO_ENV = (
    "SOBERBULL_STORE", "SOBERBULL_CONFIG", "SOBERBULL_UI", "SOBERBULL_CACHE", "SOBERBULL_DEMO",
)  # fmt: skip


def readme_pictures() -> set[str]:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    return set(re.findall(r"\(docs/screenshots/([^)\s]+)\)", text))


def test_the_script_writes_exactly_the_pictures_the_readme_shows():
    assert readme_pictures() == set(shots.outputs())
    assert shots.outputs()[-1] == "tour.gif" and len(shots.PAGES) == 10


def test_the_committed_pictures_are_the_size_the_script_makes():
    Image = pytest.importorskip("PIL.Image")
    for name, _, height in shots.PAGES:
        with Image.open(ROOT / "docs" / "screenshots" / f"{name}.png") as img:
            assert img.size == (shots.WIDTH, height), name
    with Image.open(ROOT / "docs" / "screenshots" / shots.TOUR) as gif:
        assert (
            gif.n_frames == len(shots.PAGES) - len(shots.NOT_IN_TOUR)
            and gif.size[0] == shots.TOUR_WIDTH
        )


def test_a_free_port_can_be_bound():
    port = shots.free_port()
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))
    assert 1024 <= port <= 65535


def test_unknown_pages_are_refused_before_anything_starts(capsys):
    assert shots.main(["--only", "overview,nope"]) == 2
    assert "unknown page(s) ['nope']" in capsys.readouterr().out


def test_the_browser_is_looked_up_in_order(tmp_path, monkeypatch):
    one, two = tmp_path / "one", tmp_path / "two"
    one.write_text("x")
    two.write_text("x")
    monkeypatch.delenv("SOBERBULL_CHROMIUM", raising=False)
    monkeypatch.setattr(shots, "CHROMIUM_GUESSES", ())
    assert shots.find_chromium(None) is None
    monkeypatch.setenv("SOBERBULL_CHROMIUM", str(two))
    assert shots.find_chromium(None) == str(two)
    assert shots.find_chromium(str(one)) == str(one)  # an explicit choice wins
    assert shots.find_chromium(str(tmp_path / "missing")) == str(two)


def test_pictures_are_shrunk_to_a_palette_without_changing_their_size(tmp_path):
    import random

    Image = pytest.importorskip("PIL.Image")
    noise = random.Random(3).randbytes(200 * 120 * 3)  # many colours: a PNG of it is large
    src, dst = tmp_path / "in.png", tmp_path / "out.png"
    Image.frombytes("RGB", (200, 120), noise).save(src)
    size = shots.shrink(src, dst)
    with Image.open(dst) as out:
        assert out.size == (200, 120) and out.mode == "P"
        assert len(out.getcolors(maxcolors=300)) <= 256
    assert size == dst.stat().st_size < src.stat().st_size


def test_the_tour_pads_every_frame_to_one_size_and_loops_forever(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    paths = []
    for i, height in enumerate((300, 200, 250)):
        p = tmp_path / f"{i}.png"
        Image.new("RGB", (400, height), (10 + 60 * i, 20, 90)).save(p)  # different, or they merge
        paths.append(p)
    gif = tmp_path / "tour.gif"
    shots.make_tour(paths, gif, width=200, seconds=1.5)
    with Image.open(gif) as g:
        assert g.n_frames == 3 and g.size == (200, 150)  # the tallest, scaled to 200 wide
        assert g.info["loop"] == 0 and g.info["duration"] == 1500


# ── with a real browser ───────────────────────────────────────────────────────────────────────


def have_browser() -> bool:
    try:
        import PIL  # noqa: F401
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return shots.find_chromium(None) is not None


@pytest.mark.skipif(not have_browser(), reason="needs Playwright, Pillow and a Chromium")
def test_the_script_retakes_every_picture_from_the_demo(tmp_path, monkeypatch):
    from PIL import Image

    for name in DEMO_ENV:  # the script points this process at a demo folder; put it back after
        monkeypatch.setenv(name, "x")
    out = tmp_path / "out"
    assert shots.main(["--out", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == sorted(shots.outputs())
    for name, _, height in shots.PAGES:
        with Image.open(out / f"{name}.png") as img:
            assert img.size == (shots.WIDTH, height)
        assert (out / f"{name}.png").stat().st_size < 400_000
    with Image.open(out / shots.TOUR) as gif:
        assert gif.n_frames == len(shots.PAGES) - len(shots.NOT_IN_TOUR)
    assert (out / shots.TOUR).stat().st_size < 1_000_000
