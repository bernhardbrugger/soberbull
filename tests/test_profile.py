from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from soberbull import profile
from soberbull.cli import main
from soberbull.profile import ProfileError, parse, resolve

from .conftest import FixturePrices

FULL = """
store = true

[defaults]
provider = "alphavantage"
news = "nasdaq"
filings = false

[watchlists]
semis = ["mu", "NVDA"]

[symbols.MU]
benchmark = "smh"
peers = ["NVDA", "AMD"]
filings = true
query = "Micron"

[symbols.BTCUSDT]
provider = "binance"
news = "none"
"""


def test_a_full_profile_is_read_and_normalised():
    p = parse(FULL)
    assert p.store is True and p.watchlists["semis"] == ("MU", "NVDA")
    assert p.symbols["MU"].benchmark == "SMH" and p.symbols["MU"].peers == ("NVDA", "AMD")
    assert p.defaults.news == "nasdaq" and p.symbols["BTCUSDT"].news == "none"


def test_every_problem_is_reported_in_one_go():
    bad = """
bogus = 1
[defaults]
provider = "nope"
news = 5
filings = "yes"
extra = true
[watchlists]
"bad name" = ["MU"]
ok = ["MU", "a b"]
[symbols."x y"]
[symbols.MU]
peers = ["A", "B", "C", "D", "E"]
benchmark = "no way!"
query = ""
"""
    with pytest.raises(ProfileError) as exc:
        parse(bad)
    msg = str(exc.value)
    for part in (
        "bogus: unknown section",
        "defaults.provider",
        "defaults.news",
        "defaults.filings",
        "defaults.extra: unknown setting",
        "watchlists.bad name",
        "watchlists.ok",
        "symbols: not a ticker symbol",
        "symbols.MU.peers: a list of at most 4",
        "symbols.MU.benchmark",
        "symbols.MU.query",
    ):
        assert part in msg, part


def test_invalid_toml_and_wrong_shapes_are_refused():
    with pytest.raises(ProfileError, match="not valid TOML"):
        parse("[defaults")
    with pytest.raises(ProfileError, match="symbols: must be a table"):
        parse('symbols = "MU"')
    with pytest.raises(ProfileError, match="store: true or false"):
        parse('store = "yes"')


def test_a_missing_file_is_an_empty_profile(tmp_path):
    p = profile.load(tmp_path / "none.toml")
    assert p.path is None and p.symbols == {} and p.defaults == profile.Settings()


def test_precedence_flag_then_symbol_then_defaults_then_builtin():
    p = parse(FULL)
    r = resolve(p, "mu")
    assert (r.provider, r.benchmark, r.peers, r.news, r.filings, r.query) == (
        "alphavantage",
        "SMH",
        ("NVDA", "AMD"),
        "nasdaq",
        True,
        "Micron",
    )
    assert r.sources == {
        "provider": "defaults",
        "benchmark": "symbol",
        "peers": "symbol",
        "news": "defaults",
        "filings": "symbol",
        "query": "symbol",
    }
    r2 = resolve(p, "MU", news="none", filings=False, peers=["X"])
    assert r2.news == "none" and r2.filings is False and r2.peers == ("X",)
    assert r2.sources["news"] == "flag" and r2.sources["benchmark"] == "symbol"
    other = resolve(p, "AAPL")
    assert other.benchmark is None and other.peers == () and other.sources["benchmark"] == "unset"
    assert other.provider == "alphavantage" and other.sources["provider"] == "defaults"


def test_builtin_defaults_know_crypto_pairs():
    empty = profile.Profile()
    crypto = resolve(empty, "BTCUSDT")
    assert crypto.provider == "binance" and crypto.news == "none"
    stock = resolve(empty, "MU")
    assert (stock.provider, stock.news, stock.filings) == ("alphavantage", "alphavantage", False)
    assert stock.sources["provider"] == "built-in"


def test_init_writes_a_valid_starter_and_refuses_to_overwrite(tmp_path):
    path = tmp_path / "sub" / "config.toml"
    assert profile.init(path) == path
    prof = profile.load(path)
    assert "MU" in prof.symbols and "semis" in prof.watchlists
    with pytest.raises(ProfileError, match="already exists"):
        profile.init(path)


def test_add_symbol_appends_keeps_comments_and_restores_on_error(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text('# my notes\n[defaults]\nnews = "none"\n', encoding="utf-8")
    profile.add_symbol(
        "nvda", path, benchmark="smh", peers=["AMD", "MU"], filings=True, query="Nvidia"
    )
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# my notes\n") and "[symbols.NVDA]" in text
    assert "filings = true" in text
    assert profile.load(path).symbols["NVDA"].peers == ("AMD", "MU")
    with pytest.raises(ProfileError, match="already has"):
        profile.add_symbol("NVDA", path)
    with pytest.raises(ProfileError, match="at most 4"):
        profile.add_symbol("AMD", path, peers=["A", "B", "C", "D", "E"])
    assert path.read_text(encoding="utf-8") == text
    fresh = tmp_path / "new.toml"
    with pytest.raises(ProfileError):
        profile.add_symbol("AMD", fresh, news="nope")
    assert not fresh.exists()
    with pytest.raises(ProfileError, match="not a ticker"):
        profile.add_symbol("a b", path)


def test_cli_config_commands(tmp_path, capsys):
    cfg = str(tmp_path / "c.toml")
    assert main(["--config", cfg, "config", "path"]) == 0
    assert "does not exist yet" in capsys.readouterr().out
    assert main(["--config", cfg, "config", "validate"]) == 0
    assert "No profile file yet" in capsys.readouterr().out
    assert main(["--config", cfg, "config", "init"]) == 0
    assert main(["--config", cfg, "config", "init"]) == 2
    capsys.readouterr()
    add = ["--config", cfg, "config", "add-symbol", "aapl", "--news", "none", "--no-filings"]
    assert main(add) == 0
    assert main(["--config", cfg, "config", "validate"]) == 0
    assert "OK:" in capsys.readouterr().out.splitlines()[-1]
    assert main(["--config", cfg, "config", "show", "MU"]) == 0
    shown = capsys.readouterr().out
    assert "benchmark  SMH" in shown and "(symbol)" in shown
    assert main(["--config", cfg, "config", "show"]) == 0
    assert "watchlists:" in capsys.readouterr().out


def test_explain_move_uses_the_profile_when_flags_are_left_out(tmp_path, monkeypatch, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        'store = true\n[symbols.BTCUSDT]\nprovider = "binance"\nbenchmark = "ETHUSDT"\n'
        'peers = ["SOLUSDT"]\nnews = "none"\n',
        encoding="utf-8",
    )
    seen = {}

    def fake_provider(name, csv_dir=None):
        seen["provider"] = name
        return FixturePrices()

    monkeypatch.setattr("soberbull.cli.price_provider", fake_provider)
    day = ["--date", "2026-04-15", "--json"]
    code = main(["--config", str(cfg), "explain-move", "btcusdt", *day])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and seen["provider"] == "binance"
    assert [f["kind"] for f in out["findings"]][:4] == ["size", "volume", "market", "peers"]
    assert Path(os.environ["SOBERBULL_STORE"]).exists()
    flags = ["--no-store", "--benchmark", "SOLUSDT", *day]
    assert main(["--config", str(cfg), "explain-move", "BTCUSDT", *flags]) == 0
    assert json.loads(capsys.readouterr().out)["findings"]


def test_a_broken_profile_stops_explain_move_with_every_problem(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text('[defaults]\nprovider = "nope"\nnews = "x"\n', encoding="utf-8")
    code = main(["--config", str(cfg), "explain-move", "MU"])
    err = capsys.readouterr().err
    assert code == 2 and "2 problem(s)" in err and "defaults.provider" in err
