"""Phase 6 step 9: fixes from the security review."""

from __future__ import annotations

import logging
import subprocess

from app.main import _NoQueryStrings


def test_access_log_drops_query_strings():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("127.0.0.1:5", "GET", "/api/files/search?q=Alex+Beispiel+Steuer", "1.1", 200), None)  # fmt: skip
    assert _NoQueryStrings().filter(rec)
    assert "Beispiel" not in rec.getMessage() and "/api/files/search" in rec.getMessage()


def test_opening_a_program_shows_its_folder_instead(unlocked, tmp_path, monkeypatch):
    c, state, _ = unlocked
    st = state.session.store
    folder = tmp_path / "Downloads"
    folder.mkdir()
    (folder / "rechnung.pdf.exe").write_text("MZ")
    (folder / "rechnung.pdf").write_text("%PDF")
    fid = st.x("INSERT INTO watched_folders (path, added_at) VALUES (?, ?)", (str(folder), "2026-01-01"))
    ids = []
    for name in ("rechnung.pdf.exe", "rechnung.pdf"):
        ids.append(st.x(
            "INSERT INTO files (folder_id, path, name, ext, size, mtime, status) VALUES (?,?,?,?,?,?,?)",
            (fid, str(folder / name), name, name.rsplit(".", 1)[1], 2, 0.0, "indexed"),
        ))  # fmt: skip
    opened: list[list[str]] = []
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: opened.append(args))
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/xdg-open")
    r = c.post(f"/api/files/{ids[0]}/open", json={"reveal": False}).json()
    assert r["revealed"] is True and opened[-1][1] == str(folder)
    r = c.post(f"/api/files/{ids[1]}/open", json={"reveal": False}).json()
    assert r["revealed"] is False and opened[-1][1] == str(folder / "rechnung.pdf")


def test_options_are_covered_by_the_injection_guard():
    from app.ai.prompts import INJECTION_GUARD

    assert "<options>" in INJECTION_GUARD
