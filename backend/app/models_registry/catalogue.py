"""Base model catalogue (training/models.yaml) + hardware detection for the My Model page."""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

from app.models_registry import readiness

TRAINING_DIR = Path(os.environ.get("MEMORY_ENGINE_TRAINING_DIR", Path(__file__).resolve().parents[3] / "training"))
_HW_TTL_S = 60
_hw_cache: dict[str, Any] = {}


@lru_cache(maxsize=1)
def hardware_module() -> ModuleType:
    """training/me_train/hardware.py is stdlib-only and shared with the training env."""
    path = TRAINING_DIR / "me_train" / "hardware.py"
    spec = importlib.util.spec_from_file_location("me_train_hardware", path)
    if not spec or not spec.loader:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses need the module registered
    spec.loader.exec_module(mod)
    return mod


def load(path: Path | None = None) -> dict:
    data = yaml.safe_load((path or TRAINING_DIR / "models.yaml").read_text(encoding="utf-8"))
    ids = [m["id"] for m in data["models"]]
    if len(ids) != len(set(ids)) or data["default"] not in ids:
        raise ValueError("models.yaml: ids must be unique and the default must exist")
    for m in data["models"]:
        if m["template"] not in data["templates"]:
            raise ValueError(f"models.yaml: unknown template {m['template']!r} for {m['id']}")
    return data


def get_model(model_id: str, include_hidden: bool = False) -> dict | None:
    return next((m for m in load()["models"] if m["id"] == model_id and (include_hidden or not m.get("hidden"))), None)


def hardware(refresh: bool = False):
    now = time.monotonic()
    if refresh or not _hw_cache or now - _hw_cache["at"] > _HW_TTL_S:
        _hw_cache.update(hw=hardware_module().detect(), at=now)
    return _hw_cache["hw"]


def _estimate(train_tokens: int, params_b: float) -> dict:
    """Readiness constants are for an 8B model; time scales roughly with model size."""
    scale = max(params_b, 0.5) / 8.0
    out = {}
    for name, t in readiness.TARGETS.items():
        minutes = train_tokens / (t["tokens_per_s"] / scale) / 60 + t["overhead_min"]
        out[name] = {"minutes": max(1, round(minutes)), "cost_eur": round(minutes / 60 * t["eur_per_hour"], 2)}
    return out


def view(store, hw=None) -> dict:
    data = load()
    hw = hw or hardware()
    hwmod = hardware_module()
    tokens = readiness._estimate(readiness.training_rows(store))["train_tokens"]
    models = []
    for m in data["models"]:
        if m.get("hidden"):
            continue
        models.append({**m, **hwmod.assess(m, hw), "estimate": _estimate(tokens, float(m["params_b"]))})
    return {
        "hardware": hw.as_dict(),
        "default": data["default"],
        "recommended": hwmod.recommend(data["models"], hw, data["default"]),
        "models": models,
    }
