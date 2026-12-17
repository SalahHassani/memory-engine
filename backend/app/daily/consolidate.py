"""'Process today' / nightly consolidation, spec section 7 steps 1-4 and 6
(step 5, training examples, only runs when example_generator is not 'off')."""

from __future__ import annotations

import logging

from app.ai.client import AIError
from app.daily.report import build_report
from app.daily.style import compute_style
from app.db.store import today_local
from app.memory.facts import extract_entry

log = logging.getLogger(__name__)


def queue_transcriptions(jobs, store) -> dict:
    """Voice notes still waiting are handed to the background worker (it transcribes
    locally, then learns from them), so 'Process today' never blocks on Whisper."""
    pending = store.q("SELECT id FROM entries WHERE status='pending_transcription' ORDER BY id")
    for e in pending:
        jobs.enqueue("transcribe", {"entry_id": e["id"], "force_extract": True}, dedupe=True)
    left = store.one("SELECT COUNT(*) c FROM entries WHERE status='pending_transcription'")
    return {"queued": len(pending), "still_waiting": left["c"] if left else 0}


def process_today(ctx) -> dict:
    """ctx: the unlocked session (store, vault, retriever, ai, transcriber, config)."""
    store = ctx.store
    settings = store.get_settings()
    today = today_local()
    steps: dict[str, dict] = {}

    # 1. Transcribe new voice notes locally.
    steps["transcribe"] = queue_transcriptions(ctx.jobs, store)

    # 2. Extract facts from entries not yet processed.
    results, stop_reason = [], None
    for e in store.q("SELECT * FROM entries WHERE status='new' AND import_id IS NULL ORDER BY id"):
        try:
            results.append(extract_entry(store, getattr(ctx, "router", None) or ctx.ai, ctx.retriever, ctx.config, e))
        except AIError as exc:
            stop_reason = str(exc)
            break
    steps["extract"] = {
        "entries": len(results),
        "facts_added": sum(r.get("added", 0) for r in results),
        "facts_reinforced": sum(r.get("reinforced", 0) for r in results),
        "stopped": stop_reason,
    }

    # 3. Update memory: duplicates are merged during extraction; here we make sure
    #    every entry/fact/episode is indexed for search and drop stale vectors.
    ctx.retriever.index.prune_orphans()
    steps["memory"] = {"reindexed": ctx.retriever.reindex_missing()}

    # 3b. Goals: suggest links from today's entries to active goals (local, idempotent).
    from app.goals.service import link_entry

    todays = store.q("SELECT * FROM entries WHERE date(created_at,'localtime') = ? AND text != ''", (today,))
    links = sum(len(link_entry(store, ctx.retriever.embedder, e, ctx.config.goal_link_similarity)) for e in todays)
    steps["goals"] = {"link_suggestions": links}

    # 4. Update the Style Card from the user's own words (local statistics only).
    texts = [r["text"] for r in store.q("SELECT text FROM entries WHERE text != '' ORDER BY id DESC LIMIT 2000")]
    texts += [
        r["content"] for r in store.q("SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 2000")
    ]
    prev = store.latest_style()
    profile = compute_style(texts, prev)
    store.save_style(profile)
    steps["style"] = {"confidence": profile["confidence"], "words_seen": profile["words_seen"]}

    # 5. Training examples (Phase 2): new entries and chat messages -> examples, in the
    #    background worker (a local model can take minutes).
    gen = settings.get("example_generator", "local")
    if gen == "off":
        steps["training_examples"] = {"skipped": "example_generator is off"}
    else:
        steps["training_examples"] = {"queued_job": ctx.jobs.enqueue("generate", {"limit": 200}, dedupe=True)}

    # 6. Daily Growth Report.
    report = build_report(store, today, settings.get("language", "en"))
    store.save_report(today, report)
    store.audit("daily.process", today, {k: v for k, v in steps.items() if k != "transcribe"}, actor="system")
    return {"day": today, "steps": steps, "report": report}
