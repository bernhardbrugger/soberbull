from __future__ import annotations

import pytest

from soberbull import registry
from soberbull.cli import main
from soberbull.connectors.base import ConnectorError
from soberbull.registry import ConnectorSpec


class _Dummy:
    name = "dummy"

    def search(self, query, since, until, limit=15):
        return []


def spec(**kw) -> ConnectorSpec:
    base = dict(id="demo", kind="news", title="Demo", factory=_Dummy, terms="Free, personal use.")
    return ConnectorSpec(**{**base, **kw})


@pytest.fixture
def clean():
    registry.reset()
    yield
    registry.reset()


def test_every_builtin_connector_passes_the_conformance_check(monkeypatch):
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "k")
    monkeypatch.setenv("SOBERBULL_CONTACT", "Test Person test@example.com")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456789:" + "a" * 35)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setenv("FRED_API_KEY", "a" * 32)
    monkeypatch.setenv("TWELVEDATA_API_KEY", "k")
    monkeypatch.setenv("SERPAPI_API_KEY", "k")
    monkeypatch.setenv("X_BEARER_TOKEN", "k")
    found = registry.specs()
    assert {(s.kind, s.id) for s in found} >= {
        ("prices", "binance"),
        ("prices", "alphavantage"),
        ("news", "alphavantage"),
        ("news", "nasdaq"),
        ("news", "gdelt"),
        ("filings", "sec"),
    }
    for s in found:
        registry.validate(s)
        assert s.terms.strip() and s.title.strip()
        assert registry.check_instance(s, registry.create(s.kind, s.id)) == [], s.id


def test_missing_settings_are_named_and_block_creation(monkeypatch):
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    s = registry.get("prices", "alphavantage")
    assert registry.missing_settings(s) == ["ALPHAVANTAGE_API_KEY"]
    with pytest.raises(ConnectorError, match="set ALPHAVANTAGE_API_KEY first"):
        registry.create("prices", "alphavantage")
    assert registry.missing_settings(registry.get("prices", "binance")) == []


def test_unknown_connector_lists_the_known_ones():
    with pytest.raises(ConnectorError, match="known: .*binance"):
        registry.get("prices", "nope")


@pytest.mark.parametrize(
    "kw,msg",
    [
        ({"kind": "weather"}, "kind must be one of"),
        ({"id": "Bad Id"}, "lowercase"),
        ({"terms": " "}, "terms are required"),
        ({"status": "great"}, "status must be one of"),
        ({"factory": "x"}, "factory must be callable"),
    ],
)
def test_invalid_specs_are_refused(clean, kw, msg):
    with pytest.raises(ValueError, match=msg):
        registry.register(spec(**kw))


def test_duplicates_are_refused(clean):
    registry.register(spec())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(spec())
    registry.register(spec(kind="filings"))


def test_check_instance_reports_what_is_missing():
    class NoMethod:
        pass

    problems = registry.check_instance(spec(kind="prices"), NoMethod())
    assert "object has no `name`" in problems and any("daily" in p for p in problems)


class _EntryPoint:
    def __init__(self, name, loader):
        self.name, self._loader = name, loader

    def load(self):
        return self._loader()


def test_plugins_are_added_and_a_broken_plugin_is_reported_not_fatal(clean, monkeypatch):
    def boom():
        raise RuntimeError("import failed")

    eps = [
        _EntryPoint("good", lambda: spec(id="plugin-one")),
        _EntryPoint("many", lambda: [spec(id="plugin-two"), spec(id="plugin-three")]),
        _EntryPoint("broken", boom),
        _EntryPoint("dup", lambda: spec(id="plugin-one")),
    ]
    monkeypatch.setattr(registry.metadata, "entry_points", lambda group: eps)
    ids = {s.id for s in registry.specs("news")}
    assert {"plugin-one", "plugin-two", "plugin-three", "nasdaq"} <= ids
    errors = registry.plugin_errors()
    assert any("broken" in e and "import failed" in e for e in errors)
    assert any("dup" in e and "already registered" in e for e in errors)


def test_connectors_command_text_and_json(capsys, monkeypatch):
    monkeypatch.setenv("SOBERBULL_CONTACT", "Test Person test@example.com")
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    assert main(["connectors", "--verbose"]) == 0
    out = capsys.readouterr().out
    assert "prices:" in out and "news:" in out and "filings:" in out
    assert "needs ALPHAVANTAGE_API_KEY" in out and "terms:" in out
    assert main(["connectors", "--kind", "filings", "--json"]) == 0
    import json

    rows = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in rows] == ["sec"] and rows[0]["ready"] is True
