"""Held-out eval set (Phase 2 spec section 6): 10% of approved examples get split 'eval'
and are never used for training. An example that is 'eval' stays 'eval' for good, even if
it's edited, reset or rejected later, so it can't leak into training afterwards."""

from __future__ import annotations

import random

EVAL_SHARE = 0.10


def target(approved: int) -> int:
    return int(approved * EVAL_SHARE + 0.5)


def counts(store) -> tuple[int, int]:
    r = store.one(
        "SELECT COUNT(*) n, COALESCE(SUM(split='eval'), 0) e FROM training_examples WHERE status='approved'"
    ) or {"n": 0, "e": 0}
    return int(r["n"]), int(r["e"])


def assign_on_approve(store, tid: int) -> str:
    """Called right after an example is approved: keep the eval share at 10%."""
    row = store.one("SELECT split FROM training_examples WHERE id=?", (tid,))
    if not row or row["split"] == "eval":
        return row["split"] if row else "train"
    approved, evals = counts(store)
    if evals < target(approved):
        store.x("UPDATE training_examples SET split='eval' WHERE id=?", (tid,))
        return "eval"
    return "train"


def ensure_share(store, rng: random.Random | None = None) -> int:
    """Top up the eval set from approved train examples (e.g. examples approved before the
    eval set existed). Never moves anything from eval back to train. Returns how many moved."""
    approved, evals = counts(store)
    missing = target(approved) - evals
    if missing <= 0:
        return 0
    ids = [r["id"] for r in store.q("SELECT id FROM training_examples WHERE status='approved' AND split='train'")]
    picked = (rng or random.SystemRandom()).sample(ids, min(missing, len(ids)))
    for tid in picked:
        store.x("UPDATE training_examples SET split='eval' WHERE id=?", (tid,))
    return len(picked)
