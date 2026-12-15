import json

from app.memory.embeddings import HashEmbedder
from app.memory.retrieval import Retriever
from app.memory.vectors import VectorIndex


def _setup(unlocked):
    _, state, _ = unlocked
    s = state.session
    return s.store, s.retriever


def test_secret_facts_never_retrieved(unlocked):
    store, retriever = _setup(unlocked)
    public = store.add_fact("me", "likes", "hiking in the alps", status="confirmed", confidence=0.9)
    secret = store.add_fact("me", "has_pin", "4711 bank card pin", status="confirmed", confidence=0.95,
                            sensitivity="secret")
    for f in (public, secret):
        retriever.index_fact(f)
    q = "bank card pin hiking alps"
    ids = [m.id for m in retriever.search(q)]
    assert f"fact:{public['id']}" in ids and f"fact:{secret['id']}" not in ids
    ctx_ids = [m.id for m in retriever.context_for_chat(q)]
    assert f"fact:{secret['id']}" not in ctx_ids and f"fact:{public['id']}" in ctx_ids
    # The user's own local search can still find it on request.
    assert f"fact:{secret['id']}" in [m.id for m in retriever.search(q, include_secret=True)]


def test_secret_entries_and_rejected_facts_excluded(unlocked):
    store, retriever = _setup(unlocked)
    e = store.add_entry("text", "my diary secret about the surprise party", sensitivity="secret")
    retriever.index_entry(e)
    rej = store.add_fact("me", "likes", "surprise party", status="rejected")
    retriever.index_fact(rej)
    ids = [m.id for m in retriever.context_for_chat("surprise party")]
    assert f"entry:{e['id']}" not in ids and f"fact:{rej['id']}" not in ids


def test_secret_never_reaches_ai_payload(unlocked, fake_ai):
    client, state, _ = unlocked
    store, retriever = _setup(unlocked)
    f = store.add_fact("me", "password_hint", "zebra-cactus-42", status="confirmed", sensitivity="secret")
    retriever.index_fact(f)
    r = client.post("/api/chat", json={"message": "what is my password hint zebra cactus?"})
    assert r.status_code == 200
    # the user's own message may mention it, but the memory must not be attached
    assert f"fact:{f['id']}" not in fake_ai.calls[-1]["system"]
    log = client.get("/api/settings/ai-log").json()[0]
    assert f"fact:{f['id']}" not in json.dumps(log["redacted_payload"])


def test_semantic_search_ranks_relevant_entry_first(unlocked):
    store, retriever = _setup(unlocked)
    for text in ("Went swimming in the lake with Sara", "Tax documents are due next week",
                 "Cooked biryani for dinner tonight"):
        retriever.index_entry(store.add_entry("text", text))
    hits = retriever.search("swimming lake", kinds=("entry",))
    assert hits and "swimming" in hits[0].text


def test_numpy_fallback_matches(unlocked):
    store, _ = _setup(unlocked)
    idx = VectorIndex(store, 384)
    idx.use_vec = False
    r = Retriever(store, idx, HashEmbedder(384))
    r.index_entry(store.add_entry("text", "learning German grammar every morning"))
    r.index_entry(store.add_entry("text", "bought new running shoes"))
    assert "German" in r.search("German grammar", kinds=("entry",))[0].text
