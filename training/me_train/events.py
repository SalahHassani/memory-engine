"""Progress events: one JSON object per line on stdout, read by the app.

    {"event": "status", "message": "..."}
    {"event": "progress", "step": 12, "max_steps": 300, "loss": 1.8, "eval_loss": null, "epoch": 0.4, "eta_s": 540}
    {"event": "done", "adapter_dir": "...", "metrics": {...}}
    {"event": "error", "message": "..."}

Events carry numbers and short messages only, never training text.
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO


def emit(event: str, stream: TextIO | None = None, **fields: Any) -> None:
    out = stream or sys.stdout
    out.write(json.dumps({"event": event, **fields}) + "\n")
    out.flush()
