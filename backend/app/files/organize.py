"""File organizer (Phase 6 step 6): suggest tidy moves and renames, apply only what I pick,
and keep an undo log.

Hard rules, checked again for every single file right before it changes:
- never deletes anything and never overwrites (a no-replace link + unlink; a free name
  like "x (2).pdf" if the target name is taken);
- never touches secret files, folders that hold secret files, or excluded places;
- stays inside the watched folder the file is already in;
- only applies changes the server suggested itself (the page sends ids, not paths);
- skips files that changed on disk since they were indexed.
Rules only, no AI: nothing about my files leaves this computer for this.
"""

from __future__ import annotations

import errno
import json
import os
import re
from datetime import datetime
from pathlib import Path

from app.db.store import now_iso
from app.files.folders import allowed, default_excluded, hard_excluded

# doc_type -> target folder inside the watched folder ({year} = the file's year).
TARGETS: dict[str, str] = {
    "payslip": "Finance/Payslips/{year}",
    "tax": "Finance/Tax/{year}",
    "invoice": "Finance/Invoices/{year}",
    "insurance": "Insurance",
    "contract": "Contracts",
    "certificate": "Certificates",
    "authority_letter": "Letters/Authorities/{year}",
    "cv": "Career/CV",
}
# Generic names worth a real one: "2026-03 Rechnung.pdf".
LABELS: dict[str, str] = {
    "payslip": "Lohnabrechnung",
    "tax": "Steuer",
    "invoice": "Rechnung",
    "insurance": "Versicherung",
    "contract": "Vertrag",
    "certificate": "Zeugnis",
    "authority_letter": "Behördenbrief",
    "cv": "Lebenslauf",
}
CONTRACT_KINDS = ("mietvertrag", "arbeitsvertrag", "handyvertrag")
GENERIC = re.compile(
    r"^(scan|scanned|img|image|dok|doc|document|dokument|file|datei|unbenannt|untitled|neu|new|"
    r"download|photo|foto|pxl|cam)[ _\-]?\(?\d*\)?([ _\-]\d+)*$|^\d{6,}$",
    re.IGNORECASE,
)


class OrganizeError(ValueError):
    pass


def _year_month(mtime: float) -> tuple[int, str]:
    d = datetime.fromtimestamp(mtime)
    return d.year, d.strftime("%Y-%m")


def _label(row: dict) -> str:
    if row["doc_type"] == "contract":
        hay = f"{row['name']} {row.get('summary') or ''}".lower()
        for k in CONTRACT_KINDS:
            if k in hay:
                return k.capitalize()
    return LABELS[row["doc_type"]]


def _secret_dirs(store) -> set[str]:
    return {str(Path(r["path"]).parent) for r in store.q("SELECT path FROM files WHERE sensitivity='secret'")}


def _rows(store) -> list[dict]:
    return store.q(
        "SELECT f.id, f.path, f.name, f.ext, f.size, f.mtime, f.doc_type, f.sensitivity, f.summary, w.path root "
        "FROM files f JOIN watched_folders w ON w.id = f.folder_id "
        "WHERE f.status='indexed' AND f.sensitivity != 'secret' ORDER BY f.path"
    )


def _safe_dir(path: Path, root: Path, secret: set[str]) -> bool:
    return (
        (path == root or root in path.parents)
        and not hard_excluded(path)
        and (path == root or not default_excluded(path, root))
        and str(path) not in secret
    )


def suggestions(store) -> list[dict]:
    secret = _secret_dirs(store)
    out: list[dict] = []
    for r in _rows(store):
        src, root = Path(r["path"]), Path(r["root"])
        if not _safe_dir(src.parent, root, secret) or r["doc_type"] not in TARGETS:
            continue
        year, ym = _year_month(r["mtime"])
        target_dir = root / TARGETS[r["doc_type"]].format(year=year)
        name = src.name
        if GENERIC.match(src.stem):
            name = f"{ym} {_label(r)}{src.suffix.lower()}"
        dest = target_dir / name
        if dest == src or not _safe_dir(target_dir, root, secret):
            continue
        out.append(
            {
                "id": f"f{r['id']}",
                "file_id": r["id"],
                "doc_type": r["doc_type"],
                "group": str(target_dir.relative_to(root)) if target_dir != src.parent else "rename",
                "root": str(root),
                "from": str(src.relative_to(root)),
                "to": str(dest.relative_to(root)),
                "moves": target_dir != src.parent,
                "renames": name != src.name,
            }
        )
    return out


def _free_name(dest: Path) -> Path:
    if not dest.exists():
        return dest
    for i in range(2, 100):
        cand = dest.with_name(f"{dest.stem} ({i}){dest.suffix}")
        if not cand.exists():
            return cand
    raise OrganizeError("no free name")


def _move_no_replace(src: Path, dest: Path) -> None:
    """Move without ever replacing an existing file."""
    try:
        os.link(src, dest)  # atomic: fails with FileExistsError if dest exists
    except FileExistsError:
        raise
    except OSError as e:
        if e.errno == errno.EXDEV:
            raise OrganizeError("different drive") from e
        # File system without hard links (e.g. a FAT USB stick): check, then rename.
        if dest.exists():
            raise FileExistsError(str(dest)) from e
        os.rename(src, dest)
        return
    os.unlink(src)


def _make_dirs(target: Path, root: Path) -> list[str]:
    created: list[str] = []
    missing = []
    p = target
    while p != root and not p.exists():
        missing.append(p)
        p = p.parent
    for d in reversed(missing):
        d.mkdir()
        created.append(str(d))
    return created


def apply(store, ids: list[str]) -> dict:
    wanted = set(ids)
    plan = [s for s in suggestions(store) if s["id"] in wanted]
    if not plan:
        raise OrganizeError("Nothing to apply: the suggestions changed. Reload and try again.")
    roots = [Path(r["path"]) for r in store.q("SELECT path FROM watched_folders")]
    run = store.x("INSERT INTO organize_runs (created_at) VALUES (?)", (now_iso(),))
    done, skipped = 0, []
    for s in plan:
        row = store.one("SELECT path, size, mtime, sensitivity FROM files WHERE id=?", (s["file_id"],))
        root = Path(s["root"])
        src, dest = root / s["from"], root / s["to"]
        reason = None
        if not row or row["sensitivity"] == "secret" or Path(row["path"]) != src:
            reason = "changed"
        elif not src.is_file() or src.is_symlink():
            reason = "missing"
        else:
            st = src.stat()
            if st.st_size != row["size"] or abs(st.st_mtime - row["mtime"]) > 1:
                reason = "changed"
        if reason is None:
            created = _make_dirs(dest.parent, root)
            try:
                dest = _free_name(dest)
                if not allowed(dest, roots):
                    raise OrganizeError("not allowed")
                _move_no_replace(src, dest)
            except (OSError, OrganizeError):
                reason = "failed"
                for d in reversed(created):
                    _rmdir_if_empty(Path(d))
            else:
                store.x("UPDATE files SET path=?, name=? WHERE id=?", (str(dest), dest.name, s["file_id"]))
                store.x(
                    "INSERT INTO organize_moves (run_id, file_id, src, dst, created_dirs) VALUES (?,?,?,?,?)",
                    (run, s["file_id"], str(src), str(dest), json.dumps(created)),
                )
                done += 1
        if reason:
            skipped.append({"id": s["id"], "from": s["from"], "reason": reason})
    if not done:
        store.x("DELETE FROM organize_runs WHERE id=?", (run,))
    store.audit("files.organize", f"run:{run}", {"moved": done, "skipped": len(skipped)})
    return {"run_id": run if done else None, "done": done, "skipped": skipped}


def _rmdir_if_empty(d: Path) -> None:
    try:
        d.rmdir()  # only works when empty: never removes files
    except OSError:
        pass


def last_run(store) -> dict | None:
    r = store.one("SELECT id, created_at FROM organize_runs WHERE undone_at IS NULL ORDER BY id DESC LIMIT 1")
    if not r:
        return None
    n = store.one("SELECT COUNT(*) c FROM organize_moves WHERE run_id=?", (r["id"],))
    return {"run_id": r["id"], "created_at": r["created_at"], "files": n["c"] if n else 0}


def undo_last(store) -> dict:
    run = last_run(store)
    if not run:
        raise OrganizeError("There is nothing to undo.")
    back, skipped = 0, []
    moves = store.q("SELECT * FROM organize_moves WHERE run_id=? ORDER BY id DESC", (run["run_id"],))
    for m in moves:
        src, dst = Path(m["src"]), Path(m["dst"])
        try:
            if not dst.is_file() or src.exists():
                raise FileExistsError
            src.parent.mkdir(parents=True, exist_ok=True)
            _move_no_replace(dst, src)
        except (OSError, OrganizeError):
            skipped.append({"file": dst.name, "reason": "moved_or_taken"})
            continue
        store.x("UPDATE files SET path=?, name=? WHERE id=?", (str(src), src.name, m["file_id"]))
        for d in reversed(json.loads(m["created_dirs"])):
            _rmdir_if_empty(Path(d))
        back += 1
    store.x("UPDATE organize_runs SET undone_at=? WHERE id=?", (now_iso(), run["run_id"]))
    store.audit("files.organize_undo", f"run:{run['run_id']}", {"restored": back, "skipped": len(skipped)})
    return {"restored": back, "skipped": skipped}
