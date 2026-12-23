"""The README makes claims and shows pictures; these tests keep them from going stale."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from mcp import Client

from soberbull.mcp_server import create_server

from .test_mcp_server import OfflineProviders

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
NUMBERS = {
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "twenty-one": 21,
    "twenty-two": 22,
    "twenty-three": 23,
}  # fmt: skip


def local_links() -> list[str]:
    found = re.findall(r"!?\[[^\]]*\]\(([^)\s]+)\)", README)
    return [link for link in found if not link.startswith(("http://", "https://", "#", "mailto:"))]


def test_every_local_link_and_picture_in_the_readme_exists():
    links = local_links()
    assert any(link.endswith(".png") for link in links) and any(x.endswith(".gif") for x in links)
    missing = [link for link in links if not (ROOT / link.split("#")[0]).exists()]
    assert missing == []


def test_the_pictures_are_small_enough_for_a_repository():
    for link in local_links():
        if link.endswith((".png", ".gif")):
            assert (ROOT / link).stat().st_size < 1_000_000, link


async def test_the_readme_names_the_right_number_of_mcp_tools(tmp_path):
    async with Client(create_server(OfflineProviders(tmp_path))) as c:
        count = len((await c.list_tools()).tools)
    claims = re.findall(r"\b([\w-]+) (?:MCP tools|read-only tools)\b", README, flags=re.I)
    said = [NUMBERS[w.lower()] for w in claims if w.lower() in NUMBERS]
    assert said, "the README no longer says how many tools there are"
    assert set(said) == {count}, (said, count)


@pytest.mark.parametrize("word", ["Terminal look", "terminal page"])
def test_removed_features_are_not_advertised(word):
    # they may be mentioned once as removed, never described as available
    for line in README.splitlines():
        if word.lower() in line.lower():
            assert "removed" in line.lower(), line


def readme_commands() -> list[list[str]]:
    """Every `soberbull ...` line in the README's shell blocks, split like a shell would."""
    import shlex

    found = []
    for block in re.findall(r"```bash\n(.*?)```", README, flags=re.S):
        for line in re.sub(r"\\\n\s*", "", block).splitlines():
            line = line.split("  #")[0].strip()
            if line.startswith("soberbull "):
                found.append(shlex.split(line)[1:])
    return found


def test_every_soberbull_command_in_the_readme_parses():
    """A quickstart that no longer matches the command line is worse than none."""
    from soberbull.cli import build_parser

    commands = readme_commands()
    assert len(commands) >= 15
    for argv in commands:
        try:
            build_parser().parse_args(argv)
        except SystemExit as exc:  # argparse exits on a bad command
            raise AssertionError(
                f"README command does not parse: soberbull {' '.join(argv)}"
            ) from exc


def test_the_keyless_quickstart_uses_only_keyless_sources():
    start = README.index("## Your own data in five minutes, without a key")
    end = README.index("**What a key adds", start)
    text = README[start:end]
    assert "BTCUSDT" in text and "KEY" not in text and "keys set" not in text
