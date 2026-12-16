import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MEMORY_ENGINE_TEST", "1")

import keyring
import pytest
from fastapi.testclient import TestClient
from keyring.backend import KeyringBackend

from app.config import Config
from app.main import create_app
from app.memory.embeddings import HashEmbedder
from app.security.session import AppState
from tests.fakes import FakeMessages, FakeTranscriber

FAST_KDF = dict(time_cost=1, memory_cost_kib=8 * 1024, parallelism=1)
PASS = "correct horse battery staple"


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.data = {}

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def get_password(self, service, username):
        return self.data.get((service, username))

    def delete_password(self, service, username):
        self.data.pop((service, username), None)


@pytest.fixture(autouse=True)
def memory_keyring():
    kr = MemoryKeyring()
    old = keyring.get_keyring()
    keyring.set_keyring(kr)
    yield kr
    keyring.set_keyring(old)


@pytest.fixture
def fake_ai():
    return FakeMessages()


@pytest.fixture
def app_env(tmp_path, fake_ai):
    config = Config(home=tmp_path / "home")
    state = AppState(
        config,
        embedder_factory=lambda: HashEmbedder(384),
        transcriber_factory=FakeTranscriber,
        ai_transport=fake_ai,
        kdf_overrides=FAST_KDF,
        job_mode="inline",
    )
    app = create_app(config, state)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    return client, state, config


@pytest.fixture
def unlocked(app_env):
    client, state, config = app_env
    r = client.post("/api/auth/setup", json={"passphrase": PASS, "language": "en", "api_key": "sk-ant-test-123"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return client, state, config
