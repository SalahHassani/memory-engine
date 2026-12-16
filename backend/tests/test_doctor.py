"""make doctor: each check gives green/amber/red with a fix for every red line."""

from datetime import UTC, datetime, timedelta

import httpx

from app.tools import doctor as d


def test_python_and_node_versions():
    assert d.check_python((3, 12)).status == d.OK
    bad = d.check_python((3, 11))
    assert bad.status == d.FAIL and bad.fix
    assert d.check_node(lambda cmd: "v22.3.0").status == d.OK
    assert d.check_node(lambda cmd: "v18.1.0").status == d.FAIL
    missing = d.check_node(lambda cmd: None)
    assert missing.status == d.FAIL and "Node" in missing.fix


def test_ollama_reachable_and_model_pulled():
    def handler(req):
        return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b-instruct"}]})

    t = httpx.MockTransport(handler)
    ok = d.check_ollama("http://127.0.0.1:11434", "qwen2.5:7b-instruct", transport=t)
    assert [c.status for c in ok] == [d.OK, d.OK]
    missing = d.check_ollama("http://127.0.0.1:11434", "llama3.1:8b-instruct", transport=t)
    assert missing[1].status == d.FAIL and missing[1].fix == "ollama pull llama3.1:8b-instruct"

    def down(req):
        raise httpx.ConnectError("refused")

    off = d.check_ollama("http://127.0.0.1:11434", "x", transport=httpx.MockTransport(down))
    assert off[0].status == d.FAIL and "ollama" in off[0].fix


def test_disk_thresholds(tmp_path):
    gb = 1_000_000_000
    assert d.check_disk(tmp_path, lambda p: (0, 0, 50 * gb)).status == d.OK
    assert d.check_disk(tmp_path, lambda p: (0, 0, 5 * gb)).status == d.WARN
    assert d.check_disk(tmp_path / "missing" / "dir", lambda p: (0, 0, 1 * gb)).status == d.FAIL


def test_backup_age_from_marker(tmp_path):
    now = datetime(2026, 12, 16, tzinfo=UTC)
    assert d.check_backup(tmp_path, now).status == d.WARN  # none recorded
    d.write_backup_marker(tmp_path, (now - timedelta(days=2)).isoformat())
    assert d.check_backup(tmp_path, now).status == d.OK
    d.write_backup_marker(tmp_path, (now - timedelta(days=40)).isoformat())
    old = d.check_backup(tmp_path, now)
    assert old.status == d.FAIL and "Export backup" in old.fix
    assert (tmp_path / "last_backup").read_text().count("\n") == 1  # only a timestamp


def test_gpu_detection():
    assert d.check_gpu(lambda cmd: None).status == d.WARN
    ok = d.check_gpu(lambda cmd: "NVIDIA GeForce RTX 4070, 12282")
    assert ok.status == d.OK and "12 GB" in ok.detail


def test_speech_models_missing(tmp_path):
    checks = d.check_speech_models(tmp_path, verify_hashes=False)
    assert checks[0].status == d.FAIL and checks[0].fix == "make models"


def _unit(dir_, name, exec_start):
    dir_.mkdir(parents=True, exist_ok=True)
    (dir_ / name).write_text(f"[Service]\nExecStart={exec_start}\n")


def test_autostart_units_checked(tmp_path):
    home, units, repo = tmp_path / "home", tmp_path / "units", tmp_path / "home" / "memory-engine"
    assert d.check_autostart(units, home, repo)[0].status == d.OK  # not installed

    script = repo / "scripts" / "autostart.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\n")
    script.chmod(0o755)
    _unit(units, "memory-engine.service", "%h/memory-engine/scripts/autostart.sh main")
    assert [c.status for c in d.check_autostart(units, home, repo)] == [d.OK]

    script.unlink()  # repo moved / deleted
    broken = d.check_autostart(units, home, repo)[0]
    assert broken.status == d.FAIL and "install-autostart" in broken.fix

    uv = tmp_path / "bin" / "uv"
    uv.parent.mkdir()
    uv.write_text("")
    uv.chmod(0o755)
    _unit(units, "memory-engine.service", f"{uv} run python -m app.main")
    assert d.check_autostart(units, home, repo)[0].status == d.WARN  # old hard-coded uv path


def test_render_has_fix_for_every_red_line():
    checks = [d.Check(d.OK, "A", "fine"), d.Check(d.FAIL, "B", "broken", "do this")]
    out = d.render(checks, color=False)
    assert "✓ A: fine" in out and "✗ B: broken" in out and "fix: do this" in out and "1 problem" in out
