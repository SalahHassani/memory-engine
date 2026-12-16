import json
from types import SimpleNamespace


class FakeMessages:
    """Stands in for anthropic's client.messages; records every request."""

    def __init__(self):
        self.calls = []
        self.generation = {"examples": []}
        self.chat_extra = {}  # merged into chat replies (e.g. a correction)
        self.fail_with = None  # an exception to raise from create(), e.g. a connection error
        self.two_futures = {
            "futures": [
                {
                    "option": "Stay in Munich",
                    "went_well": "I imagine the team became family.",
                    "was_hard": "Rent kept rising.",
                    "advice": "Ask about the head nurse track.",
                },
                {
                    "option": "Move to Hamburg",
                    "went_well": "I imagine the harbour walks helped.",
                    "was_hard": "Starting over was lonely.",
                    "advice": "Visit twice before you sign.",
                },
            ],
            "values": ["Munich: stability", "Hamburg: adventure"],
            "risks": ["Munich: feeling stuck. You should choose Munich.", "Hamburg: loneliness"],
            "find_out_first": ["Salary in Hamburg"],
        }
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
        if isinstance(kw.get("system"), list):  # cached prefix + per-turn blocks
            kw = {**kw, "system_blocks": kw["system"], "system": "\n\n".join(b["text"] for b in kw["system"])}
        self.calls.append(kw)
        if self.fail_with is not None:
            raise self.fail_with
        if "extract facts" in kw["system"]:
            body = self.extraction
        elif "turn one journal entry" in kw["system"]:
            body = self.generation
        elif "Someone asks you the question below" in kw["system"]:
            body = self.twin
        elif "Two Futures" in kw["system"]:
            body = self.two_futures
        elif "check training examples" in kw["system"]:
            n = len(self.generation.get("examples", []))
            body = {"results": [{"index": i, "supported": True} for i in range(n)]}
        else:
            mem_ids = [ln.split("]")[0][1:] for ln in kw["system"].splitlines() if ln.startswith("[fact:")]
            reply = "Sounds like a big week. Your email is [EMAIL_1], right?"
            if "Mode: Me Now" in kw["system"]:
                reply = "I'd love to, thanks for asking. Let me check my shifts and get back to you."
            elif "Mode: Future Me" in kw["system"]:
                reply = "I remember how much this mattered to us. I imagine you'll find your way; start with one small step."
            body = {
                "reply": reply,
                "mood": "curious",
                "used_memory_ids": mem_ids[:1] + ["fact:99999"],
                "distress": False,
                "correction": {"memory_id": "", "new_value": ""},
                **self.chat_extra,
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

    def partial(self, audio, language=None):
        assert audio
        return self.text.split(" by ")[0]

    def decode(self, audio):
        return audio  # FakeVAD reads the bytes directly

    def transcribe(self, audio, language=None):
        assert audio  # decrypted bytes arrive in memory
        return self.text, 3.5, "en"
