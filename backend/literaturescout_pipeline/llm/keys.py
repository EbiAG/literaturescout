"""
Where an API key may come from, and nowhere else.

Order: the environment variable named in the config, then the operating
system's credential store through the `keyring` package (Windows Credential
Manager, macOS Keychain, Linux Secret Service), entry
`LiteratureScout / <provider>`. Keys are never read from or written to a
file, never logged, and no function here returns one except `resolve_key`,
whose only callers are the adapters.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

SERVICE = "LiteratureScout"  # what Windows Credential Manager / Keychain show next to the saved keys


class KeyStoreUnavailable(Exception):
    """The `keyring` package or an OS credential store is missing."""


@dataclass(frozen=True)
class KeySource:
    found: bool
    source: str  # "env" | "store" | ""
    env_name: str
    provider: str

    def describe(self) -> str:
        if self.source == "env":
            return f"from the environment variable {self.env_name}"
        if self.source == "store":
            return f"stored in the system credential store ({SERVICE} / {self.provider})"
        return f"no key: set {self.env_name} or store one for {self.provider}"


def _keyring():
    try:
        import keyring
        from keyring.errors import KeyringError  # noqa: F401
    except ImportError as e:
        raise KeyStoreUnavailable("the `keyring` package is not installed (pip install keyring)") from e
    return keyring


def _from_store(provider: str) -> str | None:
    try:
        kr = _keyring()
        return kr.get_password(SERVICE, provider) or None
    except KeyStoreUnavailable:
        return None
    except Exception:  # noqa: BLE001 - a broken backend counts as "no stored key"
        return None


def resolve_key(env_name: str, provider: str) -> str | None:
    """The key, or None. Only adapters call this."""
    if env_name:
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return _from_store(provider) if provider else None


def key_source(env_name: str, provider: str) -> KeySource:
    """Where a key would come from, without returning it (safe for the API)."""
    if env_name and os.environ.get(env_name, "").strip():
        return KeySource(True, "env", env_name, provider)
    if provider and _from_store(provider):
        return KeySource(True, "store", env_name, provider)
    return KeySource(False, "", env_name, provider)


def store_key(provider: str, key: str) -> None:
    """Write the key to the credential store (raises KeyStoreUnavailable)."""
    key = (key or "").strip()
    if not key:
        raise ValueError("empty key")
    _keyring().set_password(SERVICE, provider, key)


def remove_key(provider: str) -> bool:
    """Delete the stored key; False when there was none."""
    kr = _keyring()
    try:
        from keyring.errors import PasswordDeleteError
    except ImportError:  # pragma: no cover
        PasswordDeleteError = Exception
    try:
        kr.delete_password(SERVICE, provider)
        return True
    except PasswordDeleteError:
        return False


def redact(text: str, key: str | None) -> str:
    """Blank a key out of a message before it is logged or shown."""
    if key and key in text:
        return text.replace(key, "***")
    return text
