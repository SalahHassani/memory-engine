"""Job handlers for the worker queue. Each takes (session, payload, ctx)."""

from __future__ import annotations

import logging

from app.ai.client import AIError

log = logging.getLogger(__name__)


def transcribe(s, payload: dict, ctx) -> dict:
    """Transcribe one voice entry locally, index it, then queue fact extraction."""
    eid = int(payload["entry_id"])
    e = s.store.get_entry(eid)
    if not e or e["status"] != "pending_transcription":
        return {"skipped": "not pending"}
    ctx.progress(0.1, "transcribing")
    try:
        audio = s.vault.get(e["media_id"])
        text, duration, _lang = s.transcriber.transcribe(audio, language=None)
    except Exception:
        s.store.update_entry(eid, actor="system", status="failed")
        raise
    s.store.update_entry(eid, actor="system", text=text, status="new")
    s.store.x("UPDATE media SET duration=? WHERE id=?", (duration, e["media_id"]))
    # A long voice memo (e.g. from the phone) is a talk walk: split it into topics.
    from app.capture.talkwalk import AUTO_WALK_SECONDS

    if e["kind"] == "voice" and (duration or 0) >= AUTO_WALK_SECONDS:
        s.store.x("UPDATE entries SET kind='talk_walk' WHERE id=?", (eid,))
        e = s.store.get_entry(eid)
    if e["kind"] == "talk_walk":
        s.jobs.enqueue("split_walk", {"entry_id": eid}, dedupe=True)
        return {"entry_id": eid, "chars": len(text), "duration": duration, "talk_walk": True}
    ctx.progress(0.8, "indexing")
    s.retriever.index_entry(s.store.get_entry(eid))
    s.jobs.enqueue("extract", {"entry_id": eid, "force": bool(payload.get("force_extract"))}, dedupe=True)
    return {"entry_id": eid, "chars": len(text), "duration": duration}


def embed(s, payload: dict, ctx) -> dict:
    """(Re-)index one entry for search, or everything missing when no id is given."""
    if payload.get("entry_id") is not None:
        e = s.store.get_entry(int(payload["entry_id"]))
        if e:
            s.retriever.index_entry(e)
            from app.goals.service import link_entry

            link_entry(s.store, s.retriever.embedder, e, s.config.goal_link_similarity)
            from app.quality.tags import tag_entry

            tag_entry(s.store, e)  # topic, people roles, mood, time, … (local, Phase 4 spec 4)
        return {"indexed": 1 if e else 0}
    return {"indexed": s.retriever.reindex_missing()}


def extract(s, payload: dict, ctx) -> dict:
    """Learn facts from a saved entry (if 'learn on save' is on). AI problems leave
    the entry for 'Process today' instead of failing the job."""
    from app.memory.facts import extract_entry

    e = s.store.get_entry(int(payload["entry_id"]))
    if not e or e["status"] != "new":
        return {"skipped": "not new"}
    if not payload.get("force") and not s.store.get_settings().get("extract_on_save", True):
        return {"skipped": "learn on save is off"}
    try:
        return extract_entry(s.store, s.router or s.ai, s.retriever, s.config, e)
    except AIError as exc:
        log.info("extraction deferred for entry %s: %s", e["id"], exc)
        return {"deferred": str(exc)}


def generate(s, payload: dict, ctx) -> dict:
    """Turn new entries and chat messages into training examples (Phase 2 step 3)."""
    from app.dataset.generator import GeneratorOff, generate_pending

    try:
        return generate_pending(s, ctx, limit=int(payload.get("limit", 50)))
    except GeneratorOff as exc:
        return {"skipped": str(exc)}


def import_writing(s, payload: dict, ctx) -> dict:
    """Import my existing writing (WhatsApp, Telegram, notes, mbox, Keep) as entries."""
    from app.dataset.importers.run import run_job

    return run_job(s, payload, ctx)


def twin_test(s, payload: dict, ctx) -> dict:
    """Write the twin's answers for a Twin Test run and score them."""
    from app.eval.twin_test import run_job

    return run_job(s, payload, ctx)


def inbox(s, payload: dict, ctx) -> dict:
    """Open the sealed quick captures (Phase 4 inbox) and turn them into entries."""
    from app.capture.inbox import drain

    return drain(s)


def describe_photo(s, payload: dict, ctx) -> dict:
    """Local vision model (Ollama only) describes a photo entry and asks one question."""
    from app.capture.photo import describe

    return describe(s, int(payload["entry_id"]))


def split_walk(s, payload: dict, ctx) -> dict:
    """Talk walk: split the transcript into one entry per topic (local, no AI)."""
    from app.capture.talkwalk import split_entry

    return split_entry(s, int(payload["entry_id"]))


def opinion_cards(s, payload: dict, ctx) -> dict:
    """New opinion cards for the weakest areas, written by the local model (Ollama only)."""
    from app.collect.opinions import generate_cards

    return generate_cards(s, str(payload.get("language") or "en"))


def practice_scenarios(s, payload: dict, ctx) -> dict:
    """New Writing Practice scenarios, written by the local model (Ollama only)."""
    from app.collect.practice import generate_scenarios

    return generate_scenarios(s, str(payload.get("language") or "en"))


def tag_entries(s, payload: dict, ctx) -> dict:
    """Tag entries that have no tags yet (older entries, imports). Local, no AI."""
    from app.quality.tags import tag_pending

    return {"tagged": tag_pending(s.store)}


def index_files(s, payload: dict, ctx) -> dict:
    """Incremental pass over the watched folders (Phase 5 step 2)."""
    from app.files.index import index_all
    from app.files.understand import understand_pending

    counts = index_all(s.store, s.retriever.embedder, ctx)
    return {**counts, **understand_pending(s.store, s.router, None)}


def batch_poll(s, payload: dict, ctx) -> dict:
    """Collect finished Message Batches (Phase 6 step 7)."""
    from app.dataset.generator import collect_batches

    try:
        return collect_batches(s)
    except AIError as exc:  # offline or no key: the next check tries again
        return {"deferred": str(exc)}


def register_all(queue) -> None:
    queue.register("batch_poll", batch_poll)
    queue.register("index_files", index_files)
    queue.register("tag_entries", tag_entries)
    queue.register("practice_scenarios", practice_scenarios)
    queue.register("opinion_cards", opinion_cards)
    queue.register("split_walk", split_walk)
    queue.register("describe_photo", describe_photo)
    queue.register("inbox", inbox)
    queue.register("twin_test", twin_test)
    queue.register("import", import_writing)
    queue.register("generate", generate)
    queue.register("transcribe", transcribe)
    queue.register("embed", embed)
    queue.register("extract", extract)
