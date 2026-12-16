"""Plain files the guard can read without the passphrase (paths and fingerprints only).

guard.json  {"folders": [...], "ignore": [...]}   written by the app
guard_state.json  baseline hashes the guard keeps between runs (no file contents)"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CONFIG = "guard.json"
STATE = "guard_state.json"


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    tmp.replace(path)


def _read(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def load_config(home: Path) -> dict[str, Any]:
    c = _read(home / CONFIG)
    return {"folders": list(c.get("folders") or []), "ignore": list(c.get("ignore") or [])}


def save_config(home: Path, folders: list[str] | None = None, ignore: list[str] | None = None) -> None:
    c = load_config(home)
    if folders is not None:
        c["folders"] = sorted(set(folders))
    if ignore is not None:
        c["ignore"] = sorted(set(ignore))[-5000:]
    _write(home / CONFIG, c)


def load_state(home: Path) -> dict[str, Any]:
    return _read(home / STATE)


def save_state(home: Path, state: dict) -> None:
    _write(home / STATE, state)
