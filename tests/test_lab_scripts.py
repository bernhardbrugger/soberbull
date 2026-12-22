"""Your own scripts in the lab: storage, the process they run in, the judging and the pages."""

from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd
import pytest

from soberbull import lab_scripts, profile, script_report, script_runner
from soberbull.store import Store

from .test_dashboard import ORIGIN, csrf_of, vault  # noqa: F401
from .test_lab import noise, stored

SMA = (
    "import json\nimport pandas as pd\n"
    'p = pd.read_csv("prices.csv", index_col=0)\n'
    'hold = (p["close"] > p["close"].rolling(50).mean()).astype(int).tolist()\n'
    'print(json.dumps({"positions": hold, "note": "above the 50-day average"}))\n'
)
PEEK = (  # holds when tomorrow's close is higher: it uses a day it should not know yet
    "import json\nimport pandas as pd\n"
    'p = pd.read_csv("prices.csv", index_col=0)["close"]\n'
    "print(json.dumps({'positions': (p.shift(-1) > p).astype(int).tolist()}))\n"
)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A config folder of its own (scripts live next to it) and no demo."""
    monkeypatch.setenv("SOBERBULL_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.delenv("SOBERBULL_DEMO", raising=False)
    return tmp_path


def frame(n: int = 400, seed: int = 1) -> pd.DataFrame:
    c = noise(seed, n)
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 100.0})


# ── storage and the switch ───────────────────────────────────────────────────────────────────


def test_names_are_plain_and_a_script_must_be_small_valid_python(home):
    assert lab_scripts.clean_name("My Idea.PY") == "my-idea"
    assert lab_scripts.clean_name("C:\\Users\\me\\sma_100.py") == "sma_100"
    assert lab_scripts.clean_name("../../etc/x.py") == "x"  # only the file name counts
    for bad in ("", "-x", "a" * 41, "x;y", ".py"):
        with pytest.raises(lab_scripts.ScriptError):
            lab_scripts.clean_name(bad)
    with pytest.raises(lab_scripts.ScriptError, match="at most 64 KB"):
        lab_scripts.save("big", b"x = 1\n" * 20000)
    with pytest.raises(lab_scripts.ScriptError, match="UTF-8"):
        lab_scripts.save("odd", b"\xff\xfe")
    with pytest.raises(lab_scripts.ScriptError, match="not valid Python on line 2"):
        lab_scripts.save("broken", b"x = 1\ndef (:\n")
    with pytest.raises(lab_scripts.ScriptError, match="empty"):
        lab_scripts.save("none", b"  \n")


def test_saving_keeps_a_version_per_content_and_a_limit_of_twenty(home):
    first = lab_scripts.save("a", b"x = 1\n")
    again = lab_scripts.save("a", b"x = 2\n")
    assert first.sha != again.sha and [s.name for s in lab_scripts.listing()] == ["a"]
    assert lab_scripts.read("a") == "x = 2\n"
    for i in range(19):
        lab_scripts.save(f"s{i}", b"x = 1\n")
    with pytest.raises(lab_scripts.ScriptError, match="At most 20"):
        lab_scripts.save("one-too-many", b"x = 1\n")
    lab_scripts.save("a", b"x = 3\n")  # an edit is not a new script
    lab_scripts.delete("a")
    assert len(lab_scripts.listing()) == 19
    with pytest.raises(lab_scripts.ScriptError):
        lab_scripts.read("a")


def test_the_switch_is_off_until_set_and_never_on_in_the_demo(home, monkeypatch):
    assert not lab_scripts.enabled()
    lab_scripts.set_enabled(True)
    assert lab_scripts.enabled()
    monkeypatch.setenv("SOBERBULL_DEMO", "1")
    assert not lab_scripts.enabled()
    monkeypatch.delenv("SOBERBULL_DEMO")
    lab_scripts.set_enabled(False)
    assert not lab_scripts.enabled()


# ── the process ──────────────────────────────────────────────────────────────────────────────


def test_a_script_gets_the_prices_and_its_positions_are_read():
    a = script_runner.run_once(SMA, frame())
    assert a.error == "" and a.positions is not None and len(a.positions) == 400
    assert set(np.unique(a.positions)) <= {0.0, 1.0} and a.note == "above the 50-day average"
    assert a.positions[:49].sum() == 0  # no average yet: out


def test_every_way_a_script_can_fail_comes_back_in_words_and_nothing_hangs():
    f = frame()
    run = script_runner.run_once
    assert "boom" in run("raise SystemExit('boom')", f).error
    assert "ZeroDivisionError" in run("1/0", f).error
    assert "could not be read" in run("print('no json here')", f).error
    assert (
        "one entry per day (400)"
        in run("import json;print(json.dumps({'positions':[1]}))", f).error
    )
    assert (
        "must be 1 or 0; day 1"
        in run("import json;print(json.dumps({'positions':[0.5]*400}))", f).error
    )
    assert "longer than 2 seconds" in run("import time; time.sleep(30)", f, timeout=2).error


def test_a_script_sees_no_key_and_no_setting_of_soberbull_and_a_home_of_its_own(monkeypatch):
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "secret-value")
    monkeypatch.setenv("SOBERBULL_STORE", "/somewhere/store.sqlite")
    code = (
        "import json, os\n"
        "seen = [k for k in os.environ if 'KEY' in k or 'SOBERBULL' in k or 'TOKEN' in k]\n"
        "print(json.dumps({'positions': [0]*400, 'note': repr((seen, os.getcwd() == "
        "os.environ['HOME'], 'secret-value' in str(os.environ)))}))\n"
    )
    a = script_runner.run_once(code, frame())
    assert a.note.startswith("([], True, False)"), a.note


def test_the_work_folder_is_gone_afterwards(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    script_runner.run_once(SMA, frame())
    assert list(tmp_path.glob("soberbull-script-*")) == []


@pytest.mark.skipif(os.name != "posix", reason="a size limit for what a script writes is POSIX")
def test_a_script_that_floods_its_output_is_stopped_by_the_limit():
    flood = "import sys\nwhile True:\n    sys.stdout.write('x' * 100000)\n"
    a = script_runner.run_once(flood, frame(), timeout=20)
    assert a.positions is None and a.error


def test_a_script_that_uses_tomorrow_is_caught_and_one_that_does_not_is_not():
    clean = script_runner.run_checked(SMA, frame())
    assert clean.moved == 0 and clean.cuts == (15, 30, 60, 120) and clean.second_error == ""
    peeking = script_runner.run_checked(PEEK, frame())
    assert peeking.moved >= 1


def test_a_random_script_without_a_seed_is_not_repeatable_and_says_so():
    code = (
        "import json, random\n"
        "n = sum(1 for _ in open('prices.csv')) - 1\n"
        "print(json.dumps({'positions': [random.randint(0, 1) for _ in range(n)]}))\n"
    )
    assert script_runner.run_checked(code, frame()).moved > 100


# ── the judging ──────────────────────────────────────────────────────────────────────────────


def test_a_clean_script_is_judged_like_a_rule_and_every_edit_counts_as_one_more_try(home):
    store, prof = stored(home, noise(3, 400))
    lab_scripts.save("sma", SMA.encode())
    rep = script_report.judge(store, prof, "ACME", "sma")
    assert rep is not None and rep.clean and rep.outcome is not None and rep.trials == 1
    assert rep.backtest is not None and rep.backtest.days == 400 - 127
    assert script_report.record_look(store, rep) == 1
    assert script_report.record_look(store, rep) == 0
    lab_scripts.save("sma", SMA.replace("50", "60").encode())  # an edit
    edited = script_report.judge(store, prof, "ACME", "sma")
    assert edited is not None and edited.trials == 2 and edited.key != rep.key
    assert edited.outcome is not None and edited.outcome.luck is not None
    assert edited.outcome.adjusted == min(1.0, edited.outcome.luck * 2)  # two tries counted


def test_a_script_that_peeks_never_holds_up_however_good_its_numbers_look(home):
    store, prof = stored(home, noise(3, 400))
    lab_scripts.save("peek", PEEK.encode())
    rep = script_report.judge(store, prof, "ACME", "peek")
    assert rep is not None and rep.outcome is not None and not rep.clean
    assert rep.outcome.total > rep.backtest.hold.total + 0.5  # the peek looks wonderful ...
    assert not rep.holds and not rep.outcome.holds  # ... and does not count


def test_a_history_that_is_too_short_does_not_run_the_script_and_no_prices_means_none(home):
    store, prof = stored(home, noise(3, 200))
    lab_scripts.save("sma", SMA.encode())
    rep = script_report.judge(store, prof, "ACME", "sma")
    assert rep is not None and rep.checked is None and "needs 277 stored days" in rep.gap
    empty = Store(home / "e.sqlite")
    assert script_report.judge(empty, profile.parse(""), "ACME", "sma") is None
    with pytest.raises(lab_scripts.ScriptError):
        script_report.judge(store, prof, "ACME", "nothing")


# ── the pages ────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def site(home, vault, monkeypatch):  # noqa: F811
    from starlette.testclient import TestClient

    from soberbull.dashboard import create_app

    from .test_dashboard import BASE, TOKEN, OfflineProviders

    monkeypatch.setenv("SOBERBULL_STORE", str(home / "s.sqlite"))
    monkeypatch.setenv("SOBERBULL_UI", str(home / "ui.json"))
    store, _ = stored(home, noise(3, 400))
    store.close()
    c = TestClient(create_app(TOKEN, 8765, OfflineProviders(home)), base_url=BASE)
    assert c.get(f"/?token={TOKEN}", follow_redirects=False).status_code == 303
    return c


def post(c, path, **data):
    data.setdefault("csrf", csrf_of(c))
    return c.post(path, data=data, headers=ORIGIN, follow_redirects=False)


def test_scripts_are_off_with_a_warning_until_you_say_you_understand(site):
    page = site.get("/lab/scripts").text
    assert "Read this first" in page and "runs as you" in page and "Add a script" not in page
    assert 'Scripts are <span class="chip ">off' in page
    assert post(site, "/lab/scripts/switch", on="1").status_code == 400  # box not ticked
    assert not lab_scripts.enabled()
    assert (
        post(site, "/lab/scripts/switch", csrf="wrong", on="1", understood="yes").status_code == 403
    )
    ok = post(site, "/lab/scripts/switch", on="1", understood="yes")
    assert ok.status_code == 200 and lab_scripts.enabled() and "Add a script" in ok.text
    assert not lab_scripts.enabled() or post(site, "/lab/scripts/switch", on="0").status_code == 200
    assert not lab_scripts.enabled()


def test_nothing_runs_or_is_saved_while_scripts_are_off_or_from_another_origin(site):
    assert post(site, "/lab/scripts/save", name="a", code="x = 1").status_code == 403
    assert post(site, "/lab/ACME/run", name="a").status_code == 403
    lab_scripts.set_enabled(True)
    lab_scripts.save("sma", SMA.encode())
    csrf = csrf_of(site)
    evil = site.post(
        "/lab/ACME/run",
        data={"csrf": csrf, "name": "sma"},
        headers={"Origin": "http://evil.example"},
        follow_redirects=False,
    )
    assert evil.status_code == 403
    assert (
        site.post("/lab/ACME/run", data={"name": "sma"}, headers=ORIGIN).status_code == 403
    )  # no token


def test_save_run_and_delete_through_the_pages_and_the_ledger_counts_the_try(site):
    lab_scripts.set_enabled(True)
    pasted = post(site, "/lab/scripts/save", name="Mine", code=SMA)
    assert pasted.status_code == 200 and "Saved mine" in pasted.text
    up = site.post(
        "/lab/scripts/save",
        data={"csrf": csrf_of(site), "name": ""},
        files={"file": ("From File.py", SMA.replace("50", "70").encode(), "text/x-python")},
        headers=ORIGIN,
        follow_redirects=False,
    )
    assert up.status_code == 200 and "Saved from-file" in up.text
    bad = post(site, "/lab/scripts/save", name="broken", code="def (:")
    assert bad.status_code == 400 and "not valid Python" in bad.text
    lab = site.get("/lab/ACME").text
    assert "Run on ACME" in lab and "Your own scripts" in lab and "mine" in lab
    ran = post(site, "/lab/ACME/run", name="mine")
    assert ran.status_code == 200 and "Your script 'mine' on ACME" in ran.text
    assert "random timing as good" in ran.text and "Checked:" in ran.text
    assert "1 thing(s) tried" in ran.text and "<script" not in ran.text
    again = post(site, "/lab/ACME/run", name="mine").text
    assert "0 new look(s)" in again and "1 thing(s) tried" in again
    assert "2 thing(s) tried" in post(site, "/lab/ACME/run", name="from-file").text
    assert post(site, "/lab/scripts/delete", name="mine").status_code == 200
    assert [s.name for s in lab_scripts.listing()] == ["from-file"]
    assert post(site, "/lab/ACME/run", name="mine").status_code == 400


def test_a_failing_script_shows_its_error_in_words_not_a_crash(site):
    lab_scripts.set_enabled(True)
    lab_scripts.save("oops", b"raise ValueError('my own mistake')\n")
    page = post(site, "/lab/ACME/run", name="oops")
    assert page.status_code == 200 and "No answer" in page.text and "my own mistake" in page.text


def test_the_demo_runs_and_saves_nothing_even_with_the_switch_file_present(site, monkeypatch):
    lab_scripts.set_enabled(True)
    lab_scripts.save("sma", SMA.encode())
    monkeypatch.setenv("SOBERBULL_DEMO", "1")
    assert "switched off in the demo" in site.get("/lab/scripts").text
    assert "switched off in the demo" in site.get("/lab/ACME").text
    assert post(site, "/lab/ACME/run", name="sma").status_code == 403
    assert post(site, "/lab/scripts/save", name="x", code="x = 1").status_code == 403
    assert post(site, "/lab/scripts/switch", on="1", understood="yes").status_code == 403


def test_setup_has_the_card_with_the_state_and_the_warning(site):
    page = site.get("/setup").text
    assert "Your own scripts (lab)" in page and "Nothing of yours runs" in page
    assert 'href="/lab/scripts"' in page
    lab_scripts.set_enabled(True)
    assert "can be run on a stock" in site.get("/setup").text


def test_the_python_that_runs_scripts_is_the_one_running_soberbull():
    assert script_runner.sys.executable == sys.executable
