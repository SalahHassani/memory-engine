"""The guard process: `python -m app.guard [--once]` (systemd user service, no root).

Every minute it runs the checks, writes new alerts into the sealed inbox (so the app can
read them after unlock) and shows a generic desktop notification. The first run only
records a baseline. It never opens the database and needs no passphrase."""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import time
from pathlib import Path

from app.guard import checks
from app.guard.config import load_config, load_state, save_state

log = logging.getLogger("memory_engine.guard")
INTERVAL = 60
NOTIFY_TEXT = "Memory Engine: security alert. Open the app to see what happened."


def run_once(home: Path, user_home: Path | None = None, now: float | None = None, notify: bool = True) -> list[dict]:
    from app.capture.inbox import write_guard_alert

    user_home = user_home or Path.home()
    now = time.time() if now is None else now
    cfg, state = load_config(home), load_state(home)
    alerts: list[checks.Alert] = []
    for fn in (
        lambda: checks.check_autostart(user_home, state),
        lambda: checks.check_ssh(user_home, state),
        lambda: checks.check_downloads(user_home, state),
        lambda: checks.check_mass_changes(cfg["folders"], state, now),
        lambda: checks.check_ports(state),
    ):
        try:
            alerts += fn()
        except Exception:  # noqa: BLE001 - one failing check must not stop the others
            log.exception("guard check failed")
    save_state(home, state)
    ignore = set(cfg["ignore"])
    sent = []
    for a in checks.group_alerts([a for a in alerts if a.fingerprint not in ignore]):
        try:
            write_guard_alert(home, {**a, "detected_at": now})
            sent.append(a)
        except Exception:  # noqa: BLE001 - e.g. app never unlocked yet (no inbox key)
            log.exception("could not store a guard alert")
    if sent and notify and shutil.which("notify-send"):
        urgency = "critical" if any(a["severity"] == "high" for a in sent) else "normal"
        subprocess.run(["notify-send", "-u", urgency, "-a", "Memory Engine", "Memory Engine", NOTIFY_TEXT], check=False)
    return sent


def main() -> None:
    from app.config import load_config as app_config

    ap = argparse.ArgumentParser(prog="memory-engine-guard")
    ap.add_argument("--once", action="store_true", help="run the checks once and exit")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s guard: %(message)s")
    home = app_config().home
    while True:
        sent = run_once(home)
        if sent:
            log.info("%d alert(s): %s", len(sent), json.dumps([a["check"] for a in sent]))
        if args.once:
            return
        time.sleep(INTERVAL)
