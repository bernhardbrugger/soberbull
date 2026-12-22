"""Setup and Profile start from what a person wants and say things in plain words."""

from __future__ import annotations

from soberbull import profile as profile_mod
from soberbull import profile_plain, registry, setup_plain
from soberbull.dashboard.parts import SETTING_HELP


def label(name: str) -> str:
    return SETTING_HELP.get(name, (name, ""))[0]


def test_setup_lists_what_you_can_do_and_what_is_missing(monkeypatch):
    for name in ("ALPHAVANTAGE_API_KEY", "TWELVEDATA_API_KEY", "SOBERBULL_CONTACT", "FRED_API_KEY"):
        monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SOBERBULL_NO_REGISTRY", "1")
    caps = {c.title: c for c in setup_plain.capabilities(label)}
    assert caps["Crypto prices"].state == "ready"
    stocks = caps["US stock prices"]
    assert stocks.state == "needs" and "Alpha Vantage key or Twelve Data key" in stocks.detail
    sec = caps["SEC filings and insider trades"]
    assert sec.state == "needs" and "your your" not in sec.detail.lower()
    assert caps["Rates, inflation and positioning"].state == "partly"
    text = setup_plain.summary(list(caps.values()))
    assert "things work without more setup" in text and "US stock prices" in text


def test_a_key_is_ready_once_it_is_set(monkeypatch):
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "x" * 12)
    caps = {c.title: c for c in setup_plain.capabilities(label)}
    assert caps["US stock prices"].state == "ready"


def test_each_setting_says_what_it_unlocks():
    text = setup_plain.key_unlocks("ALPHAVANTAGE_API_KEY")
    assert "Alpha Vantage" in text and "daily prices" in text
    assert setup_plain.key_unlocks("NO_SUCH") == "nothing yet"
    assert setup_plain.display("ecb") == "ECB" and setup_plain.display("nyfed") == "New York Fed"


def test_every_setting_has_a_plain_label_and_every_source_a_heading():
    for spec in registry.specs():
        for name in spec.needs:
            assert name in SETTING_HELP, name
        assert spec.kind in setup_plain.HEADINGS, spec.kind


def test_a_symbol_reads_as_rows_with_their_origin():
    prof = profile_mod.Profile(
        defaults=profile_mod.Settings(provider="twelvedata"),
        symbols={"MU": profile_mod.Settings(benchmark="SMH", query="Micron", filings=True)},
    )
    rows = {w: (v, o) for w, v, o in profile_plain.symbol_rows(profile_mod.resolve(prof, "MU"))}
    assert rows["Prices"] == ("Twelve Data", "your default")
    assert rows["Compared with"] == ("SMH", "set for this symbol")
    assert rows["News"][0] == "Alpha Vantage, searching for “Micron”"
    assert rows["SEC filings and insider trades"] == ("on", "set for this symbol")


def test_the_summary_counts_symbols_lists_and_collection():
    off = profile_mod.Collect()
    text = " ".join(profile_plain.summary_sentences(4, 1, 3, "alphavantage", off, True))
    assert "You watch 4 symbols on 1 list." in text and "3 of them have" in text
    assert "Nothing collects by itself yet." in text and "local store is on" in text
    on = profile_mod.Collect(at="07:30", weekdays=True)
    assert "on weekdays at 07:30" in " ".join(
        profile_plain.summary_sentences(1, 1, 0, None, on, False)
    )


def test_the_collection_rows_name_series_and_limits_in_words():
    c = profile_mod.Collect(macro=("treasury:10Y-2Y",), events=("usgs",), at="07:30")
    rows = dict(profile_plain.collection_rows(c, True))
    assert rows["When it runs"] == "Every day at 07:30"
    assert "10 years minus 2 year" in rows["Economic series"] and rows["World events"] == "USGS"
    assert "Alpha Vantage: 20 requests a day" in rows["Daily limits (free plans)"]
    assert rows["Morning picture on Telegram"] == "on"
