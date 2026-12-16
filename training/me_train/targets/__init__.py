"""Where training runs (Phase 4 spec section 4), all behind one interface."""

from __future__ import annotations

from me_train.targets.base import Target, TargetUnavailable
from me_train.targets.cpu import CpuTrialTarget
from me_train.targets.local import LocalGpuTarget

TARGETS: dict[str, type[Target]] = {"local": LocalGpuTarget, "cpu": CpuTrialTarget}


def get(name: str) -> Target:
    if name not in TARGETS:
        raise TargetUnavailable(f"Unknown target {name!r}")
    return TARGETS[name]()


__all__ = ["TARGETS", "Target", "TargetUnavailable", "get"]
