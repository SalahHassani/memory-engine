"""Idle unloading of heavy local models (Phase 5 step 0).

Whisper, the embedding model, Piper voices and Silero VAD load on first use. Each one
records when it was last used; `unload_idle` drops any that sat unused longer than the
`model_idle_minutes` setting, so the app gives RAM back while you're not talking to it.
The next use simply loads the model again."""

from __future__ import annotations

import gc
import time
from pathlib import Path
from typing import Any


class IdleModel:
    """Mixin: call `_touch()` on every use; implement `_drop()` to release the model."""

    _last_used: float = 0.0

    def _touch(self) -> None:
        self._last_used = time.monotonic()

    def loaded(self) -> bool:  # pragma: no cover - overridden
        return False

    def _drop(self) -> None:  # pragma: no cover - overridden
        pass

    def unload_if_idle(self, idle_seconds: float, now: float | None = None) -> bool:
        if idle_seconds <= 0 or not self.loaded():
            return False
        now = time.monotonic() if now is None else now
        if now - self._last_used < idle_seconds:
            return False
        lock = getattr(self, "_lock", None)
        if lock is not None and not lock.acquire(blocking=False):
            return False  # in use right now
        try:
            self._drop()
        finally:
            if lock is not None:
                lock.release()
        return True


def unload_idle(models: list[Any], idle_minutes: float, now: float | None = None) -> list[str]:
    """Unload every idle model; returns the class names that were unloaded."""
    done = [type(m).__name__ for m in models if isinstance(m, IdleModel) and m.unload_if_idle(idle_minutes * 60, now)]
    if done:
        gc.collect()
    return done


# ---- Phase 6 step 7: battery mode ------------------------------------------------------
POWER = Path("/sys/class/power_supply")
_battery_cache: tuple[float, bool] | None = None


def on_battery(power_dir: Path = POWER, now: float | None = None) -> bool:
    """True when running on battery (no mains power online). Desktops and unknown: False."""
    global _battery_cache
    now = time.monotonic() if now is None else now
    if power_dir == POWER and _battery_cache and now - _battery_cache[0] < 30:
        return _battery_cache[1]
    result = False
    try:
        supplies = [p for p in power_dir.iterdir() if (p / "type").exists()]
        kinds = {p: (p / "type").read_text().strip() for p in supplies}
        mains = [p for p, k in kinds.items() if k == "Mains"]
        batteries = [p for p, k in kinds.items() if k == "Battery"]
        if batteries:
            if mains:
                result = not any((p / "online").read_text().strip() == "1" for p in mains)
            else:
                result = any((p / "status").read_text().strip() == "Discharging" for p in batteries)
    except OSError:
        result = False
    if power_dir == POWER:
        _battery_cache = (now, result)
    return result
