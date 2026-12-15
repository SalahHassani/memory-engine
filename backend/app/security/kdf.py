"""Passphrase -> keys. Argon2id derives a master key; HKDF splits it into
independent sub-keys (database, media vault, backups)."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_LEN = 32


@dataclass
class KdfParams:
    salt_hex: str
    time_cost: int = 3
    memory_cost_kib: int = 64 * 1024  # 64 MiB
    parallelism: int = 2
    version: int = 1

    @classmethod
    def new(cls, **overrides) -> KdfParams:
        return cls(salt_hex=secrets.token_hex(16), **overrides)


def derive_master_key(passphrase: str, params: KdfParams) -> bytearray:
    if not passphrase:
        raise ValueError("Passphrase must not be empty")
    raw = hash_secret_raw(
        secret=passphrase.encode("utf-8"),
        salt=bytes.fromhex(params.salt_hex),
        time_cost=params.time_cost,
        memory_cost=params.memory_cost_kib,
        parallelism=params.parallelism,
        hash_len=KEY_LEN,
        type=Type.ID,
    )
    return bytearray(raw)


def subkey(master: bytes | bytearray, purpose: str) -> bytearray:
    return bytearray(
        HKDF(algorithm=hashes.SHA256(), length=KEY_LEN, salt=None, info=f"memory-engine/{purpose}".encode()).derive(
            bytes(master)
        )
    )


def wipe(buf: bytearray | None) -> None:
    """Best-effort: overwrite key material in place. Python may still hold
    copies elsewhere in memory; this narrows the window, it is not a guarantee."""
    if buf is None:
        return
    for i in range(len(buf)):
        buf[i] = 0


def save_params(path: Path, params: KdfParams) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(params)))
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def load_params(path: Path) -> KdfParams | None:
    if not path.exists():
        return None
    return KdfParams(**json.loads(path.read_text()))
