"""Guard checks (Phase 5 spec section 4). Pure functions over the file system; each returns
alerts and updates the baseline it was given. Nothing here reads document contents except
small samples of recently changed text files (to spot encryption) and config files whose
*hash* is compared."""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from app.files.folders import DEFAULT_DIRS, hard_excluded

MASS_CHANGE_FILES = 50
ENTROPY_LIMIT = 7.2
TEXT_EXT = {".txt", ".md", ".csv", ".eml", ".rtf", ".html", ".json", ".xml", ".tex"}
RANSOM_EXT = {".locked", ".encrypted", ".crypt", ".crypted", ".enc", ".cry", ".locky", ".wncry", ".ryk"}
RANSOM_NOTE = re.compile(
    r"(decrypt|restore|recover)[-_ ]?(files|instructions|readme)|how[-_ ]to[-_ ]decrypt|readme[-_]?decrypt", re.I
)
RISKY_EXT = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".jar", ".sh", ".run", ".appimage", ".bin",
             ".docm", ".xlsm", ".pptm", ".desktop"}  # fmt: skip
DOC_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".jpg", ".jpeg", ".png", ".txt", ".zip", ".mp3", ".mp4"}
RC_FILES = (".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".config/fish/config.fish")


@dataclass
class Alert:
    severity: str  # info | warning | high
    check: str
    title: str
    detail: str
    path: str | None = None
    fingerprint: str = ""

    def __post_init__(self):
        if not self.fingerprint:
            self.fingerprint = hashlib.sha256(f"{self.check}|{self.path}|{self.detail}".encode()).hexdigest()[:32]

    def as_dict(self) -> dict:
        return asdict(self)


def _hash_file(p: Path) -> str | None:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return None


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in Counter(data).values())


def _diff(kind: str, old: dict, new: dict) -> list[tuple[str, str]]:
    """(change, name) for added/changed entries."""
    out = []
    for name, h in new.items():
        if name not in old:
            out.append(("added", name))
        elif old[name] != h:
            out.append(("changed", name))
    return out


# ---- autostart and shell start-up files ------------------------------------------------
def snapshot_autostart(user_home: Path) -> dict[str, str]:
    snap: dict[str, str] = {}
    for d in (user_home / ".config" / "autostart", user_home / ".config" / "systemd" / "user",
              user_home / ".config" / "environment.d"):  # fmt: skip
        if d.is_dir():
            for p in d.iterdir():
                if p.is_file() and not p.name.startswith("memory-engine"):
                    snap[str(p)] = _hash_file(p) or ""
    for rc in RC_FILES:
        p = user_home / rc
        if p.is_file():
            snap[str(p)] = _hash_file(p) or ""
    if shutil.which("crontab"):
        try:
            out = subprocess.run(["crontab", "-l"], capture_output=True, timeout=10, check=False).stdout
            snap["crontab"] = hashlib.sha256(out).hexdigest() if out.strip() else ""
        except (OSError, subprocess.SubprocessError):
            pass
    return snap


def check_autostart(user_home: Path, state: dict) -> list[Alert]:
    new = snapshot_autostart(user_home)
    old = state.get("autostart")
    state["autostart"] = new
    if old is None:
        return []
    alerts = []
    for change, name in _diff("autostart", old, new):
        if name == "crontab" and not new[name]:
            continue
        rc = any(name.endswith(r) for r in RC_FILES)
        alerts.append(Alert(
            "warning", "autostart",
            ("A shell start-up file changed" if rc else "A program was set to start automatically")
            if change == "changed" or rc else "A program was set to start automatically",
            f"{change}: {name.replace(str(user_home), '~')}", name if name != "crontab" else None,
            fingerprint=hashlib.sha256(f"autostart|{name}|{new[name]}".encode()).hexdigest()[:32],
        ))  # fmt: skip
    return alerts


# ---- SSH ----------------------------------------------------------------------------------
def check_ssh(user_home: Path, state: dict) -> list[Alert]:
    p = user_home / ".ssh" / "authorized_keys"
    h = _hash_file(p) if p.exists() else ""
    old = state.get("ssh_authorized_keys")
    state["ssh_authorized_keys"] = h
    if old is None or old == h or not h:
        return []
    return [Alert("high", "ssh", "Someone can now log in to this computer with a new SSH key",
                  "~/.ssh/authorized_keys changed", str(p),
                  fingerprint=hashlib.sha256(f"ssh|{h}".encode()).hexdigest()[:32])]  # fmt: skip


# ---- risky downloads ----------------------------------------------------------------------
def risky_reason(p: Path) -> str | None:
    name = p.name.lower()
    suffixes = [s.lower() for s in p.suffixes]
    if len(suffixes) >= 2 and suffixes[-1] in RISKY_EXT and suffixes[-2] in DOC_EXT:
        return "double extension (looks like a document, is a program)"
    if p.suffix.lower() in {".docm", ".xlsm", ".pptm"}:
        return "Office file with macros"
    if p.suffix.lower() in RISKY_EXT:
        return "program or script"
    try:
        if os.access(p, os.X_OK) and p.is_file() and not name.endswith((".pdf", ".txt")):
            return "executable file"
    except OSError:
        pass
    return None


def check_downloads(user_home: Path, state: dict) -> list[Alert]:
    d = user_home / "Downloads"
    if not d.is_dir():
        return []
    seen_before = state.get("downloads")
    current: dict[str, float] = {}
    alerts = []
    for p in d.iterdir():
        if not p.is_file() or p.name.endswith((".part", ".crdownload")):
            continue
        key = hashlib.sha256(str(p).encode()).hexdigest()[:24]  # names stay out of the state file
        current[key] = p.stat().st_mtime
        if seen_before is not None and key not in seen_before and (why := risky_reason(p)):
            alerts.append(Alert("warning", "download", "A risky file was downloaded", f"{p.name}: {why}", str(p)))
    state["downloads"] = current
    return alerts


# ---- mass changes / ransomware --------------------------------------------------------------
def _walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        dirnames[:] = [n for n in dirnames if n not in DEFAULT_DIRS and not hard_excluded(d / n)]
        for n in filenames:
            yield d / n


def check_mass_changes(folders: list[str], state: dict, now: float) -> list[Alert]:
    last = state.get("mass_last")
    state["mass_last"] = now
    if last is None or now - last > 600:  # first run or after sleep: just set the mark
        return []
    changed = 0
    ransom_names: list[Path] = []
    high_entropy: list[Path] = []
    for f in folders:
        root = Path(f)
        if not root.is_dir():
            continue
        for p in _walk(root):
            try:
                st = p.lstat()
            except OSError:
                continue
            if st.st_mtime <= last:
                continue
            changed += 1
            if p.suffix.lower() in RANSOM_EXT or RANSOM_NOTE.search(p.name):
                ransom_names.append(p)
            elif p.suffix.lower() in TEXT_EXT and len(high_entropy) < 20:
                try:
                    with open(p, "rb") as fh:
                        if entropy(fh.read(4096)) > ENTROPY_LIMIT:
                            high_entropy.append(p)
                except OSError:
                    pass
    alerts = []
    if ransom_names or len(high_entropy) >= 3 or changed > MASS_CHANGE_FILES:
        reasons = []
        if changed > MASS_CHANGE_FILES:
            reasons.append(f"{changed} files changed in {int(now - last)} s")
        if high_entropy:
            reasons.append(f"{len(high_entropy)} text files now look encrypted")
        if ransom_names:
            reasons.append(f"ransomware-like file names (e.g. {ransom_names[0].name})")
        severity = "high" if (ransom_names or len(high_entropy) >= 3) else "warning"
        example = (ransom_names or high_entropy)[:1]
        title = (
            "Many files are changing at once"
            if severity == "warning"
            else "Your files may be getting encrypted (ransomware-like activity)"
        )
        fingerprint = hashlib.sha256(f"mass|{int(now // 600)}".encode()).hexdigest()[:32]
        path = str(example[0]) if example else None
        alerts.append(Alert(severity, "mass_change", title, "; ".join(reasons), path, fingerprint=fingerprint))
    return alerts
