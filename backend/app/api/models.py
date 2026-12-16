"""My Model (Phase 4): readiness now; training, evaluation and activation in later steps."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_session
from app.models_registry import readiness

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("/readiness")
def get_readiness(s=Depends(require_session)):
    return readiness.compute(s.store)
