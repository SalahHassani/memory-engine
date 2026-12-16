import json
from types import SimpleNamespace


class FakeMessages:
    """Stands in for anthropic's client.messages; records every request."""

    def __init__(self):
        self.calls = []
        self.generation = {"examples": []}
        self.twin = {"answer": "Honestly, night shifts are tough, but I like the calm."}
        self.extraction = {
            "facts": [
                {
                    "subject": "me",
                    "relation": "works_as",
                    "object": "nurse",
                    "topic": "work",
                    "confidence": 0.9,
                    "sensitivity": "normal",
                    "valid_from": None,
                },
                {
                    "subject": "me",
                    "relation": "lives_in",
                    "object": "Munich",
                    "topic": "places",
                    "confidence": 0.8,
                    "sensitivity": "normal",
                    "valid_from": "2026-11-01",
                },
            ],
            "episode": {"summary": "Started a new job as a nurse in Munich.", "happened_on": "2026-12-15"},
            "mood": "excited",
        }

    def create(self, **kw):
        self.calls.append(kw)
        if "extract facts" in kw["system"]:
            body = self.extraction
        elif "turn one journal entry" in kw["system"]:
            body = self.generation
        elif "Someone asks you the question below" in kw["system"]:
            body = self.twin
        elif "check training examples" in kw["system"]:
            n = len(self.generation.get("examples", []))
            body = {"results": [{"index": i, "supported": True} for i in range(n)]}
        else:
            mem_ids = [ln.split("]")[0][1:] for ln in kw["system"].splitlines() if ln.startswith("[fact:")]
            body = {
                "reply": "Sounds like a big week. Your email is [EMAIL_1], right?",
                "mood": "curious",
                "used_memory_ids": mem_ids[:1] + ["fact:99999"],
            }
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(body))],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
            stop_reason="end_turn",
        )


class FakeTranscriber:
    def __init__(self, text="Today I went jogging by the river."):
        self.text = text

    @staticmethod
    def available():
        return True

    def transcribe(self, audio, language=None):
        assert audio  # decrypted bytes arrive in memory
        return self.text, 3.5, "en"
