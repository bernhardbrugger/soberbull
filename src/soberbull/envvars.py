from __future__ import annotations

import os
import sys


def _registry_value(name: str) -> str | None:
    """Read a variable from the Windows user environment (where `setx` writes to)."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
            return str(value) or None
    except (ImportError, OSError):
        return None


def plaintext_value(name: str) -> tuple[str | None, str | None]:
    """The value from the process environment or the Windows user environment, with its source.
    Both are stored as plain text; the vault is not consulted."""
    value = os.environ.get(name)
    if value:
        return value, "environment"
    if sys.platform == "win32" and not os.environ.get("SOBERBULL_NO_REGISTRY"):
        value = _registry_value(name)
        if value:
            return value, "user environment"
    return None, None


def lookup(name: str) -> tuple[str | None, str | None]:
    """A setting and where it came from. Order: the process environment (an explicit override),
    then the operating system's credential store, then (Windows) the user environment, because
    some clients start servers with a reduced environment. Nothing is copied or stored here."""
    value = os.environ.get(name)
    if value:
        return value, "environment"
    from . import keystore

    value = keystore.get(name)
    if value:
        return value, "vault"
    return plaintext_value(name)


def in_vault(name: str) -> bool:
    """Is there a copy in the operating system's vault, whatever else is set?"""
    from . import keystore

    return bool(keystore.get(name))


def shadowed(name: str) -> bool:
    """A copy in the vault that is never used, because a variable of the same name in the
    environment comes first (this happens after `setx` or a shell profile line)."""
    return bool(os.environ.get(name)) and in_vault(name)


def env_value(name: str) -> str | None:
    return lookup(name)[0]


def source_of(name: str) -> str | None:
    """Where a setting is found ("environment", "vault", "user environment") or None. Never
    returns the value."""
    return lookup(name)[1]
