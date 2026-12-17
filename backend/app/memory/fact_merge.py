"""Merge duplicate facts (Phase 4 spec 6, Memory): the same thing stored twice, like
"lives in Leipzig" and "lives in Leipzig, Germany". Nothing merges without my OK, and the
merge can be undone."""

from __future__ import annotations

import re

LIVE = ("suggested", "confirmed")


def _norm(t: str) -> str:
    return " ".join(re.findall(r"[\wäöüß]+", t.lower()))


def _same(a: str, b: str) -> bool:
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return False
    if x == y:
        return True
    short, long_ = sorted((x, y), key=len)
    return f" {short} " in f" {long_} " and len(short) >= 3


def duplicates(store, limit: int = 20) -> list[dict]:
    rows = store.q(
        "SELECT * FROM facts WHERE status IN ('suggested','confirmed') ORDER BY lower(subject), relation, id"
    )
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["subject"].strip().lower(), r["relation"]), []).append(r)
    out = []
    for facts in groups.values():
        for i, a in enumerate(facts):
            for b in facts[i + 1 :]:
                if _same(a["object"], b["object"]):
                    # Keep the confirmed one, else the longer (more specific) wording.
                    keep, drop = sorted((a, b), key=lambda f: (f["status"] != "confirmed", -len(f["object"])))
                    out.append({"keep": keep, "remove": drop})
                    if len(out) >= limit:
                        return out
    return out


def merge(store, keep_id: int, remove_id: int) -> dict:
    keep, drop = store.get_fact(keep_id), store.get_fact(remove_id)
    if not keep or not drop or keep_id == remove_id:
        raise LookupError("fact")
    before = {"keep_status": keep["status"], "remove_status": drop["status"]}
    store.update_fact(remove_id, note=f"merged into fact {keep_id}", status="outdated")
    if drop["status"] == "confirmed" and keep["status"] != "confirmed":
        store.update_fact(keep_id, note=f"merged with fact {remove_id}", status="confirmed")
    return {"kept": store.get_fact(keep_id), "removed": remove_id, **before}


def undo(store, keep_id: int, remove_id: int, keep_status: str, remove_status: str) -> dict:
    if keep_status not in LIVE or remove_status not in LIVE:
        raise ValueError("status")
    store.update_fact(remove_id, note="merge undone", status=remove_status)
    store.update_fact(keep_id, note="merge undone", status=keep_status)
    return {"kept": store.get_fact(keep_id), "restored": store.get_fact(remove_id)}
