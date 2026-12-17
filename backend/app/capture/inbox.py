"""Encrypted inbox (Phase 4 spec 2.4): quick captures can be WRITTEN without the passphrase,
but only the unlocked app can READ them.

Each capture is a sealed box for the inbox public key: a fresh X25519 key pair per item,
ECDH with the inbox public key, HKDF-SHA256, ChaCha20-Poly1305. Whoever writes keeps
nothing that can open it again. The inbox key pair is derived from the media key (which
lives only in the key slots), so it needs no extra slot, survives passphrase changes and
recovery, and the private key exists only in memory while the app is unlocked. The public
key is a plain file (`inbox.pub`) next to the key file; unlock rewrites it if it is missing
or wrong.

Sealed items wait as files in `inbox/sealed/` (written atomically: `.part` then rename).
After unlock, `drain()` moves them into the encrypted database (`inbox` table), deletes the
files and turns each item into an entry (text now, voice through the normal transcription
job, photos through photo journaling).
"""

from __future__ import annotations

import base64
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger(__name__)

MAGIC = b"MEI1"
AAD = b"memory-engine inbox v1"
KINDS = ("note", "voice", "photo")
SOURCES = ("hotkey", "cli", "phone", "app")
MAX_TEXT = 20_000  # characters
MAX_FILE = 50 * 1024 * 1024  # bytes (voice up to ~30 min, photos)
MAX_QUEUE_FILES = 500  # an inbox nobody empties must not fill the disk
MAX_QUEUE_BYTES = 2 * 1024**3
PUB_FILE = "inbox.pub"


class InboxError(Exception):
    """A capture that can't be accepted (too big, wrong kind, inbox full, not set up)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ---- keys ----------------------------------------------------------------------------
def derive_private_key(media_key: bytes | bytearray) -> X25519PrivateKey:
    seed = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"memory-engine inbox x25519 v1").derive(
        bytes(media_key)
    )
    return X25519PrivateKey.from_private_bytes(seed)


def _raw_pub(pub: X25519PublicKey) -> bytes:
    return pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def pub_path(home: Path) -> Path:
    return home / PUB_FILE


def write_public_key(home: Path, media_key: bytes | bytearray) -> None:
    """Called on setup and unlock: make sure inbox.pub matches the real key."""
    raw = base64.b64encode(_raw_pub(derive_private_key(media_key).public_key())).decode() + "\n"
    p = pub_path(home)
    try:
        if p.read_text(encoding="utf-8") == raw:
            return
    except OSError:
        pass
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(raw)
    os.replace(tmp, p)


def load_public_key(home: Path) -> X25519PublicKey:
    try:
        raw = base64.b64decode(pub_path(home).read_text(encoding="utf-8").strip(), validate=True)
        return X25519PublicKey.from_public_bytes(raw)
    except (OSError, ValueError) as exc:
        raise InboxError("The inbox isn't set up yet. Open the app and unlock it once.", 409) from exc


# ---- sealed box ----------------------------------------------------------------------
def _key(shared: bytes, eph: bytes, recipient: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=eph + recipient, info=AAD).derive(shared)


def seal(recipient: X25519PublicKey, plaintext: bytes) -> bytes:
    eph = X25519PrivateKey.generate()
    eph_raw = _raw_pub(eph.public_key())
    key = _key(eph.exchange(recipient), eph_raw, _raw_pub(recipient))
    nonce = os.urandom(12)
    return MAGIC + eph_raw + nonce + ChaCha20Poly1305(key).encrypt(nonce, plaintext, AAD)


def unseal(private: X25519PrivateKey, blob: bytes) -> bytes:
    if blob[:4] != MAGIC or len(blob) < 4 + 32 + 12 + 16:
        raise ValueError("not a sealed inbox item")
    eph_raw, nonce, ct = blob[4:36], blob[36:48], blob[48:]
    key = _key(private.exchange(X25519PublicKey.from_public_bytes(eph_raw)), eph_raw, _raw_pub(private.public_key()))
    return ChaCha20Poly1305(key).decrypt(nonce, ct, AAD)


def pack(header: dict, body: bytes = b"") -> bytes:
    h = json.dumps(header, ensure_ascii=False).encode()
    return len(h).to_bytes(4, "big") + h + body


def unpack(data: bytes) -> tuple[dict, bytes]:
    n = int.from_bytes(data[:4], "big")
    return json.loads(data[4 : 4 + n]), data[4 + n :]


# ---- writing (no passphrase needed) --------------------------------------------------
def queue_dir(home: Path) -> Path:
    return home / "inbox" / "sealed"


@dataclass
class Capture:
    kind: str
    source: str
    text: str = ""
    data: bytes = b""
    mime: str | None = None


def validate(c: Capture) -> None:
    if c.kind not in KINDS:
        raise InboxError(f"Unknown capture kind {c.kind!r}")
    if c.source not in SOURCES:
        raise InboxError(f"Unknown capture source {c.source!r}")
    if len(c.text) > MAX_TEXT:
        raise InboxError(f"Text too long (max {MAX_TEXT:,} characters)", 413)
    if len(c.data) > MAX_FILE:
        raise InboxError(f"File too large (max {MAX_FILE // 1024 // 1024} MB)", 413)
    if c.kind == "note" and not c.text.strip():
        raise InboxError("Empty note")
    if c.kind in ("voice", "photo") and not c.data:
        raise InboxError(f"Empty {c.kind}")


def write(home: Path, c: Capture) -> str:
    """Seal one capture into the inbox folder. Returns its id. Never reads anything back."""
    validate(c)
    pub = load_public_key(home)
    d = queue_dir(home)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = [p for p in d.iterdir() if p.suffix == ".sealed"]
    if len(files) >= MAX_QUEUE_FILES or sum(p.stat().st_size for p in files) + len(c.data) > MAX_QUEUE_BYTES:
        raise InboxError("The inbox is full. Unlock the app so it can process what's waiting.", 507)
    received = datetime.now(UTC).isoformat(timespec="seconds")
    item_id = f"{int(time.time() * 1000):013d}-{secrets.token_hex(6)}"
    header = {"v": 1, "id": item_id, "kind": c.kind, "source": c.source, "text": c.text, "mime": c.mime}
    header["received_at"] = received
    blob = seal(pub, pack(header, c.data))
    tmp = d / f"{item_id}.part"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, d / f"{item_id}.sealed")
    return item_id


GUARD_ITEMS = 100


def write_guard_alert(home: Path, alert: dict) -> str:
    """Seal one guard alert (Phase 5). Same write-only path as captures; small by design."""
    alert = {**alert, "items": list(alert.get("items") or [])[:GUARD_ITEMS]}
    body = json.dumps(alert, ensure_ascii=False)
    if len(body) > 64000:  # never cut JSON in half: drop the item list instead
        body = json.dumps({**alert, "items": []}, ensure_ascii=False)[:64000]
    pub = load_public_key(home)
    d = queue_dir(home)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if len([p for p in d.iterdir() if p.suffix == ".sealed"]) >= MAX_QUEUE_FILES:
        raise InboxError("The inbox is full.", 507)
    item_id = f"{int(time.time() * 1000):013d}-{secrets.token_hex(6)}"
    header = {"v": 1, "id": item_id, "kind": "guard_alert", "source": "guard", "text": body, "mime": None,
              "received_at": datetime.now(UTC).isoformat(timespec="seconds")}  # fmt: skip
    tmp = d / f"{item_id}.part"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(seal(pub, pack(header)))
    os.replace(tmp, d / f"{item_id}.sealed")
    return item_id


def _store_guard_alert(s, header: dict) -> None:
    a = json.loads(header["text"])
    if a.get("severity") not in ("info", "warning", "high"):
        raise ValueError("bad guard alert")
    s.store.x(
        "INSERT OR IGNORE INTO guard_events (alert_id, detected_at, severity, check_name, title, detail, path, "
        "fingerprint, items) VALUES (?,?,?,?,?,?,?,?,?)",
        (header["id"], header["received_at"], a["severity"], str(a.get("check", ""))[:40], str(a.get("title", ""))[:300],
         str(a.get("detail", ""))[:1000], (str(a["path"])[:2000] if a.get("path") else None),
         str(a.get("fingerprint", ""))[:64], json.dumps(_guard_items(a.get("items")))),
    )  # fmt: skip


def _guard_items(raw) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    for it in raw[:GUARD_ITEMS]:
        if isinstance(it, dict):
            path = it.get("path")
            out.append({"path": str(path)[:2000] if path else None, "fingerprint": str(it.get("fingerprint", ""))[:64],
                        "detail": str(it.get("detail", ""))[:300]})  # fmt: skip
    return out


def pending_files(home: Path) -> list[Path]:
    d = queue_dir(home)
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.suffix == ".sealed")


# ---- reading (unlocked app only) ------------------------------------------------------
def has_work(s) -> bool:
    return bool(pending_files(s.config.home)) or bool(
        s.store.one("SELECT 1 AS x FROM inbox WHERE status='new' LIMIT 1")
    )


def drain(s) -> dict:
    """Move sealed files into the encrypted DB, delete them, then process waiting items.
    Returns counts. Safe to call repeatedly (ids are unique; files are removed only after
    the row is committed)."""
    home: Path = s.config.home
    priv = derive_private_key(s.media_key)
    moved = 0
    for p in pending_files(home):
        item_id = p.stem
        try:
            blob = p.read_bytes()
            header, _ = unpack(unseal(priv, blob))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            log.warning("inbox item %s can't be opened: %s", item_id, type(exc).__name__)
            _quarantine(p)
            continue
        if header.get("kind") == "guard_alert":  # Phase 5 guard: straight into guard_events
            try:
                _store_guard_alert(s, header)
            except (ValueError, KeyError) as exc:
                log.warning("guard alert %s ignored: %s", item_id, type(exc).__name__)
            p.unlink(missing_ok=True)
            moved += 1
            continue
        if not s.store.one("SELECT id FROM inbox WHERE id=?", (item_id,)):
            s.store.x(
                "INSERT INTO inbox (id, received_at, source, kind, sealed_blob, status) VALUES (?,?,?,?,?,'new')",
                (item_id, header["received_at"], header["source"], header["kind"], blob),
            )
        p.unlink(missing_ok=True)
        moved += 1
    processed, failed = 0, 0
    for row in s.store.q("SELECT * FROM inbox WHERE status='new' ORDER BY received_at"):
        try:
            header, body = unpack(unseal(priv, row["sealed_blob"]))
            entry_id = _to_entry(s, header, body)
        except Exception as exc:  # noqa: BLE001 (one bad item must not stop the rest)
            log.warning("inbox item %s failed: %s", row["id"], exc)
            s.store.x("UPDATE inbox SET status='failed', error=? WHERE id=?", (str(exc)[:200], row["id"]))
            failed += 1
            continue
        s.store.x(
            "UPDATE inbox SET status='processed', sealed_blob=NULL, entry_id=?, processed_at=? WHERE id=?",
            (entry_id, datetime.now(UTC).isoformat(timespec="seconds"), row["id"]),
        )
        processed += 1
    if moved or processed or failed:
        s.store.audit("inbox.drain", details={"moved": moved, "processed": processed, "failed": failed}, actor="system")
    return {"moved": moved, "processed": processed, "failed": failed}


def _quarantine(p: Path) -> None:
    try:
        p.rename(p.with_suffix(".bad"))
    except OSError:
        pass


def _to_entry(s, header: dict, body: bytes) -> int:
    created = header.get("received_at")
    if header["kind"] == "note":
        e = s.store.add_entry("text", header["text"].strip(), created_at=created, actor="capture")
        s.jobs.enqueue("embed", {"entry_id": e["id"]})
        s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
        return e["id"]
    if header["kind"] == "voice":
        media_id, sha, path = s.vault.put(body)
        s.store.add_media(media_id, "voice", path.name, sha, header.get("mime"))
        e = s.store.add_entry(
            "voice", "", media_id=media_id, status="pending_transcription", created_at=created, actor="capture"
        )
        s.jobs.enqueue("transcribe", {"entry_id": e["id"]}, dedupe=True)
        return e["id"]
    if header["kind"] == "photo":
        from app.capture.photo import add_photo

        e = add_photo(s, body, header.get("text") or "", created_at=created, actor="capture", source=header["source"])
        return e["id"]
    raise ValueError(f"can't process {header['kind']}")


def status(s) -> dict:
    row = s.store.one(
        "SELECT SUM(status='new') AS waiting, SUM(status='failed') AS failed, "
        "SUM(status='processed' AND seen=0) AS unseen FROM inbox"
    )
    from app.capture import phone

    return {
        "phone_old_files": phone.status(s.config.home)["old_files"],
        "files": len(pending_files(s.config.home)),
        "waiting": int(row["waiting"] or 0),
        "failed": int(row["failed"] or 0),
        "processed_unseen": int(row["unseen"] or 0),
    }
