from __future__ import annotations

import pytest

from soberbull import envvars, keystore, registry
from soberbull.cli import main
from soberbull.keystore import KeystoreError


class MemoryVault:
    """Stands in for the operating system's credential store."""

    def __init__(self):
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service, name):
        return self.data.get((service, name))

    def set_password(self, service, name, value):
        self.data[(service, name)] = value

    def delete_password(self, service, name):
        del self.data[(service, name)]


@pytest.fixture
def vault(monkeypatch):
    v = MemoryVault()
    monkeypatch.setattr(keystore, "_backend", lambda: v)
    return v


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("ALPHAVANTAGE_API_KEY", "SOBERBULL_CONTACT"):
        monkeypatch.delenv(name, raising=False)


def test_values_roundtrip_and_are_trimmed(vault):
    keystore.put("ALPHAVANTAGE_API_KEY", "  abc123  ")
    assert keystore.get("ALPHAVANTAGE_API_KEY") == "abc123"
    assert vault.data == {("soberbull", "ALPHAVANTAGE_API_KEY"): "abc123"}
    assert keystore.remove("ALPHAVANTAGE_API_KEY") is True
    assert keystore.remove("ALPHAVANTAGE_API_KEY") is False
    assert keystore.get("ALPHAVANTAGE_API_KEY") is None


@pytest.mark.parametrize("bad", ["", "lower", "A B", "X", "A" * 70])
def test_setting_names_are_checked(vault, bad):
    with pytest.raises(KeystoreError, match="not a setting name"):
        keystore.put(bad, "v")


def test_empty_values_are_refused_and_never_echoed(vault):
    with pytest.raises(KeystoreError, match="empty value"):
        keystore.put("ALPHAVANTAGE_API_KEY", "   ")


def test_without_a_secure_store_nothing_is_written_and_reads_fall_back(monkeypatch):
    monkeypatch.setattr(keystore, "_backend", lambda: None)
    assert keystore.get("ALPHAVANTAGE_API_KEY") is None and not keystore.available()
    with pytest.raises(KeystoreError, match="no secure store"):
        keystore.put("ALPHAVANTAGE_API_KEY", "v")
    with pytest.raises(KeystoreError, match="no secure store"):
        keystore.remove("ALPHAVANTAGE_API_KEY")


def test_the_switch_turns_the_vault_off(monkeypatch):
    monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")
    assert keystore._backend() is None


def test_a_vault_that_raises_counts_as_not_found_and_errors_do_not_leak_values(monkeypatch):
    class Broken(MemoryVault):
        def get_password(self, *a):
            raise RuntimeError("locked")

        def set_password(self, *a):
            raise RuntimeError("secret-value-leak")

    monkeypatch.setattr(keystore, "_backend", lambda: Broken())
    assert keystore.get("ALPHAVANTAGE_API_KEY") is None
    with pytest.raises(KeystoreError) as exc:
        keystore.put("ALPHAVANTAGE_API_KEY", "secret-value-leak")
    assert "secret-value-leak" not in str(exc.value) and "RuntimeError" in str(exc.value)


def test_lookup_order_is_environment_then_vault_then_user_environment(
    vault, clean_env, monkeypatch
):
    monkeypatch.setattr(envvars.sys, "platform", "win32")
    monkeypatch.setattr(
        envvars,
        "_registry_value",
        lambda name: "from-registry" if name == "ALPHAVANTAGE_API_KEY" else None,
    )
    monkeypatch.delenv("SOBERBULL_NO_REGISTRY")
    assert envvars.lookup("ALPHAVANTAGE_API_KEY") == ("from-registry", "user environment")
    vault.set_password("soberbull", "ALPHAVANTAGE_API_KEY", "from-vault")
    assert envvars.lookup("ALPHAVANTAGE_API_KEY") == ("from-vault", "vault")
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "from-env")
    assert envvars.lookup("ALPHAVANTAGE_API_KEY") == ("from-env", "environment")
    assert envvars.source_of("NOT_SET_ANYWHERE") is None


def test_connectors_become_ready_through_the_vault_and_say_so(vault, clean_env):
    assert registry.missing_settings(registry.get("prices", "alphavantage")) == [
        "ALPHAVANTAGE_API_KEY"
    ]
    keystore.put("ALPHAVANTAGE_API_KEY", "k")
    keystore.put("SOBERBULL_CONTACT", "Test Person test@example.com")
    assert registry.missing_settings(registry.get("prices", "alphavantage")) == []
    text = registry.format_connectors(registry.specs("news"))
    assert "ready (vault)" in text
    assert "k" != text and "test@example.com" not in text


def test_keys_status_never_prints_values(vault, clean_env, capsys, monkeypatch):
    monkeypatch.setenv("SOBERBULL_CONTACT", "Test Person test@example.com")
    keystore.put("ALPHAVANTAGE_API_KEY", "SECRET-KEY-VALUE")
    assert main(["keys", "status"]) == 0
    out = capsys.readouterr().out
    assert "ALPHAVANTAGE_API_KEY" in out and "in the vault" in out
    assert "SOBERBULL_CONTACT" in out and "plain text" in out and "import-env" in out
    assert "SECRET-KEY-VALUE" not in out and "test@example.com" not in out


def test_keys_set_reads_from_stdin_when_asked_and_refuses_unknown_names(
    vault, clean_env, monkeypatch, capsys
):
    class FakeStdin:
        def readline(self):
            return "typed-secret\n"

        def isatty(self):
            return False

    monkeypatch.setattr("sys.stdin", FakeStdin())
    assert main(["keys", "set", "ALPHAVANTAGE_API_KEY", "--stdin"]) == 0
    assert vault.data[("soberbull", "ALPHAVANTAGE_API_KEY")] == "typed-secret"
    assert "typed-secret" not in capsys.readouterr().out
    assert main(["keys", "set", "SOME_OTHER_NAME", "--stdin"]) == 2
    assert "unknown setting" in capsys.readouterr().err
    assert main(["keys", "set", "ALPHAVANTAGE_API_KEY"]) == 2
    assert "not a terminal" in capsys.readouterr().err


def test_keys_import_env_moves_plain_text_values_without_showing_them(
    vault, clean_env, monkeypatch, capsys
):
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "ENV-SECRET")
    assert main(["keys", "import-env"]) == 0
    out = capsys.readouterr().out
    assert "ALPHAVANTAGE_API_KEY: imported from the environment" in out
    assert "SOBERBULL_CONTACT: nothing to import" in out and "ENV-SECRET" not in out
    assert vault.data[("soberbull", "ALPHAVANTAGE_API_KEY")] == "ENV-SECRET"
    main(["keys", "import-env"])
    assert "already in the vault" in capsys.readouterr().out
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "OTHER")
    main(["keys", "import-env"])
    assert "different value" in capsys.readouterr().out
    assert vault.data[("soberbull", "ALPHAVANTAGE_API_KEY")] == "ENV-SECRET"
    main(["keys", "import-env", "alphavantage_api_key", "--force"])
    assert vault.data[("soberbull", "ALPHAVANTAGE_API_KEY")] == "OTHER"


def test_keys_remove(vault, clean_env, capsys):
    keystore.put("SOBERBULL_CONTACT", "x y@z.de")
    assert main(["keys", "remove", "SOBERBULL_CONTACT"]) == 0
    assert "Removed" in capsys.readouterr().out
    assert main(["keys", "remove", "SOBERBULL_CONTACT"]) == 0
    assert "was not in the vault" in capsys.readouterr().out
