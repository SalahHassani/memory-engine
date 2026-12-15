from __future__ import annotations

import hmac
import time

from fastapi import HTTPException, Request

from app.security.session import AppState, Unlocked

COOKIE = "me_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_state(request: Request) -> AppState:
    return request.app.state.me


def require_session(request: Request) -> Unlocked:
    state: AppState = request.app.state.me
    s = state.check_token(request.cookies.get(COOKIE))
    if not s:
        raise HTTPException(401, "locked")
    if request.method not in SAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, s.csrf):
            raise HTTPException(403, "missing or invalid CSRF token")
    s.last_active = time.monotonic()
    return s


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=False, path="/")
