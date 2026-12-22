from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from soberbull import cli, registry
from soberbull.connectors import ConnectorError
from soberbull.connectors import series as series_mod
from soberbull.connectors.series import EUROSTAT_SERIES, parse_jsonstat

FIX = Path(__file__).parent / "fixtures"


def js(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_inflation_comes_out_as_monthly_values_oldest_first():
    df = parse_jsonstat(js("eurostat_hicp_ecoicop2_AT_trimmed.json"), "INFL_AT")
    assert df.index.is_monotonic_increasing and df.index[-1] == pd.Timestamp("2026-10-01")
    assert list(df["value"].tail(3)) == [2.9, 3.6, 3.5] and len(df) == 10


def test_a_quarterly_label_becomes_the_first_day_of_the_quarter():
    df = parse_jsonstat(js("eurostat_gdp_growth_AT_trimmed.json"), "GDP_AT")
    assert df.index[-1] == pd.Timestamp("2026-07-01") and df.index[0] == pd.Timestamp("2025-01-01")
    assert list(df["value"].tail(3)) == [0.3, -0.1, 0.2]  # a negative quarter keeps its sign


def test_unemployment_is_read_from_the_same_format():
    df = parse_jsonstat(js("eurostat_unemployment_AT_trimmed.json"), "UNEMP_AT")
    assert df.index[-1] == pd.Timestamp("2026-09-01") and list(df["value"].tail(3)) == [
        6.2,
        6.7,
        6.3,
    ]


def test_a_series_that_has_ended_is_explained_not_returned_empty():
    # the real answer for the old HICP dataset after its last month (December 2025)
    with pytest.raises(ConnectorError, match="ended or been replaced"):
        parse_jsonstat(js("eurostat_empty_answer_series_ended.json"), "OLD")
    with pytest.raises(ConnectorError, match="not JSON-stat"):
        parse_jsonstat({"nope": 1}, "X")


def test_filters_that_leave_several_series_are_refused_instead_of_mixed_up():
    doc = js("eurostat_hicp_ecoicop2_AT_trimmed.json")
    doc["size"][doc["id"].index("coicop18")] = 2  # as if the category had not been fixed
    with pytest.raises(ConnectorError, match="single series"):
        parse_jsonstat(doc, "X")


def test_missing_periods_are_skipped_and_an_unreadable_label_is_ignored():
    doc = js("eurostat_hicp_ecoicop2_AT_trimmed.json")
    doc["value"].pop("0")  # the first month has no value
    doc["dimension"]["time"]["category"]["index"]["not a period"] = 99
    df = parse_jsonstat(doc, "X")
    assert len(df) == 9 and df.index[0] == pd.Timestamp("2026-02-01")


def test_the_request_names_the_dataset_the_filters_and_a_start_year(monkeypatch):
    seen = {}

    def fake(url, params=None, **kw):
        seen.update(params, url=url)
        return js("eurostat_hicp_ecoicop2_AT_trimmed.json")

    monkeypatch.setattr(series_mod, "get_json", fake)
    df = registry.create("macro", "eurostat").series("infl_at", days=400)
    assert seen["url"].endswith("/data/prc_hicp_minr") and seen["geo"] == "AT"
    assert seen["coicop18"] == "TOTAL" and seen["unit"] == "RCH_A" and seen["format"] == "JSON"
    assert 2000 < seen["sinceTimePeriod"] < 3000 and len(df) == 10
    for bad in ("", "NOPE", "INFL_XX", "prc_hicp_minr"):
        with pytest.raises(ConnectorError, match="is not one of"):
            registry.create("macro", "eurostat").series(bad)


def test_an_unavailable_dataset_is_named_not_shown_as_an_address(monkeypatch):
    real = js("eurostat_bad_dataset_error.json")  # what Eurostat answers for an unknown dataset
    assert real["error"][0]["status"] == 404

    def fake(url, params=None, **kw):
        raise ConnectorError(f"{url}: HTTP 404")

    monkeypatch.setattr(series_mod, "get_json", fake)
    with pytest.raises(ConnectorError) as err:
        registry.create("macro", "eurostat").series("INFL_AT")
    assert str(err.value) == "eurostat: dataset prc_hicp_minr is not available"


def test_every_alias_selects_exactly_one_series_by_construction():
    datasets = {"prc_hicp_minr": 3, "une_rt_m": 5, "namq_10_gdp": 4}  # filters that fix a series
    assert len(EUROSTAT_SERIES) == 11
    for alias, (dataset, filters) in EUROSTAT_SERIES.items():
        assert dataset in datasets and len(filters) == datasets[dataset], alias
        assert "geo" in filters and alias.split("_")[1] in ("AT", "DE", "EA"), alias
    # the old inflation dataset ended in December 2025; no alias may point at it any more
    assert not any(d in ("prc_hicp_manr", "prc_hicp_cann") for d, _ in EUROSTAT_SERIES.values())


def test_eurostat_is_registered_without_a_key_and_changes_show_in_points(monkeypatch, capsys):
    spec = registry.get("macro", "eurostat")
    assert not spec.needs and spec.change_as == "points" and "ECOICOP 2" in spec.limits
    assert registry.series_id_problem("eurostat:INFL_AT") is None
    monkeypatch.setattr(
        series_mod, "get_json", lambda *a, **k: js("eurostat_gdp_growth_AT_trimmed.json")
    )
    assert cli.main(["macro", "eurostat:GDP_AT", "--last", "3"]) == 0
    out = capsys.readouterr().out
    assert "GDP_AT" in out and "0.2" in out and "eurostat" in out
