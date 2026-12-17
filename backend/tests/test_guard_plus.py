"""Phase 6 step 8: new listening ports, grouped alerts, quarantine for risky downloads."""

from __future__ import annotations

import os
from pathlib import Path

from app.guard import checks
from app.guard.daemon import run_once

HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"


def fake_proc(root: Path, sockets: list[tuple[str, str, int, str, str]]) -> Path:
    """sockets: (local hex addr, state, uid, inode, program)."""
    (root / "net").mkdir(parents=True, exist_ok=True)
    lines = [
        f"   {i}: {addr} 00000000:0000 {st} 00000000:00000000 00:00000000 00000000  {uid}        0 {ino} 1\n"
        for i, (addr, st, uid, ino, _) in enumerate(sockets)
    ]
    (root / "net" / "tcp").write_text(HEADER + "".join(lines))
    for pid, (_, _, _, ino, prog) in enumerate(sockets, start=100):
        (root / str(pid) / "fd").mkdir(parents=True, exist_ok=True)
        (root / str(pid) / "comm").write_text(prog + "\n")
        link = root / str(pid) / "fd" / "3"
        if not link.is_symlink():
            os.symlink(f"socket:[{ino}]", link)
    return root


def test_new_listening_program_alerts_once(tmp_path):
    proc = fake_proc(tmp_path / "proc", [("0100007F:1F90", "0A", 1000, "11", "uvicorn")])
    state: dict = {}
    assert checks.check_ports(state, proc, uid=1000) == []  # baseline
    fake_proc(proc, [("0100007F:1F90", "0A", 1000, "11", "uvicorn"), ("00000000:115C", "0A", 1000, "22", "nc"),
                     ("0100007F:0050", "01", 1000, "33", "curl"), ("00000000:0016", "0A", 0, "44", "sshd")])  # fmt: skip
    [a] = checks.check_ports(state, proc, uid=1000)  # only the user's new LISTEN socket
    assert a.check == "port" and a.severity == "warning" and "nc on port 4444" in a.detail
    assert checks.check_ports(state, proc, uid=1000) == []  # known now


def test_loopback_only_is_info(tmp_path):
    proc = fake_proc(tmp_path / "proc", [])
    state: dict = {}
    checks.check_ports(state, proc, uid=1000)
    fake_proc(proc, [("0100007F:2328", "0A", 1000, "55", "jupyter")])
    [a] = checks.check_ports(state, proc, uid=1000)
    assert a.severity == "info" and "only this computer" in a.detail


def test_twenty_downloads_make_one_alert(unlocked, tmp_path, monkeypatch):
    c, _, config = unlocked
    uh = tmp_path / "user"
    (uh / "Downloads").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: uh)
    monkeypatch.setattr(checks, "check_ports", lambda state: [])
    run_once(config.home, uh, now=1000.0, notify=False)
    for i in range(20):
        (uh / "Downloads" / f"invoice{i}.pdf.exe").write_text("MZ")
    sent = run_once(config.home, uh, now=1060.0, notify=False)
    assert len(sent) == 1 and len(sent[0]["items"]) == 20 and sent[0]["detail"].startswith("20 items")
    [ev] = c.get("/api/guard/events").json()["events"]
    assert len(ev["items"]) == 20

    r = c.post(f"/api/guard/events/{ev['id']}/quarantine").json()
    assert r == {"moved": 20, "skipped": 0} and not list((uh / "Downloads").iterdir())
    qdir = config.home / "quarantine"
    assert oct(qdir.stat().st_mode & 0o777) == "0o700"
    assert all(p.stat().st_mode & 0o777 == 0 and "." not in p.name for p in qdir.iterdir())

    ev = c.get("/api/guard/events").json()["events"][0]
    assert ev["status"] == "seen" and len(ev["quarantine"]) == 20
    q = ev["quarantine"][0]
    (uh / "Downloads" / Path(q["original_path"]).name).write_text("new file, same name")
    out = c.post(f"/api/guard/quarantine/{q['id']}/restore").json()["restored"]
    assert out.endswith(" (1).exe") and Path(out).read_text() == "MZ"
    assert c.post(f"/api/guard/quarantine/{q['id']}/restore").status_code == 404

    c.post(f"/api/guard/events/{ev['id']}", json={"action": "this_was_me"})
    from app.guard.config import load_config

    assert len(load_config(config.home)["ignore"]) == 21  # the group and each of its files


def test_quarantine_only_moves_files_inside_downloads(unlocked, tmp_path, monkeypatch):
    c, state, config = unlocked
    uh = tmp_path / "user"
    (uh / "Downloads").mkdir(parents=True)
    secret = tmp_path / "elsewhere.txt"
    secret.write_text("keep me")
    (uh / "Downloads" / "link.exe").symlink_to(secret)
    monkeypatch.setattr(Path, "home", lambda: uh)
    st = state.session.store
    for check, path in (("download", str(secret)), ("download", str(uh / "Downloads" / "link.exe")), ("ssh", None)):
        st.x(
            "INSERT INTO guard_events (alert_id, detected_at, severity, check_name, title, fingerprint, path) "
            "VALUES (?,?,?,?,?,?,?)",
            (f"a-{check}-{path}", "2026-01-01T00:00:00", "warning", check, "t", "f", path),
        )
    ids = [r["id"] for r in st.q("SELECT id FROM guard_events ORDER BY id")]
    assert c.post(f"/api/guard/events/{ids[0]}/quarantine").json() == {"moved": 0, "skipped": 1}
    assert c.post(f"/api/guard/events/{ids[1]}/quarantine").json() == {"moved": 0, "skipped": 1}
    assert c.post(f"/api/guard/events/{ids[2]}/quarantine").status_code == 400
    assert secret.read_text() == "keep me"
