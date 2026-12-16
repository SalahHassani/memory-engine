"""Training configuration: defaults from train_config.yaml + bounded "advanced" overrides.

Also the one place that switches telemetry and Hub uploads off (spec section 9): no
Weights & Biases, no Hugging Face telemetry, never `push_to_hub`. Self-contained.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "train_config.yaml"

# Set in the training process before any ML library is imported.
NO_TELEMETRY_ENV = {
    "WANDB_DISABLED": "true",
    "WANDB_MODE": "disabled",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
    "DO_NOT_TRACK": "1",
    "DISABLE_MLFLOW_INTEGRATION": "TRUE",
    "TRANSFORMERS_NO_ADVISORY_WARNINGS": "1",
    "TOKENIZERS_PARALLELISM": "false",
    "UNSLOTH_DISABLE_STATISTICS": "1",
}
# Never allowed in a config, whatever the overrides say.
FORBIDDEN = {"push_to_hub", "hub_model_id", "hub_token", "hub_strategy", "report_to", "wandb", "mlflow"}


class ConfigError(ValueError):
    pass


def apply_no_telemetry(env: dict[str, str] | None = None) -> dict[str, str]:
    target = os.environ if env is None else env
    target.update(NO_TELEMETRY_ENV)
    return dict(target)


def load(path: Path | None = None, text: str | None = None) -> dict:
    cfg = yaml.safe_load(text if text is not None else (path or DEFAULT_PATH).read_text(encoding="utf-8"))
    _reject_forbidden(cfg)
    return cfg


def _reject_forbidden(obj: Any, where: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k) in FORBIDDEN:
                raise ConfigError(f"'{where}{k}' is not allowed: training never reports or uploads anywhere")
            _reject_forbidden(v, f"{where}{k}.")


def with_overrides(cfg: dict, overrides: dict[str, float | int] | None) -> dict:
    """Apply "advanced panel" edits. Only keys listed under `editable`, within bounds."""
    out = copy.deepcopy(cfg)
    for dotted, value in (overrides or {}).items():
        if dotted not in cfg.get("editable", {}):
            raise ConfigError(f"'{dotted}' cannot be changed")
        lo, hi = cfg["editable"][dotted]
        if not isinstance(value, int | float) or isinstance(value, bool) or not lo <= value <= hi:
            raise ConfigError(f"'{dotted}' must be between {lo} and {hi}")
        section, key = dotted.split(".", 1)
        out[section][key] = type(cfg[section][key])(value)
    return out


def for_cpu_trial(cfg: dict) -> dict:
    out = copy.deepcopy(cfg)
    for k, v in cfg["cpu_trial"].items():
        out["train"][k] = v
    out["train"]["load_in_4bit"] = False
    return out


def sft_kwargs(cfg: dict, output_dir: str, *, has_eval: bool, cpu: bool = False) -> dict:
    """Arguments for trl.SFTConfig. Telemetry and Hub upload are always off."""
    t = cfg["train"]
    kw: dict[str, Any] = {
        "output_dir": output_dir,
        "learning_rate": float(t["learning_rate"]),
        "num_train_epochs": float(t["epochs"]),
        "max_length": int(t["max_seq_length"]),
        "per_device_train_batch_size": int(t["batch_size"]),
        "per_device_eval_batch_size": int(t["batch_size"]),
        "gradient_accumulation_steps": int(t["gradient_accumulation"]),
        "warmup_ratio": float(t["warmup_ratio"]),
        "weight_decay": float(t["weight_decay"]),
        "seed": int(t["seed"]),
        "data_seed": int(t["seed"]),
        "assistant_only_loss": bool(t["assistant_only_loss"]),
        "logging_steps": 1,
        "save_strategy": "steps",
        "save_steps": int(t["eval_every_steps"]),
        "save_total_limit": int(t["save_total_limit"]),
        "packing": False,
        "report_to": "none",
        "push_to_hub": False,
        "hub_model_id": None,
        "disable_tqdm": True,
        "use_cpu": cpu,
        "bf16": False,
        "fp16": False,
    }
    if "max_steps" in t:
        kw["max_steps"] = int(t["max_steps"])
    if has_eval:
        kw.update(
            eval_strategy="steps",
            eval_steps=int(t["eval_every_steps"]),
            load_best_model_at_end=True,
            metric_for_best_model="eval_loss",
            greater_is_better=False,
        )
    return kw
