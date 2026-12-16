"""My Model (Phase 4): readiness now; training, evaluation and activation in later steps."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import get_state, require_session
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


class TrainIn(BaseModel):
    base_model: str = Field(min_length=1, max_length=60)
    target: str = Field(pattern="^(local|cpu|rented)$")
    accept_license: bool = False
    overrides: dict[str, float] | None = None


def _training_call(fn, *args, **kw):
    from app.models_registry.training import TrainingError

    try:
        return fn(*args, **kw)
    except TrainingError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/train")
def train(body: TrainIn, s=Depends(require_session), state=Depends(get_state)):
    from app.models_registry import training

    return _training_call(
        training.start,
        s.store,
        state.config.home,
        base_model=body.base_model,
        target=body.target,
        accept_license=body.accept_license,
        overrides=body.overrides,
    )


@router.get("/runs")
def runs(s=Depends(require_session), state=Depends(get_state)):
    from app.models_registry import training

    return {"runs": training.list_runs(s.store, state.config.home), "environment": training.python_info()}


@router.get("/runs/{run_id}")
def run(run_id: int, s=Depends(require_session), state=Depends(get_state)):
    from app.models_registry import training

    r = training.get(s.store, state.config.home, run_id)
    if not r:
        raise HTTPException(404, "No such run.")
    return r


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: int, s=Depends(require_session), state=Depends(get_state)):
    from app.models_registry import training

    return _training_call(training.cancel, s.store, state.config.home, run_id)


@router.post("/runs/{run_id}/resume")
def resume(run_id: int, s=Depends(require_session), state=Depends(get_state)):
    from app.models_registry import training

    return _training_call(training.resume, s.store, state.config.home, run_id)
