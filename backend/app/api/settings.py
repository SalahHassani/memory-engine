from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import COOKIE, get_state, require_session
from app.security import secrets_store
from app.security.backup import create_backup, restore_backup
from app.security.redaction import CATEGORIES
from app.security.wipe import secure_delete_tree

router = APIRouter(prefix="/api/settings", tags=["settings"])
DELETE_PHRASE = "DELETE EVERYTHING"
TERMS_NOTE = (
    "Anthropic's terms restrict using Claude outputs to train other AI models. "
    "Read anthropic.com/legal before choosing this."
)


class AvatarIn(BaseModel):
    name: str = Field(default="Doppel", min_length=1, max_length=40)
    color: str = Field(default="#7c9cff", pattern="^#[0-9a-fA-F]{6}$")
    accent: str = Field(default="#ffb4a2", pattern="^#[0-9a-fA-F]{6}$")
    shape: Literal["blob", "round", "tall"] = "blob"


class SettingsPatch(BaseModel):
    language: Literal["en", "de"] | None = None
    spending_cap_eur: float | None = Field(default=None, ge=0, le=100)
    autolock_minutes: int | None = Field(default=None, ge=1, le=24 * 60)
    example_generator: Literal["claude", "local", "off"] | None = None
    redaction_allowed: list[str] | None = None
    voice_replies: bool | None = None
    avatar: AvatarIn | None = None
    large_text: bool | None = None
    user_name: str | None = Field(default=None, max_length=100)
    extract_on_save: bool | None = None
    ollama_model: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[\w.:/-]+$")
    claude_generator_opt_in: bool | None = None


class ApiKeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=500)


class PassIn(BaseModel):
    passphrase: str = Field(min_length=1, max_length=1024)


class DeleteIn(BaseModel):
    confirm: str


def _view(s, state) -> dict:
    return {
        **s.store.get_settings(),
        "has_api_key": bool(state.api_key()),
        "spent_today_eur": round(s.store.spend_today_eur(), 4),
        "models": {
            "chat": s.config.chat_model,
            "extraction": s.config.extraction_model,
            "embedding": state.embedder.name,
            "whisper": s.config.whisper_model,
        },
        "semantic_search": getattr(state.embedder, "semantic", False),
        "transcription_available": getattr(state.transcriber, "available", lambda: False)(),
        "redaction_categories": list(CATEGORIES),
        "terms_note": TERMS_NOTE,
        "data_dir": str(s.config.home),
    }


@router.get("")
def get_settings(s=Depends(require_session), state=Depends(get_state)):
    return _view(s, state)


@router.patch("")
def patch_settings(body: SettingsPatch, s=Depends(require_session), state=Depends(get_state)):
    changes = body.model_dump(exclude_none=True)
    if changes.get("example_generator") == "claude":
        opted_in = changes.get("claude_generator_opt_in", s.store.get_settings().get("claude_generator_opt_in"))
        if not opted_in:
            raise HTTPException(400, "Tick the opt-in box first: " + TERMS_NOTE)
    if changes.get("claude_generator_opt_in") is False and "example_generator" not in changes:
        if s.store.get_settings().get("example_generator") == "claude":
            changes["example_generator"] = "off"  # withdrawing consent stops Claude generation
    if "redaction_allowed" in changes:
        changes["redaction_allowed"] = [c for c in changes["redaction_allowed"] if c in CATEGORIES]
    if changes:
        s.store.set_settings(changes)
    return _view(s, state)


@router.get("/generator")
def generator_status(s=Depends(require_session)):
    """Which generator is chosen and whether it can run (Ollama installed, model pulled)."""
    st = s.store.get_settings()
    return {
        "example_generator": st["example_generator"],
        "ollama_model": st["ollama_model"],
        "claude_generator_opt_in": st["claude_generator_opt_in"],
        "ollama": s.local_ai.status(st["ollama_model"]),
        "terms_note": TERMS_NOTE,
    }


@router.put("/api-key")
def set_key(body: ApiKeyIn, s=Depends(require_session), state=Depends(get_state)):
    try:
        secrets_store.set_api_key(state.config.keyring_service, body.api_key)
    except secrets_store.KeyringUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    s.store.audit("api_key.set")
    return {"has_api_key": True}


@router.delete("/api-key")
def delete_key(s=Depends(require_session), state=Depends(get_state)):
    secrets_store.delete_api_key(state.config.keyring_service)
    s.store.audit("api_key.delete")
    return {"has_api_key": False}


@router.get("/ai-log")
def ai_log(limit: int = 100, s=Depends(require_session)):
    rows = s.store.q("SELECT * FROM ai_request_log ORDER BY id DESC LIMIT ?", (min(limit, 500),))
    for r in rows:
        r["redacted_payload"] = json.loads(r["redacted_payload"])
        r["redaction_counts"] = json.loads(r["redaction_counts"] or "{}")
    return rows


@router.get("/audit-log")
def audit_log(limit: int = 200, s=Depends(require_session)):
    return s.store.q("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (min(limit, 1000),))


@router.post("/export")
def export(body: PassIn, s=Depends(require_session), state=Depends(get_state)):
    if not state.verify_passphrase(body.passphrase):
        raise HTTPException(401, "Wrong passphrase.")
    with s.store.lock:
        blob = create_backup(state.config, body.passphrase, s.store.conn, state.kdf_overrides)
    s.store.audit("backup.export", details={"bytes": len(blob)})
    from app.db.store import today_local

    return Response(
        blob,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="memory-engine-{today_local()}.mebackup"'},
    )


@router.post("/import")
async def import_backup(
    response: Response,
    passphrase: str = Form(...),
    file: UploadFile = File(...),
    s=Depends(require_session),
    state=Depends(get_state),
):
    blob = await file.read()
    state.lock()
    try:
        previous = restore_backup(state.config, passphrase, blob)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    response.delete_cookie(COOKIE, path="/")
    return {
        "restored": True,
        "previous_data_kept_at": str(previous) if previous else None,
        "next": "Unlock with the passphrase of the backup.",
    }


@router.post("/delete-everything")
def delete_everything(body: DeleteIn, response: Response, s=Depends(require_session), state=Depends(get_state)):
    if body.confirm.strip() != DELETE_PHRASE:
        raise HTTPException(400, f'Type "{DELETE_PHRASE}" to confirm.')
    home = state.config.home
    state.lock()
    secure_delete_tree(home)
    secrets_store.delete_api_key(state.config.keyring_service)
    response.delete_cookie(COOKIE, path="/")
    return {"deleted": True}
