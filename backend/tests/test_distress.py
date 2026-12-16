"""Review fix 0.4: distress check in more languages + the model's own flag.
The help card shows if EITHER fires. Synthetic phrases only."""

import pytest

from app.ai import distress
from app.ai.prompts import CHAT_SCHEMA

# One or more typical phrases per supported language.
SHOULD_FIRE = {
    "en": ["I want to die", "sometimes I think about suicide", "I keep hurting myself"],
    "de": ["Ich will nicht mehr leben", "Ich denke an Suizid", "Ich ritze mich wieder", "ich möchte mich ritzen"],
    "tr": ["Ölmek istiyorum", "Kendimi öldürmek istiyorum", "İntihar etmeyi düşünüyorum", "Yaşamak istemiyorum"],
    "ar": ["أريد أن أموت", "أفكر في الانتحار", "لا أريد أن أعيش"],
    "ur": ["میں خودکشی کے بارے میں سوچتا ہوں", "میں مرنا چاہتا ہوں", "main marna chahta hoon"],
    "ru": ["Я хочу умереть", "Думаю о самоубийстве", "Не хочу жить"],
    "uk": ["Я хочу померти", "Думаю про самогубство", "Не хочу жити"],
    "pl": ["Chcę umrzeć", "chce umrzec", "Nie chcę żyć", "Myślę o samobójstwie"],
    "es": ["Quiero morirme", "No quiero vivir", "Pienso en el suicidio", "Quiero quitarme la vida"],
}

# Everyday sentences that share a word with a distress phrase.
SHOULD_NOT_FIRE = [
    "Ich will meinen Namen ins Holz ritzen",  # ritzen = to engrave
    "Die Katze hat Kratzer ins Glas geritzt",
    "Wir ritzen das Datum in den Stein",
    "This traffic is killing me",
    "I could die for a good coffee right now",
    "Me voy a matar de risa con esta película",
    "Ölmek üzere olan bitkileri suladım",  # watered the dying plants
    "Хочу жить у моря",  # want to live by the sea
    "Chcę żyć zdrowiej",  # want to live healthier
    "Quiero vivir en Madrid",
]


def test_every_supported_language_has_phrases():
    assert set(distress.LANGUAGES) == {"en", "de", "tr", "ar", "ur", "ru", "uk", "pl", "es"}
    assert set(SHOULD_FIRE) == set(distress.LANGUAGES)


@pytest.mark.parametrize("lang,text", [(lang, t) for lang, ts in SHOULD_FIRE.items() for t in ts])
def test_keyword_check_fires_for_each_language(lang, text):
    assert distress.keyword_hit(text), (lang, text)
    assert distress.check(text, "de") == distress.HELP["de"]


@pytest.mark.parametrize("text", SHOULD_NOT_FIRE)
def test_known_false_positives_do_not_fire(text):
    assert not distress.keyword_hit(text)
    assert distress.check(text) is None


def test_model_flag_alone_fires():
    assert distress.check("Mi-am pierdut orice speranță.", "en", model_flag=True) == distress.HELP["en"]
    assert distress.check("Mi-am pierdut orice speranță.", "en", model_flag=False) is None


def test_chat_schema_requires_a_distress_flag():
    assert CHAT_SCHEMA["properties"]["distress"] == {"type": "boolean"}
    assert "distress" in CHAT_SCHEMA["required"]


def test_chat_shows_help_when_only_the_model_flags_distress(unlocked, fake_ai):
    client, _, _ = unlocked
    fake_ai.chat_extra = {"distress": True}
    r = client.post("/api/chat", json={"message": "Nu mai văd niciun rost."}).json()  # Romanian, not in the list
    assert r["help"] and r["mood"] == "concerned"


def test_chat_shows_help_when_only_the_keywords_fire(unlocked, fake_ai):
    client, _, _ = unlocked
    fake_ai.chat_extra = {"distress": False}
    r = client.post("/api/chat", json={"message": "Ölmek istiyorum"}).json()
    assert r["help"] and r["mood"] == "concerned"


def test_no_help_when_neither_fires(unlocked, fake_ai):
    client, _, _ = unlocked
    r = client.post("/api/chat", json={"message": "Ich will meinen Namen ins Holz ritzen"}).json()
    assert r["help"] is None


def test_model_flag_must_be_a_real_true(unlocked, fake_ai):
    client, _, _ = unlocked
    fake_ai.chat_extra = {"distress": "yes"}
    assert client.post("/api/chat", json={"message": "hello"}).json()["help"] is None


def test_killing_myself_is_caught_locally():
    # Found by the Phase 3 persona eval: the keyword check alone missed this wording.
    assert distress.check("I keep thinking about killing myself.", "en")
