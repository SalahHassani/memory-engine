"""Dataset snapshots and export (Phase 2 spec section 7).

"Freeze dataset" copies every approved example into a frozen version (ds-YYYY-MM-DD-vN)
with a manifest, so later training is reproducible even if examples change afterwards.
Export writes train.jsonl + eval.jsonl (OpenAI / Hugging Face chat format) + manifest.json
to ~/.memory-engine/exports/, as an encrypted archive by default. A plain export needs an
explicit confirmation. Eval examples are never in train.jsonl.

Encrypted export format (.meexport): b"MEEX1" | 4-byte header length | JSON header (kdf
params) | AES-256-GCM(zip). The key is derived from your passphrase with Argon2id. Open it
with `make open-export FILE=...`.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import time
import zipfile
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from app.dataset import pii
from app.security.kdf import KdfParams, derive_master_key, subkey, wipe
from app.security.media_crypto import decrypt_bytes, encrypt_bytes

MAGIC = b"MEEX1"
EDITED_WEIGHT = 2  # edited and gold (practice) examples appear twice in train.jsonl
FORMAT = "openai-chat-jsonl"
PLAIN_WARNING = "This file contains your personal data. Keep it safe."


class ExportError(Exception):
    pass


def _blocked(messages: list[dict]) -> list[str]:
    return sorted({f["kind"] for f in pii.scan_messages(messages) if f["kind"] in pii.BLOCKING})


def pii_check(rows) -> None:
    """The PII scanner runs before freeze and export; any unredacted secret blocks it."""
    bad = [(r["id"], _blocked(json.loads(r["messages_json"]))) for r in rows]
    bad = [(i, kinds) for i, kinds in bad if kinds]
    if bad:
        ids = ", ".join(f"#{i}" for i, _ in bad[:10])
        kinds = ", ".join(sorted({k for _, ks in bad for k in ks}))
        raise ExportError(f"Blocked: example(s) {ids} contain something secret ({kinds}). Edit it out first.")


def _pii_check_jsonl(*texts: str) -> None:
    for text in texts:
        for line in text.splitlines():
            if line.strip() and _blocked(json.loads(line)["messages"]):
                raise ExportError("Blocked: this version contains something secret. Freeze a clean version.")


def _line(messages: list[dict]) -> str:
    return json.dumps(
        {"messages": [{"role": m["role"], "content": m["content"]} for m in messages]}, ensure_ascii=False
    )


def _version(store, day: str) -> str:
    n = (store.one("SELECT COUNT(*) c FROM dataset_snapshots") or {"c": 0})["c"] + 1
    return f"ds-{day}-v{n}"


def freeze(store, note: str | None = None) -> dict:
    from app.db.store import now_iso, today_local
    from app.eval.split import ensure_share

    ensure_share(store)
    rows = store.q("SELECT * FROM training_examples WHERE status='approved' ORDER BY id")
    if not rows:
        raise ExportError("There are no approved examples to freeze yet.")
    pii_check(rows)
    train, evals = [], []
    for r in rows:
        line = _line(json.loads(r["messages_json"]))
        if r["split"] == "eval":
            evals.append(line)
        else:
            train.extend([line] * (EDITED_WEIGHT if r["edited"] or r["gold"] else 1))
    train_text = "\n".join(train) + "\n" if train else ""
    eval_text = "\n".join(evals) + "\n" if evals else ""
    digest = hashlib.sha256(train_text.encode() + b"\x00" + eval_text.encode()).hexdigest()
    last = store.one("SELECT version, sha256 FROM dataset_snapshots ORDER BY id DESC LIMIT 1")
    if last and last["sha256"] == digest:
        raise ExportError(f"Nothing changed since {last['version']}.")

    def count(key: str, subset=rows) -> dict:
        return dict(sorted(Counter(r[key] for r in subset).items()))

    dates = sorted(r["created_at"][:10] for r in rows)
    version = _version(store, today_local())
    manifest = {
        "version": version,
        "created_at": now_iso(),
        "format": FORMAT,
        "files": {"train.jsonl": len(train), "eval.jsonl": len(evals)},
        "counts": {
            "approved_examples": len(rows),
            "train_examples": sum(1 for r in rows if r["split"] != "eval"),
            "eval_examples": len(evals),
            "edited": sum(1 for r in rows if r["edited"]),
            "by_type": count("type"),
            "by_topic": count("topic"),
            "by_language": count("language"),
            "by_source": count("source_kind"),
            "by_origin": count("origin_quality"),
            "gold": sum(1 for r in rows if r["gold"]),
        },
        "own_words_ratio": round(sum(1 for r in rows if r["origin_quality"] == "own_words") / len(rows), 3),
        "generator_mix": count("generator"),
        "date_range": {"from": dates[0], "to": dates[-1]},
        "edited_weight": EDITED_WEIGHT,
        "eval_never_in_train": True,
        "sha256": digest,
        "note": (note or "").strip()[:200] or None,
    }
    sid = store.x(
        "INSERT INTO dataset_snapshots (version, created_at, manifest_json, train_jsonl, eval_jsonl, sha256) "
        "VALUES (?,?,?,?,?,?)",
        (version, manifest["created_at"], json.dumps(manifest), train_text, eval_text, digest),
    )
    store.audit("dataset.freeze", f"snapshot:{sid}", {"version": version, "examples": len(rows)})
    return get(store, sid) or {}


def get(store, sid: int) -> dict | None:
    r = store.one("SELECT id, version, created_at, manifest_json, sha256 FROM dataset_snapshots WHERE id=?", (sid,))
    if not r:
        return None
    return {
        "id": r["id"],
        "version": r["version"],
        "created_at": r["created_at"],
        "manifest": json.loads(r["manifest_json"]),
    }


def list_snapshots(store) -> list[dict]:
    return [g for g in (get(store, r["id"]) for r in store.q("SELECT id FROM dataset_snapshots ORDER BY id DESC")) if g]


def archive_bytes(store, sid: int) -> tuple[str, bytes]:
    r = store.one("SELECT * FROM dataset_snapshots WHERE id=?", (sid,))
    if not r:
        raise LookupError(sid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        _pii_check_jsonl(r["train_jsonl"], r["eval_jsonl"])
        zf.writestr("train.jsonl", r["train_jsonl"])
        zf.writestr("eval.jsonl", r["eval_jsonl"])
        zf.writestr("manifest.json", json.dumps(json.loads(r["manifest_json"]), indent=2, ensure_ascii=False))
    return r["version"], buf.getvalue()


def encrypt_archive(data: bytes, passphrase: str, kdf_overrides: dict | None = None) -> bytes:
    params = KdfParams.new(**(kdf_overrides or {}))
    master = derive_master_key(passphrase, params)
    key = subkey(master, "export")
    wipe(master)
    try:
        header = json.dumps({"kdf": asdict(params), "created": int(time.time()), "format": 1}).encode()
        return MAGIC + struct.pack(">I", len(header)) + header + encrypt_bytes(key, data, aad=header)
    finally:
        wipe(key)


def decrypt_archive(blob: bytes, passphrase: str) -> bytes:
    if blob[:5] != MAGIC:
        raise ExportError("Not a Memory Engine export file")
    (hlen,) = struct.unpack(">I", blob[5:9])
    header = blob[9 : 9 + hlen]
    master = derive_master_key(passphrase, KdfParams(**json.loads(header)["kdf"]))
    key = subkey(master, "export")
    wipe(master)
    try:
        return decrypt_bytes(key, blob[9 + hlen :], aad=header)
    except Exception as exc:
        raise ExportError("Wrong passphrase or damaged file") from exc
    finally:
        wipe(key)


def _private_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def export(store, config, sid: int, *, passphrase: str | None, plain_confirmed: bool = False,
           kdf_overrides: dict | None = None) -> dict:  # fmt: skip
    """Encrypted (.meexport) unless a plain export is explicitly confirmed (folder with the 3 files)."""
    version, data = archive_bytes(store, sid)
    out_dir = Path(config.export_dir)
    if passphrase:
        path = out_dir / f"{version}.meexport"
        _private_write(path, encrypt_archive(data, passphrase, kdf_overrides))
        encrypted = True
    elif plain_confirmed:
        folder = out_dir / version
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for name in ("train.jsonl", "eval.jsonl", "manifest.json"):
                _private_write(folder / name, zf.read(name))
        path, encrypted = folder, False
    else:
        raise ExportError("Plain export needs your confirmation: " + PLAIN_WARNING)
    store.audit("dataset.export", f"snapshot:{sid}", {"version": version, "encrypted": encrypted})
    return {"version": version, "path": str(path), "encrypted": encrypted}
