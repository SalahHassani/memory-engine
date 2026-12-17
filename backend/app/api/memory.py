from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.ai.prompts import TOPICS
from app.api.deps import require_session
from app.memory.facts import correction_example, normalize_relation, supersede_on_confirm

router = APIRouter(prefix="/api", tags=["memory"])
Sensitivity = Literal["normal", "private", "secret"]


class FactPatch(BaseModel):
    subject: str | None = Field(default=None, max_length=200)
    relation: str | None = Field(default=None, max_length=60)
    object: str | None = Field(default=None, max_length=500)
    topic: str | None = None
    sensitivity: Sensitivity | None = None
    status: Literal["suggested", "confirmed", "rejected", "outdated"] | None = None


class FactIn(BaseModel):
    subject: str = Field(default="me", min_length=1, max_length=200)
    relation: str = Field(min_length=1, max_length=60)
    object: str = Field(min_length=1, max_length=500)
    topic: str = "other"
    sensitivity: Sensitivity = "normal"


class StyleIn(BaseModel):
    notes: str = Field(default="", max_length=5000)
    never_use: list[str] = Field(default_factory=list, max_length=200)
    favorite_phrases_user: list[str] = Field(default_factory=list, max_length=200)


def _with_source(s, f: dict) -> dict:
    src = s.store.get_entry(f["source_entry_id"]) if f.get("source_entry_id") else None
    return {
        **f,
        "source": {"id": src["id"], "created_at": src["created_at"], "text": src["text"][:500]} if src else None,
    }


@router.get("/facts")
def list_facts(status: str | None = None, include_rejected: bool = False, s=Depends(require_session)):
    return [_with_source(s, f) for f in s.store.list_facts(status, include_rejected)]


@router.post("/facts")
def add_fact(body: FactIn, s=Depends(require_session)):
    topic = body.topic if body.topic in TOPICS else "other"
    f = s.store.add_fact(
        body.subject.strip(),
        normalize_relation(body.relation),
        body.object.strip(),
        topic=topic,
        confidence=1.0,
        status="confirmed",
        sensitivity=body.sensitivity,
        actor="user",
    )
    supersede_on_confirm(s.store, f)
    s.retriever.index_fact(f)
    return f


@router.patch("/facts/{fid}")
def patch_fact(fid: int, body: FactPatch, s=Depends(require_session)):
    old = s.store.get_fact(fid)
    if not old:
        raise HTTPException(404)
    fields = body.model_dump(exclude_none=True)
    if "relation" in fields:
        fields["relation"] = normalize_relation(fields["relation"])
    if "topic" in fields and fields["topic"] not in TOPICS:
        fields["topic"] = "other"
    edited_content = {"subject", "relation", "object"} & set(fields)
    if edited_content:
        # A user correction is a confirmation of the corrected version.
        fields.setdefault("status", "confirmed")
        fields["confidence"] = 1.0
    f = s.store.update_fact(fid, note="edited by user" if edited_content else None, **fields)
    if edited_content:
        correction_example(s.store, old, f, s.store.get_settings().get("language", "en"))
    if f["status"] == "confirmed":
        supersede_on_confirm(s.store, f)
    s.retriever.index_fact(f)
    return f


@router.post("/facts/{fid}/confirm")
def confirm(fid: int, s=Depends(require_session)):
    if not s.store.get_fact(fid):
        raise HTTPException(404)
    f = s.store.update_fact(fid, status="confirmed", confidence=max(0.9, s.store.get_fact(fid)["confidence"]))
    outdated = supersede_on_confirm(s.store, f)
    return {**f, "outdated": outdated}


@router.post("/facts/{fid}/reject")
def reject(fid: int, s=Depends(require_session)):
    if not s.store.get_fact(fid):
        raise HTTPException(404)
    return s.store.update_fact(fid, status="rejected")


@router.delete("/facts/{fid}")
def delete_fact(fid: int, s=Depends(require_session)):
    if not s.store.get_fact(fid):
        raise HTTPException(404)
    s.store.delete_fact(fid)
    return {"deleted": fid}


@router.get("/facts/{fid}/history")
def history(fid: int, s=Depends(require_session)):
    return s.store.fact_history(fid)


@router.get("/style")
def get_style(s=Depends(require_session)):
    return s.store.latest_style()


@router.put("/style")
def put_style(body: StyleIn, s=Depends(require_session)):
    cur = s.store.latest_style() or {}
    cur.update(body.model_dump())
    s.store.save_style(cur, edited_by_user=True)
    return s.store.latest_style()


class FactMergeIn(BaseModel):
    keep_id: int
    remove_id: int


class FactUnmergeIn(FactMergeIn):
    keep_status: Literal["suggested", "confirmed"]
    remove_status: Literal["suggested", "confirmed"]


@router.get("/facts-duplicates")
def fact_duplicates(s=Depends(require_session)):
    from app.memory import fact_merge

    return {"pairs": fact_merge.duplicates(s.store)}


@router.post("/facts-merge")
def facts_merge(body: FactMergeIn, s=Depends(require_session)):
    from app.memory import fact_merge

    try:
        return fact_merge.merge(s.store, body.keep_id, body.remove_id)
    except LookupError as exc:
        raise HTTPException(404) from exc


@router.post("/facts-merge/undo")
def facts_unmerge(body: FactUnmergeIn, s=Depends(require_session)):
    from app.memory import fact_merge

    return fact_merge.undo(s.store, body.keep_id, body.remove_id, body.keep_status, body.remove_status)
