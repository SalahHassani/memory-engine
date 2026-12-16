"""My Model (Phase 4): readiness now; training, evaluation and activation in later steps."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_session
from app.models_registry import readiness

router = APIRouter(prefix="/api/models", tags=["models"])


@router.get("/readiness")
def get_readiness(s=Depends(require_session)):
    return readiness.compute(s.store)


@router.get("/catalogue")
def get_catalogue(refresh: bool = False, s=Depends(require_session)):
    """Base models from training/models.yaml, marked by what this computer can run/train."""
    from app.models_registry import catalogue

    return catalogue.view(s.store, catalogue.hardware(refresh=refresh))
