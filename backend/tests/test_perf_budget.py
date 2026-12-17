"""Performance budget (Phase 4 spec 7 + 11): key endpoints stay fast on the synthetic
"Alex Beispiel" profile with 10,000 entries and 5,000 examples.

Run with `make perf` (CI runs it as its own step). Budgets are for the API call only, so the
screen can still open in under 300 ms. Each endpoint is timed several times after a warm-up;
the median must stay under its budget.
"""

import statistics
import time

import keyring
import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.dataset.synthetic_profile import seed_profile
from app.main import create_app
from app.memory.embeddings import HashEmbedder
from app.security.session import AppState
from tests.conftest import FAST_KDF, PASS, MemoryKeyring
from tests.fakes import FakeMessages, FakeTranscriber

pytestmark = pytest.mark.perf

ENTRIES, EXAMPLES = 10_000, 5_000
RUNS = 5

# endpoint -> budget in ms (median). Lists are paged, so they must not grow with the data.
READ_BUDGETS = {
    "/api/entries": 250,
    "/api/search?q=bike%20Mia%20soup": 250,
    "/api/facts": 150,
    "/api/goals": 150,
    "/api/dataset/examples?status=pending": 200,
    "/api/dataset/examples?status=approved": 200,
    "/api/dataset/stats": 250,
    "/api/interview/coverage": 200,
    "/api/daily/today": 250,
    "/api/daily/evening": 200,
    "/api/daily/weekly": 200,
    "/api/twin/summary": 150,
    "/api/conversations": 150,
    "/api/settings": 150,
    "/api/data-health": 250,
    "/api/daily/today-panel": 200,
    "/api/search/all?q=bike%20Mia%20soup": 300,
    "/api/dataset/examples?status=pending&order=smart": 200,
}
SAVE_BUDGET_MS = 150  # saving an entry (embedding/extraction run later in the worker)


@pytest.fixture(scope="module")
def big_profile(tmp_path_factory):
    old = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    config = Config(home=tmp_path_factory.mktemp("perf") / "home")
    state = AppState(
        config,
        embedder_factory=lambda: HashEmbedder(384),
        transcriber_factory=FakeTranscriber,
        ai_transport=FakeMessages(),
        kdf_overrides=FAST_KDF,
        job_mode="manual",
    )
    client = TestClient(create_app(config, state), base_url="http://127.0.0.1:8765")
    r = client.post("/api/auth/setup", json={"passphrase": PASS, "language": "en", "api_key": "sk-ant-test-123"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    counts = seed_profile(state.session.store, state.session.retriever, entries_n=ENTRIES, examples_n=EXAMPLES)
    yield client, state, counts
    state.lock()
    keyring.set_keyring(old)


def _median_ms(fn) -> float:
    fn()  # warm-up (caches, first query plan)
    times = []
    for _ in range(RUNS):
        t = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def test_profile_has_full_size(big_profile):
    _, state, counts = big_profile
    assert counts["entries"] == ENTRIES and counts["examples"] == EXAMPLES
    store = state.session.store
    assert store.one("SELECT COUNT(*) AS n FROM entries")["n"] == ENTRIES
    assert store.one("SELECT COUNT(*) AS n FROM embeddings WHERE owner_kind='entry'")["n"] == ENTRIES


@pytest.mark.parametrize("path", list(READ_BUDGETS))
def test_read_endpoint_within_budget(big_profile, path):
    client = big_profile[0]

    def call():
        r = client.get(path)
        assert r.status_code == 200, r.text

    ms = _median_ms(call)
    assert ms < READ_BUDGETS[path], f"{path}: {ms:.0f} ms (budget {READ_BUDGETS[path]} ms)"


def test_save_entry_within_budget(big_profile):
    client = big_profile[0]

    def call():
        r = client.post("/api/entries", json={"text": "Quick thought from the perf test."})
        assert r.status_code == 200, r.text

    ms = _median_ms(call)
    assert ms < SAVE_BUDGET_MS, f"save entry: {ms:.0f} ms (budget {SAVE_BUDGET_MS} ms)"
