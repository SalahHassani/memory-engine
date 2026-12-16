"""Training readiness (Phase 4 spec section 2): is my dataset big and clean enough?

Every check is green / amber / red with a plain explanation, plus a rough time and cost
estimate per training target and one honest verdict line. Claude-generated examples are
left out of training unless `train_include_claude_examples` is on (Anthropic's terms
restrict using Claude outputs to train other AI models); the screen says how many.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime, timedelta

from app.dataset import pii

TRIAL_MIN, RECOMMENDED_MIN = 300, 1000
EVAL_MIN = 50
EVAL_TRIAL_MIN = 20  # 10% of a 300-example trial is ~30: allowed for a trial, with a warning
TOPIC_MAX_SHARE = 0.40
LANGUAGE_MIN = 50
PACE_DAYS = 30

# Rough throughput for QLoRA on an 8B model, in training tokens per second. Real speed
# depends on the GPU and base model (step 3 refines this with the model catalogue).
EPOCHS = 3
TARGETS = {
    "local_gpu": {"tokens_per_s": 1200, "eur_per_hour": 0.0, "overhead_min": 15},
    "rented_gpu": {"tokens_per_s": 3500, "eur_per_hour": 1.0, "overhead_min": 25},
}
CPU_TRIAL_MINUTES = (15, 40)

CLAUDE_TERMS = (
    "Anthropic's terms restrict using Claude outputs to train other AI models, so examples "
    "written by Claude are left out of training by default."
)

GREEN, AMBER, RED = "green", "amber", "red"


def training_rows(store, include_claude: bool | None = None) -> list[dict]:
    """Approved examples that may be used for training (train and eval split)."""
    if include_claude is None:
        include_claude = bool(store.get_settings().get("train_include_claude_examples", False))
    sql = "SELECT * FROM training_examples WHERE status='approved'"
    if not include_claude:
        sql += " AND generator != 'claude'"
    return store.q(sql + " ORDER BY id")


def _pair(messages: list[dict]) -> str:
    return "\x00".join(m["content"].strip() for m in messages if m["role"] != "system")


def _check(id_: str, status: str, text: str, key: str | None = None, **extra) -> dict:
    """`key` + the extra values let the UI show the text in the user's language."""
    return {"id": id_, "status": status, "text": text, "key": key or f"{id_}.{status}", **extra}


def _estimate(rows: list[dict]) -> dict:
    chars = sum(len(r["messages_json"]) for r in rows if r["split"] != "eval")
    tokens = chars / 4 * EPOCHS
    out: dict = {"train_tokens": int(tokens)}
    for name, t in TARGETS.items():
        minutes = tokens / t["tokens_per_s"] / 60 + t["overhead_min"]
        out[name] = {
            "minutes": max(1, round(minutes)),
            "cost_eur": round(minutes / 60 * t["eur_per_hour"], 2),
        }
    out["cpu_trial"] = {"minutes": list(CPU_TRIAL_MINUTES), "cost_eur": 0.0, "note": "tiny model, quality will be low"}
    return out


def _pace_per_day(store, now: datetime) -> float:
    since = (now - timedelta(days=PACE_DAYS)).isoformat(timespec="seconds")
    r = store.one(
        "SELECT COUNT(*) n FROM training_examples WHERE status='approved' AND COALESCE(reviewed_at, created_at) >= ?",
        (since,),
    )
    return (r["n"] if r else 0) / PACE_DAYS


def compute(store, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    include_claude = bool(store.get_settings().get("train_include_claude_examples", False))
    all_approved = store.q("SELECT * FROM training_examples WHERE status='approved'")
    rows = training_rows(store, include_claude)
    train = [r for r in rows if r["split"] != "eval"]
    evals = [r for r in rows if r["split"] == "eval"]
    excluded = sum(1 for r in all_approved if r["generator"] == "claude") if not include_claude else 0
    n_train, n_eval = len(train), len(evals)

    checks = []
    # 1. size
    if n_train >= RECOMMENDED_MIN:
        checks.append(_check("size", GREEN, f"{n_train} approved training examples (1,000+ recommended).", n=n_train))
    elif n_train >= TRIAL_MIN:
        checks.append(
            _check(
                "size", AMBER, f"{n_train} approved training examples: enough for a trial, better at 1,000.", n=n_train
            )
        )
    else:
        checks.append(
            _check("size", RED, f"{n_train} approved training examples: at least 300 needed for a trial.", n=n_train)
        )

    # 2. eval set, and eval never in train (same question + answer)
    leaked = len({_pair(json.loads(r["messages_json"])) for r in evals} & {
        _pair(json.loads(r["messages_json"])) for r in train
    })  # fmt: skip
    if leaked:
        checks.append(
            _check(
                "eval",
                RED,
                f"{leaked} held-out example(s) also appear in training. Reject the duplicates.",
                key="eval.leak",
                n=leaked,
            )
        )
    elif n_eval >= EVAL_MIN:
        checks.append(_check("eval", GREEN, f"{n_eval} held-out examples for testing; none are in training.", n=n_eval))
    elif n_eval >= EVAL_TRIAL_MIN:
        checks.append(
            _check(
                "eval",
                AMBER,
                f"{n_eval} held-out examples: fine for a trial, but scores are noisy below {EVAL_MIN}.",
                n=n_eval,
            )
        )
    else:
        checks.append(
            _check(
                "eval",
                RED,
                f"{n_eval} held-out examples: at least {EVAL_MIN} needed to judge the model fairly.",
                n=n_eval,
            )
        )

    # 3. topic balance
    topics = Counter(r["topic"] for r in rows)
    if rows and topics:
        top, n = topics.most_common(1)[0]
        share = n / len(rows)
        if share > TOPIC_MAX_SHARE:
            checks.append(
                _check(
                    "topics",
                    AMBER,
                    f"{share:.0%} of examples are about '{top}'. Over 40% makes the model one-sided.",
                    topic=top,
                    share=round(share * 100),
                )
            )
        else:
            checks.append(
                _check(
                    "topics",
                    GREEN,
                    f"Topics are balanced (largest: '{top}', {share:.0%}).",
                    topic=top,
                    share=round(share * 100),
                )
            )
    else:
        checks.append(_check("topics", RED, "No examples yet.", key="topics.empty"))

    # 4. languages
    langs = Counter(r["language"] for r in rows)
    weak = sorted(lang for lang, c in langs.items() if c < LANGUAGE_MIN)
    if weak:
        checks.append(
            _check(
                "languages",
                AMBER,
                f"Fewer than {LANGUAGE_MIN} examples in {', '.join(weak)}: the model will be weak there.",
                weak=weak,
            )
        )
    elif langs:
        checks.append(_check("languages", GREEN, f"Every language has {LANGUAGE_MIN}+ examples."))

    # 5. PII scan over everything that would be trained on
    blocked = [
        r["id"]
        for r in rows
        if any(f["kind"] in pii.BLOCKING for f in pii.scan_messages(json.loads(r["messages_json"])))
    ]
    if blocked:
        ids = ", ".join(f"#{i}" for i in blocked[:10])
        checks.append(
            _check("pii", RED, f"Something secret found in example(s) {ids}. Edit it out first.", ids=blocked)
        )
    else:
        checks.append(_check("pii", GREEN, "Privacy scan passed: no secrets found."))

    # 6. Claude-generated examples
    if include_claude:
        checks.append(
            _check(
                "claude",
                AMBER,
                "Claude-written examples are included. " + CLAUDE_TERMS.split(",")[0] + ".",
                excluded=0,
            )
        )
    elif excluded:
        checks.append(
            _check("claude", AMBER, f"{excluded} Claude-written example(s) left out. {CLAUDE_TERMS}", excluded=excluded)
        )
    else:
        checks.append(_check("claude", GREEN, "No Claude-written examples to leave out.", excluded=0))

    # verdict
    pace = _pace_per_day(store, now)
    other_red = [c for c in checks if c["status"] == RED and c["id"] != "size"]
    if n_train < TRIAL_MIN:
        missing = TRIAL_MIN - n_train
        if pace > 0:
            days = max(1, round(missing / pace))
            verdict = {
                "level": RED,
                "text": f"Not yet: about {days} more days at your current pace.",
                "days": days,
                "key": "days",
            }
        else:
            verdict = {
                "level": RED,
                "text": f"Not yet: {missing} more approved examples needed.",
                "days": None,
                "key": "missing",
                "n": missing,
            }
    elif other_red:
        verdict = {"level": RED, "text": "Not yet: fix the red checks below.", "days": None, "key": "fix"}
    elif n_train < RECOMMENDED_MIN:
        verdict = {"level": AMBER, "text": "Ready for a trial, better at 1,000.", "days": None, "key": "trial"}
    else:
        verdict = {"level": GREEN, "text": "Ready.", "days": None, "key": "ready"}

    def by(key: str) -> dict:
        return dict(sorted(Counter(r[key] for r in rows).items()))

    return {
        "verdict": verdict,
        "checks": checks,
        "counts": {
            "train": n_train,
            "eval": n_eval,
            "excluded_claude": excluded,
            "by_type": by("type"),
            "by_topic": by("topic"),
            "by_language": by("language"),
        },
        "pace_per_day": round(pace, 1),
        "thresholds": {"trial": TRIAL_MIN, "recommended": RECOMMENDED_MIN, "eval": EVAL_MIN},
        "estimate": _estimate(rows),
        "include_claude": include_claude,
        "terms_note": CLAUDE_TERMS,
    }
