"""Anthropic API key in the OS keyring (never in plain files)."""
from __future__ import annotations

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

USERNAME = "anthropic_api_key"


class KeyringUnavailable(RuntimeError):
    pass


def set_api_key(service: str, key: str) -> None:
    try:
        keyring.set_password(service, USERNAME, key.strip())
    except KeyringError as exc:
        raise KeyringUnavailable(
            "No OS keyring available. On Linux install gnome-keyring or KWallet "
            "(or `secret-tool`), then try again."
        ) from exc


def get_api_key(service: str) -> str | None:
    try:
        return keyring.get_password(service, USERNAME)
    except KeyringError:
        return None


def delete_api_key(service: str) -> None:
    try:
        keyring.delete_password(service, USERNAME)
    except (PasswordDeleteError, KeyringError):
        pass
