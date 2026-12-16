from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_session

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("")
def list_jobs(limit: int = 50, kind: str | None = None, s=Depends(require_session)):
    return {"pending": s.jobs.pending_count(), "jobs": s.jobs.list(min(limit, 200), kind)}


@router.get("/{job_id}")
def get_job(job_id: int, s=Depends(require_session)):
    job = s.jobs.get(job_id)
    if not job:
        raise HTTPException(404)
    return job


@router.post("/{job_id}/cancel")
def cancel_job(job_id: int, s=Depends(require_session)):
    job = s.jobs.cancel(job_id)
    if not job:
        raise HTTPException(404)
    return job
