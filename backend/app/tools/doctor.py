"""`make doctor`: one command that checks the local setup and says how to fix each problem.

    python -m app.tools.doctor [--repo PATH] [--ollama-model NAME]

Runs without unlocking: it never opens the encrypted database. Each check prints a
green (ok), amber (warning / info) or red (problem) line; every red line carries a fix.
Exit code 1 when anything is red.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx

OK, WARN, FAIL = "ok", "warn", "fail"
BACKUP_MARKER = "last_backup"
MIN_NODE = 20
DISK_RED_GB, DISK_AMBER_GB = 2, 10
BACKUP_AMBER_DAYS, BACKUP_RED_DAYS = 14, 30
UNIT_NAMES = ("memory-engine.service", "memory-engine-reminders.service")


@dataclass
class Check:
    status: str
    label: str
    detail: str = ""
    fix: str = ""


def write_backup_marker(home: Path, stamp: str) -> None:
    """Record only the time of the last backup (no content) for the doctor."""
    try:
        (home / BACKUP_MARKER).write_text(stamp + "\n", encoding="utf-8")
    except OSError:
        pass


def _run(cmd: list[str], timeout: float = 5) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


# ---- individual checks --------------------------------------------------------------
def check_python(version: tuple[int, int] = sys.version_info[:2]) -> Check:
    v = f"{version[0]}.{version[1]}"
    if (3, 12) <= version < (3, 14):
        return Check(OK, "Python", v)
    return Check(FAIL, "Python", f"{v} (need 3.12 or 3.13)", "uv python install 3.12, then make setup")


def check_node(run: Callable[[list[str]], str | None] = _run) -> Check:
    out = run(["node", "--version"])
    if not out:
        return Check(
            FAIL, "Node.js", "not found", f"install Node.js {MIN_NODE}+ (https://nodejs.org or your package manager)"
        )
    m = re.match(r"v?(\d+)", out)
    if m and int(m.group(1)) >= MIN_NODE:
        return Check(OK, "Node.js", out)
    return Check(FAIL, "Node.js", f"{out} (need {MIN_NODE}+)", f"update Node.js to {MIN_NODE}+")


def check_keyring() -> Check:
    try:
        import keyring
        from keyring.backends import fail

        kr = keyring.get_keyring()
    except Exception as exc:  # noqa: BLE001 (report any backend failure)
        return Check(FAIL, "OS keyring", str(exc)[:80], "install gnome-keyring or KWallet (Secret Service)")
    name = type(kr).__module__ + "." + type(kr).__name__
    if isinstance(kr, fail.Keyring) or "null" in name.lower():
        return Check(
            FAIL,
            "OS keyring",
            "no usable backend",
            "install and unlock gnome-keyring or KWallet (Secret Service), then log in again",
        )
    return Check(OK, "OS keyring", type(kr).__name__)


def check_speech_models(home: Path, verify_hashes: bool = True) -> list[Check]:
    from app.speech import models as sm

    out: list[Check] = []
    missing, bad = [], []
    for f in sm.FILES:
        p = sm.path_for(f, home)
        if not p.exists():
            missing.append(f"{f.group}/{f.name}")
        elif verify_hashes and not sm.verify(f, p):
            bad.append(f"{f.group}/{f.name}")
    if missing:
        out.append(Check(FAIL, "Voice + VAD models", f"missing: {', '.join(missing)}", "make models"))
    elif bad:
        out.append(
            Check(
                FAIL,
                "Voice + VAD models",
                f"checksum mismatch: {', '.join(bad)}",
                "delete those files, then make models",
            )
        )
    else:
        out.append(Check(OK, "Voice + VAD models", f"{len(sm.FILES)} files, checksums ok"))
    if importlib.util.find_spec("piper") is None:
        out.append(Check(FAIL, "Piper (local voice)", "package not installed", "make setup"))
    else:
        out.append(Check(OK, "Piper (local voice)", "installed"))
    return out


def check_ollama(url: str, wanted: str, transport: httpx.BaseTransport | None = None) -> list[Check]:
    try:
        with httpx.Client(base_url=url, timeout=3, transport=transport, trust_env=False) as c:
            r = c.get("/api/tags")
            r.raise_for_status()
            names = [m.get("name", "") for m in r.json().get("models", [])]
    except Exception:  # noqa: BLE001
        return [
            Check(
                FAIL,
                "Ollama",
                f"not reachable at {url}",
                "install: curl -fsSL https://ollama.com/install.sh | sh, then: systemctl start ollama",
            )
        ]
    base = wanted.split(":")[0]
    found = wanted in names or (":" not in wanted and any(n.split(":")[0] == base for n in names))
    model = (
        Check(OK, "Ollama model", wanted)
        if found
        else Check(FAIL, "Ollama model", f"{wanted} not pulled", f"ollama pull {wanted}")
    )
    return [Check(OK, "Ollama", f"running, {len(names)} model(s)"), model]


def check_disk(home: Path, usage: Callable[[str], tuple] = shutil.disk_usage) -> Check:
    p = home
    while not p.exists() and p != p.parent:
        p = p.parent
    free_gb = usage(str(p))[2] / 1e9
    detail = f"{free_gb:.1f} GB free at {p}"
    if free_gb < DISK_RED_GB:
        return Check(FAIL, "Disk space", detail, "free up space (local models and training need several GB)")
    if free_gb < DISK_AMBER_GB:
        return Check(WARN, "Disk space", detail + " (training a model needs ~10 GB)")
    return Check(OK, "Disk space", detail)


def check_backup(home: Path, now: datetime | None = None) -> Check:
    now = now or datetime.now(UTC)
    marker = home / BACKUP_MARKER
    try:
        stamp = datetime.fromisoformat(marker.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return Check(WARN, "Last backup", "none recorded", "Settings → Backup → Export backup")
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    days = (now - stamp).days
    detail = f"{days} day(s) ago"
    if days >= BACKUP_RED_DAYS:
        return Check(FAIL, "Last backup", detail, "Settings → Backup → Export backup")
    if days >= BACKUP_AMBER_DAYS:
        return Check(WARN, "Last backup", detail, "Settings → Backup → Export backup")
    return Check(OK, "Last backup", detail)


def check_gpu(run: Callable[[list[str]], str | None] = _run) -> Check:
    out = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    if not out:
        return Check(WARN, "GPU", "no NVIDIA GPU found: training will need a rented GPU (or a CPU trial)")
    name, _, mem = out.splitlines()[0].rpartition(",")
    try:
        vram = f"{int(mem.strip()) / 1024:.0f} GB VRAM"
    except ValueError:
        vram = mem.strip()
    return Check(OK, "GPU", f"{name.strip()}, {vram}")


def _unit_paths(text: str, home: Path) -> Iterable[tuple[str, str]]:
    for line in text.splitlines():
        key, sep, val = line.partition("=")
        if not sep or key.strip() not in ("ExecStart", "WorkingDirectory"):
            continue
        first = val.strip().lstrip("-@+!").split()[0] if val.strip() else ""
        yield key.strip(), first.replace("%h", str(home))


def check_autostart(unit_dir: Path, home: Path, repo: Path | None) -> list[Check]:
    units = [unit_dir / n for n in UNIT_NAMES if (unit_dir / n).exists()]
    if not units:
        return [Check(OK, "Autostart", "not installed (optional: make install-autostart)")]
    out = []
    for u in units:
        problems, old_style = [], False
        for key, path in _unit_paths(u.read_text(encoding="utf-8"), home):
            p = Path(path)
            if key == "ExecStart":
                old_style = old_style or p.name == "uv"
                if not (p.is_file() and os.access(p, os.X_OK)):
                    problems.append(f"{key} {path} missing")
            elif not p.is_dir():
                problems.append(f"{key} {path} missing")
        if problems:
            fix = f"cd {repo} && make install-autostart" if repo else "make install-autostart"
            out.append(Check(FAIL, f"Autostart {u.name}", "; ".join(problems), fix))
        elif old_style:
            out.append(
                Check(
                    WARN,
                    f"Autostart {u.name}",
                    "uses a fixed uv path (breaks if uv moves)",
                    "make install-autostart (uses the wrapper script)",
                )
            )
        else:
            out.append(Check(OK, f"Autostart {u.name}", "paths valid"))
    return out


# ---- runner ----------------------------------------------------------------------
def run_all(
    home: Path, repo: Path | None, ollama_url: str, ollama_model: str, verify_hashes: bool = True
) -> list[Check]:
    checks = [check_python(), check_node(), check_keyring()]
    checks += check_speech_models(home, verify_hashes)
    checks += check_ollama(ollama_url, ollama_model)
    checks += [check_disk(home), check_backup(home), check_gpu()]
    checks += check_autostart(Path.home() / ".config/systemd/user", Path.home(), repo)
    return checks


def render(checks: list[Check], color: bool) -> str:
    sym = {OK: ("✓", "32"), WARN: ("!", "33"), FAIL: ("✗", "31")}
    lines = []
    for c in checks:
        s, code = sym[c.status]
        head = f"\033[{code}m{s}\033[0m" if color else s
        line = f"  {head} {c.label}: {c.detail}"
        if c.fix and c.status != OK:
            line += f"\n      fix: {c.fix}"
        lines.append(line)
    fails = sum(c.status == FAIL for c in checks)
    lines.append("")
    lines.append("  All good." if not fails else f"  {fails} problem(s) to fix.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    from app.config import load_config
    from app.db.store import DEFAULT_SETTINGS

    ap = argparse.ArgumentParser(description="Check the Memory Engine setup.")
    ap.add_argument("--repo", type=Path, default=None)
    ap.add_argument("--ollama-model", default=os.environ.get("MEMORY_ENGINE_OLLAMA_MODEL"))
    ap.add_argument("--quick", action="store_true", help="skip checksum verification of model files")
    a = ap.parse_args(argv)
    cfg = load_config()
    model = a.ollama_model or DEFAULT_SETTINGS["ollama_model"]
    checks = run_all(cfg.home, a.repo, cfg.ollama_url, model, verify_hashes=not a.quick)
    print(render(checks, color=sys.stdout.isatty()))
    return 1 if any(c.status == FAIL for c in checks) else 0


if __name__ == "__main__":
    raise SystemExit(main())
