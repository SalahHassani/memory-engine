from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.ai.chat import chat_turn
from app.ai.client import AIError, NoApiKey, SpendingCapReached
from app.api.deps import require_session

router = APIRouter(prefix="/api", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    conversation_id: int | None = None
    mode: str = Field(default="companion", pattern="^companion$")  # other modes arrive in Phase 3


@router.post("/chat")
def chat(body: ChatIn, s=Depends(require_session)):
    try:
        return chat_turn(s.store, s.retriever, s.ai, s.config, body.message.strip(), body.conversation_id, body.mode)
    except NoApiKey as exc:
        raise HTTPException(428, str(exc))
    except SpendingCapReached as exc:
        raise HTTPException(402, str(exc))
    except AIError as exc:
        raise HTTPException(503, str(exc))


@router.get("/conversations/{cid}")
def conversation(cid: int, s=Depends(require_session)):
    return s.store.conversation_messages(cid, limit=200)


@router.get("/conversations")
def conversations(s=Depends(require_session)):
    return s.store.q("SELECT * FROM conversations ORDER BY id DESC LIMIT 50")
