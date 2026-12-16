"""Phase 5 step 1: watched folders, exclusions, isolated text extraction."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.files import service
from app.files.extract import ExtractError, extract_bytes, extract_isolated
from app.files.folders import FolderError, allowed, check_folder, scan
from tests import docfixtures as d


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    docs = h / "Documents"
    (docs / "Wohnen").mkdir(parents=True)
    (docs / "Wohnen" / "mietvertrag.pdf").write_bytes(d.pdf(d.MIETVERTRAG))
    (docs / "notes.md").write_text("Einkaufsliste und Ideen")
    (docs / "brief.docx").write_bytes(d.docx(d.FINANZAMT))
    (docs / ".ssh").mkdir()
    (docs / ".ssh" / "id_ed25519").write_text("PRIVATE KEY")
    (docs / "keys").mkdir()
    (docs / "keys" / "vault.kdbx").write_bytes(b"x" * 10)
    (docs / "project" / "node_modules").mkdir(parents=True)
    (docs / "project" / "node_modules" / "readme.md").write_text("dependency")
    (docs / ".hidden.txt").write_text("hidden")
    (docs / "program.exe").write_bytes(b"MZ")
    (docs / ".env").write_text("SECRET=1")
    (docs / "link.md").symlink_to(docs / ".ssh" / "id_ed25519")
    return h


def test_scan_respects_hard_and_default_exclusions(home):
    found = {f.path.name for f in scan(home / "Documents")}
    assert found == {"mietvertrag.pdf", "notes.md", "brief.docx"}


def test_allowed_single_paths(home):
    roots = [home / "Documents"]
    assert allowed(home / "Documents" / "notes.md", roots)
    assert not allowed(home / "Documents" / ".ssh" / "id_ed25519", roots)
    assert not allowed(home / "Documents" / "keys" / "vault.kdbx", roots)
    assert not allowed(home / "Pictures" / "x.png", roots)


def test_check_folder_rules(home):
    assert check_folder(str(home / "Documents"), home) == (home / "Documents").resolve()
    for bad in (str(home), str(home / "Documents" / ".ssh"), str(home / "missing"), "/"):
        with pytest.raises(FolderError):
            check_folder(bad, home)


@pytest.mark.parametrize(
    "name,data,needle",
    [
        ("v.pdf", d.pdf(d.MIETVERTRAG), "Kaltmiete 780 EUR"),
        ("b.docx", d.docx(d.FINANZAMT), "Belege"),
        ("b.odt", d.odt(d.AUFENTHALT), "15.09.2027"),
        ("n.md", "Grüße aus Köln".encode(), "Grüße"),
        ("n.txt", "Grüße".encode("cp1252"), "Grüße"),
        ("m.eml", d.eml("Ihr Termin", "Bitte kommen Sie am 3. Mai."), "Ihr Termin"),
    ],
)
def test_extract_formats(name, data, needle):
    out = extract_bytes(name, data)
    assert needle in out["text"]


def test_isolated_extraction_and_broken_files_do_not_crash():
    assert "Kaltmiete" in extract_isolated("v.pdf", d.pdf(d.MIETVERTRAG))["text"]
    for name, junk in (("x.pdf", b"%PDF-1.4 garbage"), ("x.docx", b"not a zip"), ("x.eml", b"\xff\xfe\x00")):
        try:
            extract_isolated(name, junk)
        except ExtractError:
            pass  # a clean error is fine; a crash or hang is not


def test_folder_service_and_api(unlocked, home, monkeypatch):
    c, state, _ = unlocked
    monkeypatch.setattr(Path, "home", lambda: home)
    r = c.get("/api/files/folders")
    assert r.status_code == 200 and str(home / "Documents") in r.json()["suggestions"]
    r = c.post("/api/files/folders", json={"path": str(home / "Documents")})
    assert r.status_code == 200, r.text
    fid = r.json()["id"]
    r = c.post("/api/files/folders", json={"path": str(home / "Documents" / "Wohnen")})
    assert r.status_code == 400  # already covered
    r = c.post("/api/files/folders", json={"path": str(home / "Documents" / ".ssh")})
    assert r.status_code == 400
    listed = c.get("/api/files/folders").json()["folders"]
    assert listed[0]["preview"]["files"] == 3
    assert c.patch(f"/api/files/folders/{fid}", json={"include_guard": False}).json()["include_guard"] == 0
    assert service.roots(state.session.store, "guard") == []
    assert c.delete(f"/api/files/folders/{fid}").status_code == 200
    assert c.get("/api/files/folders").json()["folders"] == []
