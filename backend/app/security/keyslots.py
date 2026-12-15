"""Key slots: the database and vault keys are wrapped by your passphrase, and optionally
by a recovery code (Phase 2 spec section 8, items 1 and 2).

keyfile.json (version 2):
    {"version": 2, "slots": {"passphrase": {"kdf": {...}, "wrapped": "<hex>"},
                             "recovery":   {"kdf": {...}, "wrapped": "<hex>"}}}

Each slot holds the same 64 bytes (database key + vault key), encrypted with AES-256-GCM
under a key that Argon2id derives from that slot's secret. Changing the passphrase only
re-wraps those 64 bytes, so no data is re-encrypted and nothing can be lost on the way.

Version 1 key files (Phase 1) held only the Argon2 params; the keys were derived from the
passphrase directly. They are upgraded to version 2 on the next unlock, keeping the same keys.
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict
from pathlib import Path

from app.security.kdf import KEY_LEN, KdfParams, derive_master_key, subkey, wipe
from app.security.media_crypto import decrypt_bytes, encrypt_bytes

VERSION = 2
# Crockford base32 without I, L, O, U: easy to read aloud and to type back.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_GROUPS, GROUP_LEN = 6, 5  # 30 symbols x 5 bits = 150 bits


def generate_recovery_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(CODE_GROUPS * GROUP_LEN))
    return "-".join(raw[i : i + GROUP_LEN] for i in range(0, len(raw), GROUP_LEN))


def normalize_code(code: str) -> str:
    s = code.upper().translate(str.maketrans("OIL", "011"))
    return "".join(ch for ch in s if ch in ALPHABET)


def legacy_keys(passphrase: str, params: KdfParams) -> tuple[bytearray, bytearray]:
    """Phase 1 key derivation (version 1 key files)."""
    master = derive_master_key(passphrase, params)
    try:
        return subkey(master, "db"), subkey(master, "media")
    finally:
        wipe(master)


def _kek(secret: str, params: KdfParams, slot: str) -> bytearray:
    master = derive_master_key(secret, params)
    try:
        return subkey(master, f"keyslot/{slot}")
    finally:
        wipe(master)


def wrap(
    db_key: bytes | bytearray, media_key: bytes | bytearray, secret: str, slot: str, kdf_overrides: dict | None = None
) -> dict:
    params = KdfParams.new(**(kdf_overrides or {}))
    kek = _kek(secret, params, slot)
    try:
        blob = encrypt_bytes(kek, bytes(db_key) + bytes(media_key), aad=f"memory-engine/{slot}".encode())
    finally:
        wipe(kek)
    return {"kdf": asdict(params), "wrapped": blob.hex()}


def unwrap(entry: dict, secret: str, slot: str) -> tuple[bytearray, bytearray] | None:
    """The two keys, or None when the secret is wrong."""
    kek = _kek(secret, KdfParams(**entry["kdf"]), slot)
    try:
        raw = bytearray(decrypt_bytes(kek, bytes.fromhex(entry["wrapped"]), aad=f"memory-engine/{slot}".encode()))
    except Exception:
        return None
    finally:
        wipe(kek)
    keys = bytearray(raw[:KEY_LEN]), bytearray(raw[KEY_LEN:])
    wipe(raw)
    return keys


def new_keys() -> tuple[bytearray, bytearray]:
    return bytearray(os.urandom(KEY_LEN)), bytearray(os.urandom(KEY_LEN))


def load(path: Path) -> dict | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    if "salt_hex" in data:  # version 1: bare Argon2 params
        return {"version": 1, "params": KdfParams(**data)}
    return data


def save(path: Path, slots: dict) -> None:
    """Atomic write, owner-only."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(json.dumps({"version": VERSION, "slots": slots}))
        fh.flush()
        os.fsync(fh.fileno())
    tmp.replace(path)
