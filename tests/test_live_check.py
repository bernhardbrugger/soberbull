"""scripts/live_check.py: the first real contact with sources that never ran live. Here it runs
against a pretend network only (httpx.get is replaced), so nothing leaves the machine."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "live_check_script", ROOT / "scripts" / "live_check.py"
)
live = importlib.util.module_from_spec(_spec)
sys.modules["live_check_script"] = live  # a dataclass in the script looks its module up
_spec.loader.exec_module(live)  # type: ignore[union-attr]

ANSWERS = {
    "apewisdom.io": {"results": [{"ticker": "GME", "rank": 1, "mentions": 90}]},
    "raw.githubusercontent.com": {
        "entries": [{"date": "2026-11-24", "top": [{"ticker": "NVDA", "rank": 1, "mentions": 5}]}]
    },
    "api.coingecko.com": {"coins": [{"item": {"symbol": "btc", "name": "Bitcoin"}}]},
}


def pretend_network(monkeypatch, answers=ANSWERS, fail: set[str] = frozenset()):
    calls: list[tuple[str, dict]] = []

    def get(url, params=None, headers=None, timeout=None, **kw):
        calls.append((url, dict(params or {})))
        host = url.split("/")[2]
        if host in fail:
            return httpx.Response(429, request=httpx.Request("GET", url))
        return httpx.Response(200, json=answers[host], request=httpx.Request("GET", url))

    monkeypatch.setattr(live.base.httpx, "get", get)
    return calls


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    monkeypatch.setattr("soberbull.connectors.base.time.sleep", lambda s: None)


def test_the_keyless_sources_are_asked_once_each_and_the_raw_answers_are_kept(
    tmp_path, monkeypatch, capsys
):
    calls = pretend_network(monkeypatch)
    code = live.main(["--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0 and "3 ok, 0 failed, 0 skipped" in out
    for line in ("apewisdom", "reddit-board", "coingecko"):
        assert f"ok    {line}" in out
    assert "1 rows, first: GME" in out and "first: BTC" in out
    assert len(calls) == 3  # no retries, no other source
    saved = json.loads((tmp_path / "coingecko.json").read_text())
    assert saved["result"] == "ok" and saved["answers"][0]["status"] == 200
    assert "Bitcoin" in saved["answers"][0]["body"] and saved["checked"].startswith("20")
    assert "connectors/builtin.py" in out  # what to do next, in words


def test_a_failing_source_is_reported_in_words_and_does_not_stop_the_others(
    tmp_path, monkeypatch, capsys
):
    pretend_network(monkeypatch, fail={"apewisdom.io"})
    code = live.main(["--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1 and "2 ok, 1 failed" in out
    assert "FAIL  apewisdom" in out and "ok    coingecko" in out
    assert (tmp_path / "apewisdom.json").exists()  # even a failure leaves its answer to read


def test_only_picks_one_and_unknown_names_are_refused(tmp_path, monkeypatch, capsys):
    calls = pretend_network(monkeypatch)
    assert live.main(["--only", "coingecko", "--out", str(tmp_path)]) == 0
    assert [u.split("/")[2] for u, _ in calls] == ["api.coingecko.com"]
    assert live.main(["--only", "nope"]) == 2 and "unknown source" in capsys.readouterr().out


def test_keyed_and_billed_sources_wait_for_their_name_and_a_missing_key_is_a_skip(
    tmp_path, monkeypatch, capsys
):
    calls = pretend_network(monkeypatch)
    monkeypatch.setattr("soberbull.envvars.lookup", lambda name: (None, None))
    live.main(["--out", str(tmp_path)])
    assert "twelvedata" not in capsys.readouterr().out  # not asked, not even listed
    code = live.main(["--include", "twelvedata,fred,x,google-trends", "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0 and "skip  twelvedata    needs TWELVEDATA_API_KEY" in out
    assert "skip  x             needs X_BEARER_TOKEN" in out and "skip  fred" in out
    assert "skip  google-trends needs SERPAPI_API_KEY" in out
    assert not [c for c in calls if "twelvedata" in c[0] or "x.com" in c[0]]  # nothing was sent


def test_a_billed_source_with_a_key_says_so_and_never_records_the_key(
    tmp_path, monkeypatch, capsys
):
    secret = "sk-very-secret-123"
    monkeypatch.setenv("SERPAPI_API_KEY", secret)
    monkeypatch.setenv("SOBERBULL_CACHE", str(tmp_path / "cache"))
    trends = {
        "interest_over_time": {
            "timeline_data": [
                {"timestamp": "1760918400", "values": [{"extracted_value": 40}]},
                {"timestamp": "1761004800", "values": [{"extracted_value": 55}]},
            ]
        }
    }
    calls = pretend_network(monkeypatch, {"serpapi.com": trends})
    code = live.main(
        ["--only", "google-trends", "--include", "google-trends", "--out", str(tmp_path)]
    )
    out = capsys.readouterr().out
    assert code == 0 and "billed: this makes real, paid requests" in out
    assert "2 points" in out and calls[0][1]["api_key"] == secret  # the connector sent it ...
    raw = (tmp_path / "google-trends.json").read_text()
    assert secret not in raw and "api_key" not in raw  # ... and the record never has it
    assert secret not in out


def test_parameters_that_look_like_keys_are_dropped_from_the_record():
    kept = live.clean_params({"q": "x", "api_key": "a", "apikey": "b", "Bearer_Token": "c", "n": 1})
    assert kept == {"q": "x", "n": 1} and live.clean_params(None) == {}


def test_the_patched_network_is_put_back_even_after_a_failure(tmp_path, monkeypatch):
    real = live.base.httpx.get
    pretend_network(monkeypatch, fail={"api.coingecko.com"})
    patched = live.base.httpx.get
    live.main(["--only", "coingecko", "--out", str(tmp_path)])
    assert live.base.httpx.get is patched and patched is not real


def test_the_industry_check_fails_when_a_known_neighbour_is_missing(monkeypatch):
    from soberbull.connectors.industry import Industry, Member

    class Source:
        members = [Member("NVDA", "NVIDIA CORP", 1), Member("AMD", "AMD", 9)]

        def industry(self, ticker):
            return Industry("3674", "Semiconductors", 5, self.members)

    providers = type("P", (), {"industry": lambda self: Source()})()
    assert "2 listed, first: NVDA, AMD" in live._industry(providers)
    Source.members = [Member("AMD", "AMD", 9)]
    with pytest.raises(live.ConnectorError, match="does not hold NVDA"):
        live._industry(providers)
