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


def transcribe_pending(store, vault, transcriber, retriever, language: str | None = None) -> dict:
    done, failed, errors = 0, 0, []
    for e in store.q("SELECT * FROM entries WHERE status='pending_transcription' ORDER BY id"):
        try:
            audio = vault.get(e["media_id"])
            text, duration, _lang = transcriber.transcribe(audio, language=language)
            store.update_entry(e["id"], actor="system", text=text, status="new")
            store.x("UPDATE media SET duration=? WHERE id=?", (duration, e["media_id"]))
            retriever.index_entry(store.get_entry(e["id"]))
            done += 1
        except Exception as exc:  # keep going; the entry can be retried
            failed += 1
            errors.append(str(exc))
            log.warning("transcription failed for entry %s: %s", e["id"], exc)
    return {"transcribed": done, "failed": failed, "errors": errors[:3]}


def process_today(ctx) -> dict:
    """ctx: the unlocked session (store, vault, retriever, ai, transcriber, config)."""
    store = ctx.store
    settings = store.get_settings()
    today = today_local()
    steps: dict[str, dict] = {}

    # 1. Transcribe new voice notes locally.
    steps["transcribe"] = transcribe_pending(store, ctx.vault, ctx.transcriber, ctx.retriever)

    # 2. Extract facts from entries not yet processed.
    results, stop_reason = [], None
    for e in store.q("SELECT * FROM entries WHERE status='new' ORDER BY id"):
        try:
            results.append(extract_entry(store, ctx.ai, ctx.retriever, ctx.config, e))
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

    # 4. Update the Style Card from the user's own words (local statistics only).
    texts = [r["text"] for r in store.q("SELECT text FROM entries WHERE text != '' ORDER BY id DESC LIMIT 2000")]
    texts += [r["content"] for r in store.q("SELECT content FROM messages WHERE role='user' ORDER BY id DESC LIMIT 2000")]
    prev = store.latest_style()
    profile = compute_style(texts, prev)
    store.save_style(profile)
    steps["style"] = {"confidence": profile["confidence"], "words_seen": profile["words_seen"]}

    # 5. Training examples (Phase 2). Off by default until the user checks the terms.
    gen = settings.get("example_generator", "off")
    steps["training_examples"] = {"skipped": "example_generator is off" if gen == "off"
                                  else f"'{gen}' generator arrives in Phase 2"}

    # 6. Daily Growth Report.
    report = build_report(store, today, settings.get("language", "en"))
    store.save_report(today, report)
    store.audit("daily.process", today, {k: v for k, v in steps.items() if k != "transcribe"}, actor="system")
    return {"day": today, "steps": steps, "report": report}
