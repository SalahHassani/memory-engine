"""A. Local NVIDIA GPU: best privacy, nothing leaves the computer."""

from __future__ import annotations

from me_train.targets.base import Target


class LocalGpuTarget(Target):
    name = "local"
    label = "Your GPU (nothing leaves this computer)"

    def check(self, model: dict, hw) -> str | None:
        if not hw.gpus:
            return "No NVIDIA GPU found on this computer."
        need = float(model["vram_train_gb"])
        if hw.best_vram_gb < need:
            return f"{model['name']} needs {need:g} GB of GPU memory to train; yours has {hw.best_vram_gb:g} GB."
        return None
