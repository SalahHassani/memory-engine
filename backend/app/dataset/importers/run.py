"""Preview → import job (background, with progress and cancel)."""

from __future__ import annotations

import io
import json
import secrets
import time
import zipfile

from app.dataset.importers import Files, ImportFormatError, parse
from app.dataset.importers.build import build_items, people_for, preview
from app.dataset.importers.sandbox import parse_isolated
from app.memory.people import all_people

PREVIEW_TTL = 3600  # seconds a parsed upload waits for "Import"
BATCH = 200


def _owner_name(store) -> str | None:
    return store.get_settings().get("user_name") or None


def _prune(s) -> None:
    now = time.monotonic()
    for token in [t for t, v in s.imports.items() if now - v["at"] > PREVIEW_TTL and not v.get("import_id")]:
        s.imports.pop(token, None)


def make_preview(s, source: str, files: Files, isolated: bool = True) -> dict:
    """Parse the upload (in the sandboxed process) and keep it in memory for the import."""
    _prune(s)
    name = _owner_name(s.store)
    parsed = parse_isolated(source, files, name) if isolated else parse(source, files, name)
    token = secrets.token_urlsafe(16)
    s.imports[token] = {"parsed": parsed, "files": files, "at": time.monotonic()}
    return {"token": token, **owner_preview(s, token, parsed["owner_guess"])}


def owner_preview(s, token: str, owner: str | None) -> dict:
    item = s.imports.get(token)
    if not item:
        raise LookupError(token)
    parsed = item["parsed"]
    if owner is not None and owner not in parsed["senders"]:
        raise ImportFormatError("unknown sender")
    people = people_for(parsed, owner, s.store.list_facts(), all_people(s.store))
    return preview(parsed, owner, people)


def start(s, token: str, owner: str, keep_original: bool = False) -> dict:
    from app.db.store import now_iso

    item = s.imports.get(token)
    if not item:
        raise LookupError(token)
    if item.get("import_id"):
        raise ImportFormatError("This upload is already being imported.")
    parsed = item["parsed"]
    if owner not in parsed["senders"]:
        raise ImportFormatError("Pick which sender is you.")
    item.update(owner=owner, keep_original=keep_original)
    iid = s.store.x(
        "INSERT INTO import_jobs (created_at, source, token, file_names) VALUES (?,?,?,?)",
        (now_iso(), parsed["source"], token, json.dumps([n.rsplit("/", 1)[-1] for n, _ in item["files"]][:50])),
    )
    item["import_id"] = iid
    job_id = s.jobs.enqueue("import", {"import_id": iid})
    s.store.x("UPDATE import_jobs SET job_id=? WHERE id=?", (job_id, iid))
    s.store.audit("import.start", f"import:{iid}", {"source": parsed["source"], "keep_original": keep_original})
    return get(s.store, iid) or {}


def get(store, iid: int) -> dict | None:
    r = store.one("SELECT * FROM import_jobs WHERE id=?", (iid,))
    if not r:
        return None
    r = dict(r)
    r.pop("token", None)
    r["counts"] = json.loads(r["counts"] or "{}")
    r["file_names"] = json.loads(r["file_names"] or "[]")
    job = store.one("SELECT status, progress, note FROM jobs WHERE id=?", (r["job_id"],)) if r["job_id"] else None
    r["progress"] = job["progress"] if job else (1.0 if r["status"] == "done" else 0.0)
    r["progress_note"] = job["note"] if job else None
    return r


def list_imports(store) -> list[dict]:
    return [
        g for g in (get(store, r["id"]) for r in store.q("SELECT id FROM import_jobs ORDER BY id DESC LIMIT 50")) if g
    ]


def _original_archive(files: Files) -> bytes:
    if len(files) == 1:
        return files[0][1]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files:
            zf.writestr(name, data)
    return buf.getvalue()


def run_job(s, payload: dict, ctx) -> dict:
    """The 'import' job: create entries for my own messages, then queue generation."""
    from app.db.store import now_iso
    from app.workers.queue import JobCancelled

    store = s.store
    iid = int(payload["import_id"])
    row = store.one("SELECT * FROM import_jobs WHERE id=?", (iid,))
    if not row:
        return {"skipped": "import not found"}
    item = s.imports.get(row["token"] or "")
    if not item:
        store.x(
            "UPDATE import_jobs SET status='failed', error=?, finished_at=? WHERE id=?",
            ("The upload was cleared when the app locked. Please import the file again.", now_iso(), iid),
        )
        return {"failed": "upload no longer in memory"}
    store.x("UPDATE import_jobs SET status='running' WHERE id=?", (iid,))
    parsed = item["parsed"]
    ctx.progress(0.02, "preparing")
    people = people_for(parsed, item["owner"], store.list_facts(), all_people(store))
    items, counts = build_items(parsed, item["owner"], people)
    dates = sorted(i["date"] for i in items if i["date"])
    created = 0
    try:
        for start_at in range(0, len(items), BATCH):
            ctx.check_cancelled()
            batch = items[start_at : start_at + BATCH]
            with store.lock:  # one transaction per batch
                store.conn.execute("BEGIN")
                try:
                    store.conn.executemany(
                        "INSERT INTO entries (created_at, kind, text, status, sensitivity, import_id, context) "
                        "VALUES (?,?,?,?,?,?,?)",
                        [(it["date"] or now_iso(), "text", it["text"], "processed", "normal", iid, it["context"])
                         for it in batch],
                    )  # fmt: skip
                    store.conn.execute("COMMIT")
                except Exception:
                    store.conn.execute("ROLLBACK")
                    raise
            created += len(batch)
            ctx.progress(0.05 + 0.9 * created / max(1, len(items)), f"{created}/{len(items)} entries")
    except JobCancelled:
        store.x("DELETE FROM entries WHERE import_id=?", (iid,))
        store.x("UPDATE import_jobs SET status='cancelled', finished_at=? WHERE id=?", (now_iso(), iid))
        s.imports.pop(row["token"], None)
        store.audit("import.cancel", f"import:{iid}")
        raise
    media_id = None
    if item.get("keep_original"):
        media_id, _sha, _path = s.vault.put(_original_archive(item["files"]))
    store.x(
        "UPDATE import_jobs SET status='done', counts=?, entries_created=?, date_from=?, date_to=?, "
        "original_media_id=?, token=NULL, finished_at=? WHERE id=?",
        (json.dumps(counts), created, dates[0][:10] if dates else None, dates[-1][:10] if dates else None,
         media_id, now_iso(), iid),
    )  # fmt: skip
    s.imports.pop(row["token"], None)  # the parsed upload (with others' raw messages) is dropped now
    store.audit("import.done", f"import:{iid}", {"entries": created, "source": parsed["source"]})
    if created and store.get_settings().get("example_generator", "local") != "off":
        s.jobs.enqueue("generate", {"limit": created + 50}, dedupe=True)
    return {"import_id": iid, "entries": created, "counts": counts}
