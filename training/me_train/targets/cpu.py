"""C. CPU trial: tiny models only, few steps. For testing the pipeline; quality will be low."""

from __future__ import annotations

from me_train import config as cfgmod
from me_train.targets.base import Target


class CpuTrialTarget(Target):
    name = "cpu"
    label = "CPU trial (for testing the pipeline, quality will be low)"

    def check(self, model: dict, hw) -> str | None:
        if not model.get("cpu_trial"):
            return f"{model['name']} is too big for a CPU trial. Pick a tiny model (Qwen3 0.6B or 1.7B)."
        return None

    def prepare_config(self, cfg: dict) -> dict:
        return cfgmod.for_cpu_trial(cfg)
