"""Daily Question and Opinion Cards (Phase 4 spec 3.2, 3.4)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.collect import daily, life_story, opinions, practice

router = APIRouter(prefix="/api", tags=["collect"])


class DailyAnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    sensitivity: Literal["normal", "private", "secret"] = "normal"


class CardAnswerIn(BaseModel):
    answer: Literal["agree", "disagree", "a", "b", "skip"]
    why: str | None = Field(default=None, max_length=500)


@router.get("/daily-question")
def get_daily_question(s=Depends(require_session)):
    return {"question": daily.today(s)}


@router.post("/daily-question/{qid}/answer")
def answer_daily_question(qid: int, body: DailyAnswerIn, s=Depends(require_session)):
    if not body.text.strip():
        raise HTTPException(422, "empty answer")
    try:
        return daily.answer(s, qid, body.text, body.sensitivity)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/daily-question/{qid}/more")
def more_daily_question(qid: int, body: DailyAnswerIn, s=Depends(require_session)):
    if not body.text.strip():
        raise HTTPException(422, "empty answer")
    try:
        return daily.more(s, qid, body.text)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/daily-question/{qid}/skip")
def skip_daily_question(qid: int, s=Depends(require_session)):
    if not daily.skip(s, qid):
        raise HTTPException(404)
    return {"ok": True}


@router.get("/opinions/deck")
def get_deck(n: int = opinions.DECK_SIZE, s=Depends(require_session)):
    return opinions.deck(s, max(1, min(n, 40)))


@router.post("/opinions/cards/{card_id}/answer")
def answer_card(card_id: int, body: CardAnswerIn, s=Depends(require_session)):
    try:
        return opinions.answer(s, card_id, body.answer, body.why)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/opinions/profile")
def get_profile(s=Depends(require_session)):
    return opinions.profile(s.store)


@router.put("/opinions/profile/{card_id}")
def edit_profile(card_id: int, body: CardAnswerIn, s=Depends(require_session)):
    """Change (or with answer=skip remove) a profile item. Never creates an example."""
    try:
        opinions.answer(s, card_id, body.answer, None, source="edit")
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return opinions.profile(s.store)


@router.get("/opinions/profile/versions")
def get_versions(s=Depends(require_session)):
    return {"versions": opinions.versions(s.store)}


@router.get("/opinions/profile/versions/{v}")
def get_version(v: int, s=Depends(require_session)):
    items = opinions.version(s.store, v)
    if items is None:
        raise HTTPException(404)
    return {"version": v, "items": items}


class PracticeIn(BaseModel):
    reply: str = Field(min_length=1, max_length=5000)


@router.get("/practice/today")
def practice_today(s=Depends(require_session)):
    return practice.today(s) | {"stats": practice.stats(s.store)}


class FocusIn(BaseModel):
    area: str = Field(min_length=1, max_length=40)


@router.post("/practice/focus")
def practice_focus(body: FocusIn, s=Depends(require_session)):
    from app.interview.coverage import AREAS

    if body.area not in AREAS:
        raise HTTPException(422, "Unknown life area.")
    return practice.focus(s, body.area)


@router.post("/practice/{answer_id}/reply")
def practice_reply(answer_id: int, body: PracticeIn, s=Depends(require_session)):
    try:
        return practice.answer(s, answer_id, body.reply)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/practice/{answer_id}/skip")
def practice_skip(answer_id: int, s=Depends(require_session)):
    if not practice.skip(s.store, answer_id):
        raise HTTPException(404)
    return {"ok": True}


class StoryAnswerIn(BaseModel):
    index: int = Field(ge=0, le=50)
    text: str | None = Field(default=None, max_length=20000)
    skip: bool = False
    sensitivity: Literal["normal", "private", "secret"] = "normal"


class SummaryIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)


def _story(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/life-story")
def story_chapters(s=Depends(require_session)):
    return {"chapters": life_story.chapters(s)}


@router.get("/life-story/{key}")
def story_chapter(key: str, s=Depends(require_session)):
    return _story(life_story.chapter, s, key)


@router.post("/life-story/{key}/answer")
def story_answer(key: str, body: StoryAnswerIn, s=Depends(require_session)):
    if not body.skip and not (body.text or "").strip():
        raise HTTPException(422, "empty answer")
    return _story(life_story.answer, s, key, body.index, body.text, skip=body.skip, sensitivity=body.sensitivity)


@router.post("/life-story/{key}/draft")
def story_draft(key: str, s=Depends(require_session)):
    return _story(life_story.draft_summary, s, key)


@router.post("/life-story/{key}/summary")
def story_summary(key: str, body: SummaryIn, s=Depends(require_session)):
    return _story(life_story.save_summary, s, key, body.text)


DICTATE_MAX = 25 * 1024 * 1024


@router.post("/life-story/dictate")
async def story_dictate(audio: UploadFile = File(...), s=Depends(require_session)):
    """Voice answer -> text I can edit. Transcribed locally in memory, never stored."""
    from app.speech.transcribe import TranscriptionUnavailable

    data = await audio.read(DICTATE_MAX + 1)
    if not data or len(data) > DICTATE_MAX:
        raise HTTPException(400, "Recording empty or too long")
    try:
        return {"text": await run_in_threadpool(life_story.transcribe, s, data)}
    except TranscriptionUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
