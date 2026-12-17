"""Cost dashboard (Phase 2 spec section 8, item 6): tokens and euros per day and month,
by feature. Local (Ollama) requests cost nothing but their tokens are shown too."""

from __future__ import annotations

from datetime import date, timedelta

FEATURES = {
    "chat": "chat",
    "extract_facts": "memory",
    "generate_examples": "dataset",
    "check_examples": "dataset",
    "interview_question": "interview",
    "twin_test": "twin test",
}


def feature_of(task: str) -> str:
    return FEATURES.get(task, task)


def report(store, days: int = 30, today: date | None = None) -> dict:
    today = today or date.fromisoformat(store.one("SELECT date('now','localtime') d")["d"])
    start = today - timedelta(days=days - 1)
    month_start = today.replace(day=1)
    rows = store.q(
        "SELECT date(timestamp,'localtime') day, task, model, input_tokens, output_tokens, cost_eur, saved_eur "
        "FROM ai_request_log WHERE status != 'sending' AND date(timestamp,'localtime') >= ?",
        (min(start, month_start).isoformat(),),
    )
    by_day = {(start + timedelta(days=i)).isoformat(): {"eur": 0.0, "tokens": 0} for i in range(days)}
    feats: dict[str, dict] = {}
    totals = {"today": 0.0, "month": 0.0, "period": 0.0}
    saved = {"month": 0.0, "period": 0.0}  # Message Batches: what the half price saved
    local_tokens = 0
    for r in rows:
        tokens = int(r["input_tokens"]) + int(r["output_tokens"])
        eur = float(r["cost_eur"])
        if r["day"] == today.isoformat():
            totals["today"] += eur
        if r["day"] >= month_start.isoformat():
            totals["month"] += eur
            saved["month"] += float(r["saved_eur"] or 0)
        if r["day"] < start.isoformat():
            continue
        totals["period"] += eur
        saved["period"] += float(r["saved_eur"] or 0)
        by_day[r["day"]]["eur"] += eur
        by_day[r["day"]]["tokens"] += tokens
        f = feats.setdefault(feature_of(r["task"]), {"eur": 0.0, "tokens": 0, "requests": 0, "local_requests": 0})
        f["eur"] += eur
        f["tokens"] += tokens
        f["requests"] += 1
        if r["model"].startswith("ollama:"):
            f["local_requests"] += 1
            local_tokens += tokens
    months = store.q(
        "SELECT strftime('%Y-%m', timestamp, 'localtime') month, SUM(cost_eur) eur, "
        "SUM(input_tokens + output_tokens) tokens FROM ai_request_log WHERE status != 'sending' "
        "GROUP BY month ORDER BY month DESC LIMIT 12"
    )
    cap = float(store.get_settings().get("spending_cap_eur", 1.0))
    return {
        "days": days,
        "today_eur": round(totals["today"], 4),
        "month_eur": round(totals["month"], 4),
        "period_eur": round(totals["period"], 4),
        "daily_cap_eur": cap,
        "saved_month_eur": round(saved["month"], 4),
        "saved_period_eur": round(saved["period"], 4),
        "local_tokens": local_tokens,
        "by_day": [{"day": d, "eur": round(v["eur"], 4), "tokens": v["tokens"]} for d, v in by_day.items()],
        "by_feature": sorted(
            ({"feature": k, **{**v, "eur": round(v["eur"], 4)}} for k, v in feats.items()),
            key=lambda x: (-x["eur"], -x["tokens"]),
        ),
        "by_month": [{"month": m["month"], "eur": round(m["eur"] or 0, 4), "tokens": m["tokens"] or 0} for m in months],
    }
