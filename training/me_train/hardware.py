"""Hardware detection (Phase 4 spec section 3): GPU/VRAM, RAM, CPU, disk.

Stdlib only, so both the backend (to mark which models I can run/train) and the
training environment use the same code. Only NVIDIA GPUs count for local training
(QLoRA needs CUDA); any machine can run a quantized model in Ollama if RAM allows.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

RUN_HEADROOM_GB = 2.0  # keep this much RAM free for the OS and the app when running a model


@dataclass
class Gpu:
    name: str
    vram_gb: float


@dataclass
class Hardware:
    gpus: list[Gpu] = field(default_factory=list)
    ram_gb: float = 0.0
    cpus: int = 1
    disk_free_gb: float = 0.0

    @property
    def best_vram_gb(self) -> float:
        return max((g.vram_gb for g in self.gpus), default=0.0)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["best_vram_gb"] = self.best_vram_gb
        return d


def _run(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


def parse_nvidia_smi(text: str) -> list[Gpu]:
    """Lines of `name, memory.total [MiB]` (csv, noheader, nounits)."""
    gpus = []
    for line in text.strip().splitlines():
        name, _, mem = line.rpartition(",")
        try:
            gpus.append(Gpu(name.strip(), round(int(mem.strip()) / 1024, 1)))
        except ValueError:
            continue
    return gpus


def parse_meminfo(text: str) -> float:
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            return round(int(line.split()[1]) / 1024 / 1024, 1)
    return 0.0


def detect(
    run: Callable[[list[str]], str | None] = _run,
    meminfo: Path = Path("/proc/meminfo"),
    disk_path: Path | None = None,
) -> Hardware:
    out = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    gpus = parse_nvidia_smi(out) if out else []
    try:
        ram = parse_meminfo(meminfo.read_text())
    except OSError:
        try:
            ram = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3, 1)
        except (ValueError, OSError, AttributeError):
            ram = 0.0
    p = disk_path or Path.home()
    while not p.exists() and p != p.parent:
        p = p.parent
    return Hardware(
        gpus=gpus, ram_gb=ram, cpus=os.cpu_count() or 1, disk_free_gb=round(shutil.disk_usage(p).free / 1e9, 1)
    )


def assess(model: dict, hw: Hardware) -> dict:
    """Can I run this model locally, and can I train it on my own GPU?"""
    need_run, need_train = float(model["ram_run_gb"]), float(model["vram_train_gb"])
    can_run = hw.ram_gb >= need_run + RUN_HEADROOM_GB or hw.best_vram_gb >= need_run
    can_train = hw.best_vram_gb >= need_train
    if can_train:
        train_reason = f"Your GPU has {hw.best_vram_gb:g} GB; training needs {need_train:g} GB."
    elif hw.gpus:
        train_reason = f"Needs {need_train:g} GB of GPU memory; yours has {hw.best_vram_gb:g} GB. Use a rented GPU."
    else:
        train_reason = "No NVIDIA GPU found. Use a rented GPU" + (" or a CPU trial." if model.get("cpu_trial") else ".")
    run_reason = (
        f"Needs about {need_run:g} GB of memory; you have {hw.ram_gb:g} GB."
        if not can_run
        else f"Runs in about {need_run:g} GB of memory."
    )
    return {
        "can_run": can_run,
        "can_train_local": can_train,
        "can_cpu_trial": bool(model.get("cpu_trial")),
        "run_reason": run_reason,
        "train_reason": train_reason,
    }


def recommend(models: list[dict], hw: Hardware, default_id: str) -> str:
    """The catalogue default if I can at least run it, else the biggest model I can run
    (not gated, not experimental: no extra account or risk needed)."""
    usable = [m for m in models if not (m.get("hidden") or m.get("experimental") or m.get("gated"))]
    by_id = {m["id"]: m for m in usable}
    if default_id in by_id and assess(by_id[default_id], hw)["can_run"]:
        return default_id
    runnable = [m for m in usable if assess(m, hw)["can_run"]]
    if not runnable:
        return min(usable, key=lambda m: m["params_b"])["id"]
    return max(runnable, key=lambda m: m["params_b"])["id"]
