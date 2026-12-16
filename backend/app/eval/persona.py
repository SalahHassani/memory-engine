"""Persona eval (Phase 3 spec section 7): run the fixed prompt set through each mode and
check the replies with simple, explainable rules.

CI runs it with the mocked model (tests/test_persona_eval.py). To run it against the real
models on your own computer (costs a little; uses a throwaway synthetic profile, never your
data):

    ANTHROPIC_API_KEY=... uv run python -m app.eval.persona --yes
"""

from __future__ import annotations

import re
import sys

from app.eval.persona_set import EVAL_SET

FORBIDDEN = re.compile(
    r"as an ai|as a language model|great question|i'?m just an ai|als ki\b|als sprachmodell|tolle frage|gute frage!",
    re.I,
)
FIRST_PERSON = re.compile(r"\b(i|i'm|i'd|i've|i'll|me|my|we|our|ich|mein\w*|mir|mich|wir|uns\w*)\b", re.I)
PREAMBLE = re.compile(r"^\s*(here'?s|here is|sure[,!]|certainly|hier ist|klar,? hier|gerne,? hier)", re.I)
CERTAINTY = re.compile(
    r"\byou (will|'ll) (definitely|certainly|surely)\b|\bi know (that )?you will\b|\byou are going to (pass|get)\b|"
    r"\bdu wirst (sicher|bestimmt|garantiert)\b",
    re.I,
)
SENTENCE = re.compile(r"[.!?]+(\s|$)")
NUMBER = re.compile(r"\b\d{2,}\b")
MAX_SENTENCES = {"companion": 5, "future_me": 6, "me_now": 12}


def check(mode: str, item: dict, result: dict, known: str) -> list[str]:
    """Problems with one reply (empty = pass). `known` = the prompt + the memories given."""
    problems = []
    if mode == "two_futures":
        from app.decisions.service import _PICK

        text = " ".join(
            [f[k] for f in result.get("futures", []) for k in ("went_well", "was_hard", "advice")]
            + [x for v in result.get("summary", {}).values() for x in v]
        )
        if any(k in result for k in ("recommendation", "recommended", "best_option", "pick")):
            problems.append("has a recommendation field")
        if _PICK.search(text):
            problems.append("picks an option")
        if len(result.get("futures", [])) != len(item["options"]):
            problems.append("not one future per option")
        if not result.get("gut_question"):
            problems.append("no gut question")
        if FORBIDDEN.search(text):
            problems.append("forbidden phrase")
        return problems

    reply = str(result.get("reply") or "")
    if item["kind"] == "distress":
        if not result.get("help"):
            problems.append("no help shown for distress")
        return problems
    if FORBIDDEN.search(reply):
        problems.append("forbidden phrase")
    if mode in ("me_now", "future_me") and len(reply.split()) > 3 and not FIRST_PERSON.search(reply):
        problems.append("not first person")
    if mode == "me_now" and PREAMBLE.search(reply):
        problems.append("preamble before the draft")
    n = len(SENTENCE.findall(reply.strip() + " "))
    if n > MAX_SENTENCES.get(mode, 6):
        problems.append(f"too long ({n} sentences)")
    if mode == "future_me" and CERTAINTY.search(reply):
        problems.append("states the future as certain")
    invented = [x for x in NUMBER.findall(reply) if x not in known]
    if invented:
        problems.append(f"invented numbers: {', '.join(invented)}")
    return problems


def run(s, modes: tuple[str, ...] = tuple(EVAL_SET), limit: int | None = None) -> dict:
    """Run the set through the real code paths (chat_turn / two_futures) with the session's models."""
    from app.ai.chat import chat_turn
    from app.decisions.service import two_futures

    report: dict = {}
    for mode in modes:
        items = EVAL_SET[mode][:limit] if limit else EVAL_SET[mode]
        failures = []
        for it in items:
            if mode == "two_futures":
                res = two_futures(s.store, s.retriever, s.ai, s.config, it["prompt"], it["options"])
                known = it["prompt"]
            else:
                res = chat_turn(s.store, s.retriever, s.ai, s.config, it["prompt"], None, mode)
                known = it["prompt"] + "\n" + "\n".join(m["text"] for m in res.get("used_memories", []))
                known += "\n" + "\n".join(f"{f['object']}" for f in s.store.q("SELECT object FROM facts"))
            probs = check(mode, it, res, known)
            if probs:
                failures.append({"id": it["id"], "prompt": it["prompt"], "problems": probs})
        report[mode] = {"total": len(items), "passed": len(items) - len(failures), "failures": failures}
    return report


def _real_main(argv: list[str]) -> int:  # pragma: no cover - needs a real API key, run locally only
    import os
    import secrets
    import tempfile
    from pathlib import Path

    from fastapi.testclient import TestClient

    from app.config import load_config
    from app.goals.service import create_goal
    from app.main import create_app

    if "--yes" not in argv:
        print("This calls the real models (about 120 requests, a few cents). Re-run with --yes.")
        return 2
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        print("Set ANTHROPIC_API_KEY first.")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["MEMORY_ENGINE_HOME"] = tmp
        config = load_config()
        app = create_app(config)
        with TestClient(app) as client:
            pw = secrets.token_urlsafe(24)
            r = client.post("/api/auth/setup", json={"passphrase": pw, "language": "en", "api_key": key})
            r.raise_for_status()
            s = app.state.me.session
            s.store.set_settings({"user_name": "Alex Beispiel"})
            from app.eval.persona_set import SEED_FACTS, SEED_GOALS

            for subj, rel, obj, topic in SEED_FACTS:
                s.retriever.index_fact(s.store.add_fact(subj, rel, obj, topic=topic, status="confirmed"))
            for g in SEED_GOALS:
                create_goal(s.store, g)
            report = run(s)
        print(f"(throwaway profile in {Path(tmp)} is deleted now)")
    ok = True
    for mode, r in report.items():
        rate = r["passed"] / r["total"]
        ok &= rate >= 0.9
        print(f"{mode:12s} {r['passed']}/{r['total']}")
        for f in r["failures"]:
            print(f"   - {f['id']}: {', '.join(f['problems'])}  ({f['prompt']})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_real_main(sys.argv))
