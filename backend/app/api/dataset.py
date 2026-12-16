from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_session
from app.dataset.generator import GeneratorOff, get_backend, pending_sources
from app.db.store import example_view

router = APIRouter(prefix="/api/dataset", tags=["dataset"])


@router.post("/generate")
def generate_now(s=Depends(require_session)):
    """On-demand generation: queue a background job for all new sources."""
    try:
        backend = get_backend(s)
    except GeneratorOff as exc:
        raise HTTPException(409, str(exc)) from exc
    job_id = s.jobs.enqueue("generate", {"limit": 200}, dedupe=True)
    return {"job_id": job_id, "generator": backend.name, "sources_waiting": len(pending_sources(s.store, 1000))}


@router.get("/examples")
def list_examples(status: str | None = None, limit: int = 100, s=Depends(require_session)):
    sql = "SELECT * FROM training_examples"
    params: list[object] = []
    if status in ("pending", "approved", "rejected"):
        sql += " WHERE status=?"
        params.append(status)
    params.append(min(limit, 500))
    return [example_view(r) for r in s.store.q(sql + " ORDER BY id DESC LIMIT ?", params)]
