from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import COOKIE, get_state, set_session_cookie
from app.daily.style import empty_style
from app.security import secrets_store
from app.security.session import AlreadyInitialized, AppState, NotInitialized
from app.security.sqlcipher import WrongKeyError

router = APIRouter(prefix="/api/auth", tags=["auth"])
MIN_PASSPHRASE = 10


class SetupIn(BaseModel):
    passphrase: str = Field(min_length=MIN_PASSPHRASE, max_length=1024)
    language: str = Field(default="en", pattern="^(en|de)$")
    api_key: str | None = Field(default=None, max_length=500)
    user_name: str = Field(default="", max_length=100)


class UnlockIn(BaseModel):
    passphrase: str = Field(min_length=1, max_length=1024)


class RecoverIn(BaseModel):
    code: str = Field(min_length=10, max_length=100)
    new_passphrase: str = Field(min_length=MIN_PASSPHRASE, max_length=1024)


def _session_payload(state: AppState, s) -> dict:
    return {"unlocked": True, "csrf": s.csrf, "settings": s.store.get_settings(), "has_api_key": bool(state.api_key())}


@router.get("/status")
def status(request: Request, state: AppState = Depends(get_state)):
    s = state.check_token(request.cookies.get(COOKIE))
    out = {"initialized": state.initialized, "unlocked": bool(s), "recovery_available": state.has_recovery()}
    if s:
        out.update(_session_payload(state, s))
    return out


@router.post("/setup")
def setup(body: SetupIn, response: Response, state: AppState = Depends(get_state)):
    try:
        s = state.setup(body.passphrase)
    except AlreadyInitialized:
        raise HTTPException(409, "Already set up. Unlock instead.") from None
    s.store.set_settings({"language": body.language, "user_name": body.user_name.strip()})
    s.store.save_style(empty_style())
    key_error = None
    if body.api_key and body.api_key.strip():
        try:
            secrets_store.set_api_key(state.config.keyring_service, body.api_key)
        except secrets_store.KeyringUnavailable as exc:
            key_error = str(exc)
    set_session_cookie(response, s.token)
    return {**_session_payload(state, s), "api_key_error": key_error}


@router.post("/unlock")
def unlock(body: UnlockIn, response: Response, state: AppState = Depends(get_state)):
    try:
        s = state.unlock(body.passphrase)
    except NotInitialized:
        raise HTTPException(409, "Not set up yet.") from None
    except WrongKeyError:
        raise HTTPException(401, "Wrong passphrase.") from None
    set_session_cookie(response, s.token)
    return _session_payload(state, s)


@router.post("/recover")
def recover(body: RecoverIn, response: Response, state: AppState = Depends(get_state)):
    """Forgot the passphrase: the recovery code unlocks and sets a new passphrase."""
    try:
        s = state.recover(body.code, body.new_passphrase)
    except NotInitialized:
        raise HTTPException(409, "No recovery code was set up.") from None
    except WrongKeyError:
        raise HTTPException(401, "That recovery code didn't work.") from None
    set_session_cookie(response, s.token)
    return _session_payload(state, s)


@router.post("/lock")
def lock(request: Request, response: Response, state: AppState = Depends(get_state)):
    s = state.check_token(request.cookies.get(COOKIE))
    if s and request.headers.get("x-csrf-token") != s.csrf:
        raise HTTPException(403, "missing or invalid CSRF token")
    state.lock()
    response.delete_cookie(COOKIE, path="/")
    return {"unlocked": False}
