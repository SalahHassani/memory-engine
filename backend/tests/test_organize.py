"""Phase 6 step 6: file organizer. Synthetic files for Alex Beispiel in a temp folder."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from app.db.store import now_iso
from app.files import organize


def add_file(st, folder_id, path: Path, doc_type="payslip", sensitivity="private", text=b"Lohnabrechnung Alex"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text)
    stt = path.stat()
    return st.x(
        "INSERT INTO files (folder_id, path, name, ext, size, mtime, doc_type, sensitivity, status, indexed_at) "
        "VALUES (?,?,?,?,?,?,?,?, 'indexed', ?)",
        (folder_id, str(path), path.name, path.suffix, stt.st_size, stt.st_mtime, doc_type, sensitivity, now_iso()),
    )


@pytest.fixture
def docs(unlocked, tmp_path):
    client, state, _ = unlocked
    st = state.session.store
    root = tmp_path / "Dokumente"
    root.mkdir()
    fid = st.x("INSERT INTO watched_folders (path, added_at) VALUES (?, ?)", (str(root), now_iso()))
    return client, st, root, fid


def files_on_disk(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def test_suggestions_follow_the_rules(docs):
    _, st, root, fid = docs
    add_file(st, fid, root / "scan_001.pdf")
    add_file(st, fid, root / "Steuerbescheid Alex.pdf", doc_type="tax")
    add_file(st, fid, root / "Ausweis" / "Pass.pdf", doc_type="id_residence", sensitivity="secret")
    add_file(st, fid, root / "Arzt" / "Befund.pdf", doc_type="medical", sensitivity="secret")
    add_file(st, fid, root / "Arzt" / "Rechnung Arzt.pdf", doc_type="invoice", sensitivity="normal")  # secret folder
    add_file(st, fid, root / ".git" / "Rechnung alt.pdf", doc_type="invoice", sensitivity="normal")  # excluded
    add_file(st, fid, root / "notes.txt", doc_type="other", sensitivity="normal")
    year = datetime.now().year
    ym = datetime.now().strftime("%Y-%m")
    got = {s["from"]: s["to"] for s in organize.suggestions(st)}
    assert got == {
        "scan_001.pdf": f"Finance/Payslips/{year}/{ym} Lohnabrechnung.pdf",
        "Steuerbescheid Alex.pdf": f"Finance/Tax/{year}/Steuerbescheid Alex.pdf",
    }
    assert organize._secret_dirs(st) == {str(root / "Ausweis"), str(root / "Arzt")}
    # a secret file directly in the folder makes the whole folder off-limits
    add_file(st, fid, root / "Kontoauszug.pdf", doc_type="bank", sensitivity="secret")
    assert organize.suggestions(st) == []


def test_apply_never_overwrites_and_undo_restores_everything(docs):
    client, st, root, fid = docs
    # Keep root free of secret files so it may be organized.
    add_file(st, fid, root / "Mietvertrag Alex.pdf", doc_type="contract", text=b"new")
    existing = root / "Contracts" / "Mietvertrag Alex.pdf"
    existing.parent.mkdir()
    existing.write_bytes(b"older copy, must stay")
    add_file(st, fid, root / "IMG_2041.jpg", doc_type="invoice", sensitivity="normal")
    before = files_on_disk(root)

    sug = client.get("/api/files/organize").json()["suggestions"]
    assert len(sug) == 2
    r = client.post("/api/files/organize/apply", json={"ids": [s["id"] for s in sug]}).json()
    assert r["done"] == 2 and r["skipped"] == []
    assert existing.read_bytes() == b"older copy, must stay"  # never overwritten
    assert (root / "Contracts" / "Mietvertrag Alex (2).pdf").read_bytes() == b"new"
    moved = st.one("SELECT path, name FROM files WHERE name LIKE 'Mietvertrag Alex (2)%'")
    assert moved and moved["path"].endswith("Contracts/Mietvertrag Alex (2).pdf")
    assert len(files_on_disk(root)) == len(before)  # nothing deleted

    last = client.get("/api/files/organize").json()["last_run"]
    assert last["files"] == 2
    u = client.post("/api/files/organize/undo").json()
    assert u == {"restored": 2, "skipped": []}
    assert files_on_disk(root) == before
    assert not (root / "Finance").exists()  # folders it created are gone again (only if empty)
    assert (root / "Contracts").exists()  # it didn't create this one
    assert client.get("/api/files/organize").json()["last_run"] is None
    assert client.post("/api/files/organize/undo").status_code == 409


def test_changed_files_and_unknown_ids_are_skipped(docs):
    client, st, root, fid = docs
    add_file(st, fid, root / "scan_7.pdf")
    sug = organize.suggestions(st)
    (root / "scan_7.pdf").write_bytes(b"edited since indexing, longer now")
    os.utime(root / "scan_7.pdf")
    r = organize.apply(st, [sug[0]["id"]])
    assert r["done"] == 0 and r["skipped"][0]["reason"] == "changed" and r["run_id"] is None
    assert (root / "scan_7.pdf").exists()
    assert client.post("/api/files/organize/apply", json={"ids": ["f999"]}).status_code == 409
    # the page can only send ids, never paths
    assert client.post("/api/files/organize/apply", json={"ids": [], "to": "/etc"}).status_code == 422
