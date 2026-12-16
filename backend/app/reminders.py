"""Local reminders (Phase 3 spec section 5). No cloud push, no email.

The schedule lives in a small plain file, ~/.memory-engine/reminders.json, outside the
encrypted database, so the optional autostart helper can remind the user while the
backend is still LOCKED. The file holds only times, quiet days and the UI language:
nothing private. Notification texts are fixed and never contain private content.

Both the open browser tab (via /api/reminders/due) and the helper
(`python -m app.reminders notify`, run by a systemd user timer) use the same "fired
today" state file, so a reminder never shows twice, and never more than 2 a day.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

MAX_PER_DAY = 2
WINDOW = timedelta(hours=2)  # a missed reminder still shows up to 2 h late, never later
DEFAULTS: dict = {
    "enabled": False,
    "morning": "08:00",
    "evening": "20:00",
    "weekly": "18:00",  # Sundays; replaces the evening reminder that day
    "quiet_days": [],  # 0 = Monday ... 6 = Sunday
    "language": "en",
}
TEXT = {
    "en": {
        "morning": "Time for your morning check-in",
        "evening": "Time for your evening reflection",
        "weekly": "Time for your weekly review",
    },
    "de": {
        "morning": "Zeit für deinen Morgen-Check-in",
        "evening": "Zeit für deine Abendreflexion",
        "weekly": "Zeit für deinen Wochenrückblick",
    },
}
# The open, unlocked app may add which 2-minute activity helps the weakest life area most.
# It names only the activity, never the area or anything I wrote (notifications can be
# seen by others).
TIP = {
    "en": {"tip": "Today's tip: {activity} (2 minutes).", "practice": "Writing Practice",
           "interview": "a few interview questions", "cards": "opinion cards", "life_story": "a Life Story question"},
    "de": {"tip": "Tipp für heute: {activity} (2 Minuten).", "practice": "eine Schreibübung",
           "interview": "ein paar Interviewfragen", "cards": "Meinungskarten",
           "life_story": "eine Frage zur Lebensgeschichte"},
}  # fmt: skip
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _home(home: Path | None = None) -> Path:
    return home or Path(os.environ.get("MEMORY_ENGINE_HOME", Path.home() / ".memory-engine"))


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, path)


def load(home: Path | None = None) -> dict:
    return {**DEFAULTS, **{k: v for k, v in _read(_home(home) / "reminders.json").items() if k in DEFAULTS}}


def validate(cfg: dict) -> dict:
    out = {**DEFAULTS, **{k: v for k, v in cfg.items() if k in DEFAULTS}}
    for k in ("morning", "evening", "weekly"):
        if out[k] is not None and not _TIME.match(str(out[k])):
            raise ValueError(f"{k}: use HH:MM")
    out["quiet_days"] = sorted({int(d) for d in out["quiet_days"] if 0 <= int(d) <= 6})
    out["enabled"] = bool(out["enabled"])
    out["language"] = out["language"] if out["language"] in TEXT else "en"
    return out


def save(cfg: dict, home: Path | None = None) -> dict:
    cfg = validate(cfg)
    _write(_home(home) / "reminders.json", cfg)
    return cfg


def slots_for(cfg: dict, day: datetime) -> list[tuple[str, str]]:
    if not cfg["enabled"] or day.weekday() in cfg["quiet_days"]:
        return []
    out = [("morning", cfg["morning"])]
    if day.weekday() == 6 and cfg.get("weekly"):
        out.append(("weekly", cfg["weekly"]))
    else:
        out.append(("evening", cfg["evening"]))
    return [(k, t) for k, t in out if t]


def due(cfg: dict, state: dict, now: datetime) -> str | None:
    """The reminder to show now, or None. Never more than MAX_PER_DAY a day."""
    today = now.date().isoformat()
    fired = state.get(today, []) if isinstance(state.get(today), list) else []
    if len(fired) >= MAX_PER_DAY:
        return None
    for slot, hhmm in slots_for(cfg, now):
        h, m = map(int, hhmm.split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if slot not in fired and at <= now < at + WINDOW:
            return slot
    return None


def take_due(home: Path | None = None, now: datetime | None = None) -> dict | None:
    """Return {slot, text} for a due reminder and mark it fired (shared by browser and helper)."""
    home = _home(home)
    now = now or datetime.now()
    cfg = load(home)
    state_path = home / "reminders-state.json"
    state = _read(state_path)
    slot = due(cfg, state, now)
    if not slot:
        return None
    today = now.date().isoformat()
    _write(state_path, {today: [*state.get(today, []), slot]})  # only today's entries are kept
    return {"slot": slot, "text": TEXT[cfg["language"]][slot]}


def main(argv: list[str]) -> int:
    if argv[1:2] != ["notify"]:
        print("usage: python -m app.reminders notify", file=sys.stderr)
        return 2
    r = take_due()
    if r and shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "Memory Engine", "Memory Engine", r["text"]], check=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
