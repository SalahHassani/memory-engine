from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import get_state, require_session
from app.dataset import review
from app.dataset.generator import GeneratorOff, get_backend, pending_sources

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


class EditIn(BaseModel):
    question: str | None = Field(default=None, max_length=4000)
    answer: str | None = Field(default=None, max_length=10000)
    approve: bool = True


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class BatchIn(BaseModel):
    source_entry_id: int
    min_quality: float = Field(default=0.85, ge=0.85, le=1.0)


@router.get("/examples")
def list_examples(
    status: str | None = None,
    type: str | None = None,
    topic: str | None = None,
    language: str | None = None,
    generator: str | None = None,
    source_entry_id: int | None = None,
    min_quality: float | None = None,
    max_quality: float | None = None,
    day_from: str | None = None,
    day_to: str | None = None,
    limit: int = 100,
    offset: int = 0,
    origin_quality: str | None = None,
    order: str = "source",
    s=Depends(require_session),
):
    filters = {"status": status, "type": type, "topic": topic, "language": language, "generator": generator,
               "source_entry_id": source_entry_id, "origin_quality": origin_quality}  # fmt: skip
    return review.query(s.store, filters=filters, min_quality=min_quality, max_quality=max_quality,
                        day_from=day_from, day_to=day_to, limit=limit, offset=offset, order=order)  # fmt: skip


@router.get("/stats")
def stats(s=Depends(require_session)):
    return review.stats(s.store)


def _act(fn, *args):
    try:
        return fn(*args)
    except LookupError as exc:
        raise HTTPException(404, "No such example") from exc
    except review.ReviewError as exc:
        raise HTTPException(409, {"message": str(exc), "findings": exc.findings}) from exc


@router.post("/examples/{tid}/approve")
def approve(tid: int, s=Depends(require_session)):
    return _act(review.approve, s.store, tid)


@router.post("/examples/{tid}/reject")
def reject(tid: int, body: RejectIn | None = None, s=Depends(require_session)):
    return _act(review.reject, s.store, tid, body.reason if body else None)


@router.post("/examples/{tid}/reset")
def reset(tid: int, s=Depends(require_session)):
    return _act(review.reset, s.store, tid)


@router.patch("/examples/{tid}")
def edit(tid: int, body: EditIn, s=Depends(require_session)):
    return _act(review.edit, s.store, s.retriever.embedder, tid, body.question, body.answer, body.approve)


@router.delete("/examples/{tid}")
def delete(tid: int, s=Depends(require_session)):
    _act(review.delete, s.store, tid)
    return {"deleted": tid}


@router.post("/batch-approve")
def batch_approve(body: BatchIn, s=Depends(require_session)):
    return review.batch_approve(s.store, body.source_entry_id, body.min_quality)


# ---- snapshots and export (Phase 2 step 8) ---------------------------------------
class FreezeIn(BaseModel):
    note: str | None = Field(default=None, max_length=200)


class ExportIn(BaseModel):
    encrypted: bool = True
    passphrase: str | None = Field(default=None, max_length=1024)
    confirm_plain: bool = False


@router.get("/snapshots")
def list_snapshots(s=Depends(require_session)):
    from app.dataset import snapshot

    return snapshot.list_snapshots(s.store)


@router.post("/snapshots")
def freeze(body: FreezeIn, s=Depends(require_session)):
    from app.dataset import snapshot

    try:
        return snapshot.freeze(s.store, body.note)
    except snapshot.ExportError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/snapshots/{sid}/export")
def export_snapshot(sid: int, body: ExportIn, s=Depends(require_session), state=Depends(get_state)):
    from app.dataset import snapshot

    if not snapshot.get(s.store, sid):
        raise HTTPException(404)
    if body.encrypted:
        if not body.passphrase or not state.verify_passphrase(body.passphrase):
            raise HTTPException(401, "Wrong passphrase.")
    elif not body.confirm_plain:
        raise HTTPException(409, "Plain export needs your confirmation: " + snapshot.PLAIN_WARNING)
    try:
        return snapshot.export(
            s.store, state.config, sid,
            passphrase=body.passphrase if body.encrypted else None,
            plain_confirmed=body.confirm_plain, kdf_overrides=state.kdf_overrides,
        )  # fmt: skip
    except snapshot.ExportError as exc:
        raise HTTPException(409, str(exc)) from exc
