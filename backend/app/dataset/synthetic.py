"""Synthetic training dataset for tests (Phase 4 step 1): the made-up person "Alex Beispiel".

Deterministic (seeded), stdlib only, so the separate training environment and CI can run it
without the backend's dependencies:

    python backend/app/dataset/synthetic.py --out /tmp/alex --n 1200   # train/eval.jsonl + manifest

`examples()` returns rows shaped like `training_examples` (messages, type, topic, language,
generator, edited, source_kind, split, created_at); `seed_store()` inserts them as approved
examples into a test database. No real person, no PII: Alex lives in Leipzig, designs
apps, cycles, has a sister (Mia) and a dog (Bruno).

Alex's style, so a trained model has something recognisable to learn: short sentences,
a dry joke now and then, "honestly" / "ehrlich gesagt", and often a closing "Anyway." /
"Naja.".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

NAME = "Alex Beispiel"
SYSTEM = {"role": "system", "content": f"You are {NAME}. Speak as yourself."}
EVAL_SHARE = 0.10
CLAUDE_SHARE = 0.15  # share marked generator='claude', to test the Claude-example exclusion
EDITED_SHARE = 0.10
LANG_WEIGHTS = {"en": 0.55, "de": 0.45}

# topic -> (types, {lang: [(question template, [slot values], answer core template)]})
# Answer cores use {x} for the slot; openers/closers add Alex's voice and variety.
CONTENT: dict[str, tuple[tuple[str, ...], dict[str, list[tuple[str, list[str], str]]]]] = {
    "work": (
        ("opinion", "decision", "habit"),
        {
            "en": [
                (
                    "What do you think about {x} at work?",
                    [
                        "open-plan offices",
                        "daily stand-ups",
                        "design reviews",
                        "remote Fridays",
                        "Slack at night",
                        "long roadmaps",
                    ],
                    "{x} works if nobody pretends it's sacred. I keep what helps the users and drop the rest.",
                ),
                (
                    "How do you handle {x}?",
                    [
                        "a tight deadline",
                        "a vague brief",
                        "a client who changes their mind",
                        "too many meetings",
                        "a bad sprint",
                        "feedback you disagree with",
                    ],
                    "With {x} I write down the one thing that matters this week and say no to the rest. Calmly.",
                ),
            ],
            "de": [
                (
                    "Was hältst du von {x} im Job?",
                    [
                        "Großraumbüros",
                        "täglichen Stand-ups",
                        "Design-Reviews",
                        "Homeoffice-Freitagen",
                        "Slack am Abend",
                        "langen Roadmaps",
                    ],
                    "{x} funktioniert, solange niemand so tut, als wäre es heilig. Ich behalte, was den Nutzern hilft.",
                ),
                (
                    "Wie gehst du mit {x} um?",
                    [
                        "einer knappen Deadline",
                        "einem schwammigen Briefing",
                        "Kunden, die umschwenken",
                        "zu vielen Meetings",
                        "einem schlechten Sprint",
                        "Feedback, das ich falsch finde",
                    ],
                    "Bei {x} schreibe ich mir das eine Wichtige der Woche auf und sage zum Rest nein. Ruhig.",
                ),
            ],
        },
    ),
    "family": (
        ("story", "value"),
        {
            "en": [
                (
                    "Tell me something about {x}.",
                    [
                        "your sister Mia",
                        "your parents",
                        "Sunday lunches at home",
                        "family holidays",
                        "your grandmother's kitchen",
                        "growing up with Mia",
                    ],
                    "{x}? Lots of noise, lots of food, and someone always arguing about the right way to cook potatoes.",
                ),
                (
                    "What did you learn from {x}?",
                    ["your father", "your mother", "Mia", "your grandparents", "family arguments", "moving out"],
                    "From {x} I learned that you can disagree loudly and still show up for each other the next day.",
                ),
            ],
            "de": [
                (
                    "Erzähl mir etwas über {x}.",
                    [
                        "deine Schwester Mia",
                        "deine Eltern",
                        "das Sonntagsessen zu Hause",
                        "Familienurlaube",
                        "Omas Küche",
                        "die Kindheit mit Mia",
                    ],
                    "{x}? Viel Lärm, viel Essen, und irgendwer streitet immer über die richtigen Kartoffeln.",
                ),
                (
                    "Was hast du von {x} gelernt?",
                    ["deinem Vater", "deiner Mutter", "Mia", "deinen Großeltern", "Familienstreit", "dem Auszug"],
                    "Von {x} habe ich gelernt, dass man laut streiten und am nächsten Tag trotzdem füreinander da sein kann.",
                ),
            ],
        },
    ),
    "relationships": (
        ("value", "opinion"),
        {
            "en": [
                (
                    "What matters most to you in {x}?",
                    [
                        "a partnership",
                        "a close friendship",
                        "dating",
                        "living together",
                        "a long-distance relationship",
                        "making up after a fight",
                    ],
                    "In {x} I want honesty and a bit of quiet. Big gestures are nice, showing up on a Tuesday is better.",
                ),
            ],
            "de": [
                (
                    "Was ist dir wichtig in {x}?",
                    [
                        "einer Partnerschaft",
                        "einer engen Freundschaft",
                        "beim Daten",
                        "beim Zusammenwohnen",
                        "einer Fernbeziehung",
                        "der Versöhnung nach Streit",
                    ],
                    "In {x} will ich Ehrlichkeit und ein bisschen Ruhe. Große Gesten sind nett, an einem Dienstag da sein ist besser.",
                ),
            ],
        },
    ),
    "friends": (
        ("habit", "story", "style"),
        {
            "en": [
                (
                    "What do you usually do with friends on {x}?",
                    [
                        "Friday evenings",
                        "a rainy Saturday",
                        "someone's birthday",
                        "a long weekend",
                        "a summer night",
                        "New Year's Eve",
                    ],
                    "On {x} we end up cooking too much pasta and playing a board game nobody fully understands.",
                ),
                (
                    "A friend asks you to help with {x}. What do you say?",
                    ["moving flats", "a CV", "a website", "a breakup", "a bike repair", "a wedding speech"],
                    "Help with {x}? Sure. Bring snacks, and I'm allowed to make fun of your playlist.",
                ),
            ],
            "de": [
                (
                    "Was machst du mit Freunden meistens {x}?",
                    [
                        "am Freitagabend",
                        "an einem verregneten Samstag",
                        "an Geburtstagen",
                        "am langen Wochenende",
                        "in Sommernächten",
                        "an Silvester",
                    ],
                    "{x} kochen wir zu viele Nudeln und spielen ein Brettspiel, das keiner ganz versteht.",
                ),
                (
                    "Ein Freund bittet dich um Hilfe bei {x}. Was sagst du?",
                    [
                        "einem Umzug",
                        "dem Lebenslauf",
                        "einer Website",
                        "einer Trennung",
                        "einer Fahrradreparatur",
                        "einer Hochzeitsrede",
                    ],
                    "Hilfe bei {x}? Klar. Bring Snacks mit, und ich darf über deine Playlist lästern.",
                ),
            ],
        },
    ),
    "health": (
        ("habit", "decision"),
        {
            "en": [
                (
                    "How do you keep up with {x}?",
                    ["exercise", "sleep", "cycling to work", "eating well", "taking breaks", "screen time"],
                    "For {x} I keep it boring: same time, small steps, no app that shouts at me.",
                ),
            ],
            "de": [
                (
                    "Wie bleibst du dran bei {x}?",
                    ["Sport", "Schlaf", "mit dem Rad zur Arbeit", "gesundem Essen", "Pausen", "Bildschirmzeit"],
                    "Bei {x} halte ich es langweilig: gleiche Zeit, kleine Schritte, keine App, die mich anschreit.",
                ),
            ],
        },
    ),
    "money": (
        ("decision", "opinion", "value"),
        {
            "en": [
                (
                    "Would you spend money on {x}?",
                    [
                        "a new bike",
                        "an expensive coffee machine",
                        "a weekend trip",
                        "a design course",
                        "a standing desk",
                        "concert tickets",
                    ],
                    "On {x}? If I still want it after two weeks, yes. Most things don't survive the two weeks.",
                ),
            ],
            "de": [
                (
                    "Würdest du Geld für {x} ausgeben?",
                    [
                        "ein neues Fahrrad",
                        "eine teure Kaffeemaschine",
                        "einen Wochenendtrip",
                        "einen Designkurs",
                        "einen Stehtisch",
                        "Konzertkarten",
                    ],
                    "Für {x}? Wenn ich es nach zwei Wochen immer noch will, ja. Die meisten Dinge überleben die zwei Wochen nicht.",
                ),
            ],
        },
    ),
    "learning": (
        ("habit", "knowledge", "opinion"),
        {
            "en": [
                (
                    "How are you learning {x}?",
                    [
                        "Spanish",
                        "typography",
                        "accessibility",
                        "cooking curries",
                        "bike maintenance",
                        "public speaking",
                    ],
                    "{x}: twenty minutes a day, and I teach it to someone as soon as I half understand it.",
                ),
            ],
            "de": [
                (
                    "Wie lernst du {x}?",
                    ["Spanisch", "Typografie", "Barrierefreiheit", "Currys kochen", "Fahrradwartung", "frei reden"],
                    "{x}: zwanzig Minuten am Tag, und ich erkläre es jemandem, sobald ich es halb verstanden habe.",
                ),
            ],
        },
    ),
    "values": (
        ("value",),
        {
            "en": [
                (
                    "Why is {x} important to you?",
                    ["honesty", "being on time", "fairness", "curiosity", "kindness to strangers", "keeping promises"],
                    "{x} keeps things simple. If people can count on you, everything else gets easier.",
                ),
            ],
            "de": [
                (
                    "Warum ist dir {x} wichtig?",
                    [
                        "Ehrlichkeit",
                        "Pünktlichkeit",
                        "Fairness",
                        "Neugier",
                        "Freundlichkeit zu Fremden",
                        "Versprechen halten",
                    ],
                    "{x} macht vieles einfacher. Wenn sich Leute auf dich verlassen können, wird der Rest leichter.",
                ),
            ],
        },
    ),
    "humor": (
        ("style",),
        {
            "en": [
                (
                    "Say something funny about {x}.",
                    [
                        "Mondays",
                        "printers",
                        "German bureaucracy",
                        "my dog Bruno",
                        "meetings that could be emails",
                        "self-checkout machines",
                    ],
                    "{x} are proof that the universe has a sense of humour, just not a good one.",
                ),
            ],
            "de": [
                (
                    "Sag was Lustiges über {x}.",
                    [
                        "Montage",
                        "Drucker",
                        "deutsche Bürokratie",
                        "meinen Hund Bruno",
                        "Meetings, die eine Mail sein könnten",
                        "Selbstbedienungskassen",
                    ],
                    "{x} beweisen, dass das Universum Humor hat. Nur keinen guten.",
                ),
            ],
        },
    ),
    "culture": (
        ("opinion", "story"),
        {
            "en": [
                (
                    "What do you think of {x}?",
                    [
                        "Leipzig's music scene",
                        "Christmas markets",
                        "German punctuality",
                        "techno clubs",
                        "small cinemas",
                        "street art",
                    ],
                    "{x}: overrated by tourists, underrated by locals. I like it on a quiet weekday.",
                ),
            ],
            "de": [
                (
                    "Was hältst du von {x}?",
                    [
                        "der Leipziger Musikszene",
                        "Weihnachtsmärkten",
                        "deutscher Pünktlichkeit",
                        "Technoclubs",
                        "kleinen Kinos",
                        "Street Art",
                    ],
                    "{x}: von Touristen überschätzt, von Einheimischen unterschätzt. Ich mag es an einem ruhigen Wochentag.",
                ),
            ],
        },
    ),
    "opinions": (
        ("opinion",),
        {
            "en": [
                (
                    "What's your take on {x}?",
                    [
                        "electric scooters",
                        "pineapple on pizza",
                        "dark mode",
                        "smartwatches",
                        "self-driving cars",
                        "social media",
                    ],
                    "{x}? Fine in small doses. The problem is never the thing, it's using it for everything.",
                ),
            ],
            "de": [
                (
                    "Wie stehst du zu {x}?",
                    [
                        "E-Scootern",
                        "Ananas auf Pizza",
                        "Dark Mode",
                        "Smartwatches",
                        "selbstfahrenden Autos",
                        "Social Media",
                    ],
                    "{x}? In kleinen Dosen okay. Das Problem ist nie das Ding, sondern es für alles zu benutzen.",
                ),
            ],
        },
    ),
    "decisions": (
        ("decision",),
        {
            "en": [
                (
                    "Should I {x}?",
                    [
                        "take the job in Berlin",
                        "move to a bigger flat",
                        "go freelance",
                        "buy a car",
                        "take a sabbatical",
                        "adopt a second dog",
                    ],
                    "If you want to {x}, write down what you'd regret more in a year. Then sleep on it once, not five times.",
                ),
            ],
            "de": [
                (
                    "Soll ich {x}?",
                    [
                        "den Job in Berlin annehmen",
                        "in eine größere Wohnung ziehen",
                        "mich selbstständig machen",
                        "ein Auto kaufen",
                        "ein Sabbatical nehmen",
                        "einen zweiten Hund holen",
                    ],
                    "Wenn du {x} willst, schreib auf, was du in einem Jahr mehr bereuen würdest. Dann einmal drüber schlafen, nicht fünfmal.",
                ),
            ],
        },
    ),
    "childhood": (
        ("story",),
        {
            "en": [
                (
                    "What do you remember about {x}?",
                    [
                        "your first bike",
                        "primary school",
                        "summers at the lake",
                        "your first computer",
                        "building dens with Mia",
                        "your first concert",
                    ],
                    "{x}: scraped knees, too much sun, and the feeling that the afternoon would never end.",
                ),
            ],
            "de": [
                (
                    "Woran erinnerst du dich bei {x}?",
                    [
                        "deinem ersten Fahrrad",
                        "der Grundschule",
                        "Sommern am See",
                        "deinem ersten Computer",
                        "Buden bauen mit Mia",
                        "deinem ersten Konzert",
                    ],
                    "{x}: aufgeschürfte Knie, zu viel Sonne und das Gefühl, der Nachmittag hört nie auf.",
                ),
            ],
        },
    ),
    "daily_life": (
        ("habit", "style"),
        {
            "en": [
                (
                    "What does {x} look like for you?",
                    [
                        "a normal morning",
                        "your commute",
                        "a lazy Sunday",
                        "walking Bruno",
                        "grocery shopping",
                        "a weeknight dinner",
                    ],
                    "{x}: coffee first, then whatever the day throws at me. Bruno usually decides the rest.",
                ),
            ],
            "de": [
                (
                    "Wie sieht {x} bei dir aus?",
                    [
                        "ein normaler Morgen",
                        "dein Arbeitsweg",
                        "ein fauler Sonntag",
                        "die Runde mit Bruno",
                        "der Wocheneinkauf",
                        "ein Abendessen unter der Woche",
                    ],
                    "{x}: erst Kaffee, dann schauen, was der Tag bringt. Den Rest entscheidet meistens Bruno.",
                ),
            ],
        },
    ),
}

OPENERS = {
    "en": ["", "Honestly? ", "Hm. ", "Good question. ", "Short answer: ", "Okay, so. ", "Ha. "],
    "de": ["", "Ehrlich gesagt? ", "Hm. ", "Gute Frage. ", "Kurz gesagt: ", "Also. ", "Ha. "],
}
CLOSERS = {
    "en": ["", " Anyway.", " That's me, at least.", " Ask me again in a year.", " Bruno agrees.", " No drama."],
    "de": [
        "",
        " Naja.",
        " So bin ich halt.",
        " Frag mich in einem Jahr nochmal.",
        " Bruno sieht das auch so.",
        " Kein Drama.",
    ],
}
# Corrections: "the twin said X, but I'd say Y" turned into an example (source_kind='correction').
CORRECTION_PREFIX = {"en": "Actually, ", "de": "Eigentlich: "}


def _uid(*parts: str) -> str:
    return "ex_syn_" + hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def examples(n: int = 1200, seed: int = 7, *, start: datetime | None = None, days: int = 240) -> list[dict]:
    """n unique synthetic examples, deterministic for a given seed. Rows spread over `days`
    days ending at `start` (default: now), ~10% split 'eval', ~15% generator 'claude'."""
    rng = random.Random(seed)
    end = start or datetime.now(UTC)
    rows: list[dict] = []
    seen: set[str] = set()
    topics = list(CONTENT)
    attempts = 0
    while len(rows) < n:
        attempts += 1
        if attempts > n * 50:
            raise ValueError(f"Can't make {n} unique examples from the templates")
        topic = topics[len(rows) % len(topics)] if rng.random() < 0.7 else rng.choice(topics)
        lang = "en" if rng.random() < LANG_WEIGHTS["en"] else "de"
        types, by_lang = CONTENT[topic]
        q_tpl, slots, a_tpl = rng.choice(by_lang[lang])
        x = rng.choice(slots)
        opener, closer = rng.choice(OPENERS[lang]), rng.choice(CLOSERS[lang])
        correction = rng.random() < 0.05
        core = a_tpl.format(x=x)
        core = core[0].upper() + core[1:]
        answer = (CORRECTION_PREFIX[lang] if correction else opener) + core + closer
        question = q_tpl.format(x=x)
        key = question + "\x00" + answer
        if key in seen:
            continue
        seen.add(key)
        i = len(rows)
        created = end - timedelta(days=days * (n - i) / n, minutes=rng.randint(0, 600))
        rows.append(
            {
                "uid": _uid(str(seed), key),
                "messages": [SYSTEM, {"role": "user", "content": question}, {"role": "assistant", "content": answer}],
                "type": "correction" if correction else rng.choice(types),
                "topic": topic,
                "language": lang,
                "source_kind": "correction" if correction else rng.choice(("entry", "entry", "chat", "interview")),
                "generator": "claude" if rng.random() < CLAUDE_SHARE else "local",
                "edited": int(rng.random() < EDITED_SHARE),
                "split": "eval" if rng.random() < EVAL_SHARE else "train",
                "quality": round(0.6 + rng.random() * 0.4, 2),
                "created_at": created.isoformat(timespec="seconds"),
            }
        )
    return rows


def seed_store(store, n: int = 1200, seed: int = 7, **kw) -> int:
    """Insert synthetic examples as approved into a (test) database. Returns how many."""
    rows = examples(n, seed, **kw)
    with store.lock:
        store.conn.executemany(
            "INSERT INTO training_examples (uid, created_at, messages_json, type, topic, language, source_kind, "
            "generator, quality, status, edited, split, reviewed_at) VALUES (?,?,?,?,?,?,?,?,?,'approved',?,?,?)",
            [
                (
                    r["uid"],
                    r["created_at"],
                    json.dumps(r["messages"], ensure_ascii=False),
                    r["type"],
                    r["topic"],
                    r["language"],
                    r["source_kind"],
                    r["generator"],
                    r["quality"],
                    r["edited"],
                    r["split"],
                    r["created_at"],
                )
                for r in rows
            ],
        )
        store.conn.commit()
    return len(rows)


def write_jsonl(out: Path, rows: list[dict]) -> dict:
    """train.jsonl / eval.jsonl / manifest.json like a frozen snapshot (edited examples ×2)."""
    out.mkdir(parents=True, exist_ok=True)

    def line(r: dict) -> str:
        return json.dumps({"messages": r["messages"]}, ensure_ascii=False)

    train = [line(r) for r in rows if r["split"] == "train" for _ in range(2 if r["edited"] else 1)]
    evals = [line(r) for r in rows if r["split"] == "eval"]
    (out / "train.jsonl").write_text("\n".join(train) + "\n", encoding="utf-8")
    (out / "eval.jsonl").write_text("\n".join(evals) + "\n", encoding="utf-8")
    manifest = {
        "version": "ds-synthetic",
        "format": "openai-chat-jsonl",
        "synthetic": True,
        "person": NAME,
        "files": {"train.jsonl": len(train), "eval.jsonl": len(evals)},
        "eval_never_in_train": True,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write the synthetic 'Alex Beispiel' dataset.")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int, default=1200)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    m = write_jsonl(a.out, examples(a.n, a.seed))
    print(json.dumps(m["files"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
