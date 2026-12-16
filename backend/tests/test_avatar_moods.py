"""Phase 3 step 9: the chat can return the new avatar expressions; unknown moods fall back."""

import pytest


@pytest.mark.parametrize(("sent", "shown"), [("proud", "proud"), ("surprised", "surprised"), ("angry", "neutral")])
def test_new_moods(unlocked, fake_ai, sent, shown):
    client, _, _ = unlocked
    fake_ai.chat_extra = {"mood": sent}
    assert client.post("/api/chat", json={"message": "I passed the B2 exam!"}).json()["mood"] == shown
