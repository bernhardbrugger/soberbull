from __future__ import annotations

import os
import re
import sys

SERVICE = "soberbull"
NAME_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{2,60}$")


class KeystoreError(RuntimeError):
    """The vault is unavailable or refused. Messages never contain a secret value."""


def _backend():
    """The operating system's own credential store, or None when there is no secure one.

    Only the native stores are used (Windows Credential Manager, macOS Keychain, Secret
    Service on Linux). Plain-text or null fallbacks of the keyring library are never used."""
    if os.environ.get("SOBERBULL_NO_KEYRING"):
        return None
    try:
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as Native
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring as Native
        else:
            from keyring.backends.SecretService import Keyring as Native
        backend = Native()
        return backend if backend.viable else None
    except Exception:  # missing extra, missing library, no desktop session
        return None


def available() -> bool:
    return _backend() is not None


def backend_label() -> str:
    b = _backend()
    if b is None:
        return 'none (install the extra: pip install "soberbull[keys]")'
    return {"win32": "Windows Credential Manager", "darwin": "macOS Keychain"}.get(
        sys.platform, "Secret Service"
    )


def check_name(name: str) -> str:
    if not NAME_PATTERN.match(name or ""):
        raise KeystoreError(f"not a setting name: {name!r} (capital letters, digits and _)")
    return name


def get(name: str) -> str | None:
    """A value from the vault, or None. Any vault problem counts as not found."""
    backend = _backend()
    if backend is None:
        return None
    try:
        return backend.get_password(SERVICE, name) or None
    except Exception:
        return None


def put(name: str, value: str) -> None:
    check_name(name)
    if not value or not value.strip():
        raise KeystoreError("empty value; nothing stored")
    backend = _backend()
    if backend is None:
        raise KeystoreError(f"no secure store available ({backend_label()})")
    try:
        backend.set_password(SERVICE, name, value.strip())
    except Exception as exc:
        raise KeystoreError(
            f"the {backend_label()} refused to store {name}: {type(exc).__name__}"
        ) from exc


def remove(name: str) -> bool:
    check_name(name)
    backend = _backend()
    if backend is None:
        raise KeystoreError(f"no secure store available ({backend_label()})")
    if backend.get_password(SERVICE, name) is None:
        return False
    try:
        backend.delete_password(SERVICE, name)
    except Exception as exc:
        raise KeystoreError(
            f"the {backend_label()} refused to remove {name}: {type(exc).__name__}"
        ) from exc
    return True
