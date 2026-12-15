"""Third parties become roles (Phase 2 spec 2.3): "Lena said…" -> "my sister said…".

The names come from the memory: people facts such as `me – has_sister – Lena` or
`me – knows – Sara (colleague)`. The generator also asks the model to use roles; this
local pass is the safety net, and the quality check rejects any example that still
contains a known third-party name.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ROLE_WORDS = {
    "sister", "brother", "mother", "father", "mom", "dad", "mum", "son", "daughter", "wife", "husband",
    "partner", "girlfriend", "boyfriend", "friend", "colleague", "boss", "manager", "neighbor", "neighbour",
    "cousin", "aunt", "uncle", "grandmother", "grandfather", "grandma", "grandpa", "roommate", "flatmate",
    "teacher", "doctor", "coworker", "child", "kid", "fiance", "fiancee",
    "schwester", "bruder", "mutter", "vater", "mama", "papa", "sohn", "tochter", "frau", "mann", "freund",
    "freundin", "kollege", "kollegin", "chef", "chefin", "nachbar", "nachbarin", "cousine", "tante", "onkel",
    "oma", "opa", "mitbewohner", "mitbewohnerin", "lehrer", "lehrerin", "arzt", "ärztin",
}  # fmt: skip
GERMAN_ROLES = {w for w in ROLE_WORDS if not w.isascii() or w in {
    "schwester", "bruder", "mutter", "vater", "mama", "papa", "sohn", "tochter", "frau", "mann", "freund",
    "freundin", "kollege", "kollegin", "chef", "chefin", "nachbar", "nachbarin", "cousine", "tante", "onkel",
    "oma", "opa", "mitbewohner", "mitbewohnerin", "lehrer", "lehrerin"}}  # fmt: skip
GERMAN_FEMININE = {
    "schwester", "mutter", "tochter", "frau", "freundin", "kollegin", "chefin", "nachbarin", "cousine", "tante",
    "oma", "mama", "mitbewohnerin", "lehrerin", "ärztin",
}  # fmt: skip
# English role (as stored in facts) -> German noun, for German text.
ROLE_DE = {
    "sister": "schwester", "brother": "bruder", "mother": "mutter", "father": "vater", "mom": "mama", "mum": "mama",
    "dad": "papa", "son": "sohn", "daughter": "tochter", "wife": "frau", "husband": "mann", "friend": "freund",
    "girlfriend": "freundin", "boyfriend": "freund", "colleague": "kollege", "coworker": "kollege", "boss": "chef",
    "manager": "chef", "neighbor": "nachbar", "neighbour": "nachbar", "aunt": "tante", "uncle": "onkel",
    "grandmother": "oma", "grandma": "oma", "grandfather": "opa", "grandpa": "opa", "roommate": "mitbewohner",
    "flatmate": "mitbewohner", "teacher": "lehrer", "doctor": "arzt", "partner": "partner",
}  # fmt: skip
NOT_NAMES = {"me", "i", "ich", "myself", "work", "home", "it", "my", "mein", "meine"}


@dataclass(frozen=True)
class Person:
    name: str
    role: str  # "sister", "colleague", "" (unknown)

    def phrase(self, language: str = "en") -> str:
        if not self.role:
            return "jemand, den ich kenne" if language == "de" else "someone I know"
        if language == "de" or self.role in GERMAN_ROLES:
            role = ROLE_DE.get(self.role, self.role)
            return f"meine {role.capitalize()}" if role in GERMAN_FEMININE else f"mein {role.capitalize()}"
        return f"my {self.role}"


def _role_from(relation: str, obj: str) -> tuple[str, str]:
    """('Lena', 'sister') from relation has_sister / object 'Lena (sister)' / 'Sara, colleague'."""
    name, role = obj.strip(), ""
    m = re.match(r"^(.*?)\s*[\(,]\s*(?:my |meine? )?([\wäöüß ]+?)\)?\s*$", obj.strip())
    if m and m.group(2).lower() in ROLE_WORDS:
        name, role = m.group(1).strip(), m.group(2).lower()
    else:
        m2 = re.match(r"^(?:has|is|my)_(\w+?)(?:_is|_named)?$", relation)
        if m2 and m2.group(1).replace("_", " ") in ROLE_WORDS:
            role = m2.group(1)
    return name, role


def people_from_facts(facts: list[dict]) -> list[Person]:
    out: dict[str, Person] = {}
    for f in facts:
        if f.get("status") == "rejected":
            continue
        topic, subj = f.get("topic"), (f.get("subject") or "").strip()
        if topic != "people" and not re.match(r"^(has|is|my)_", f.get("relation") or ""):
            continue
        name, role = _role_from(f.get("relation") or "", f.get("object") or "")
        if subj.lower() not in ("me", "i") and subj.lower() not in NOT_NAMES:
            # e.g. "Lena – is – my sister": the subject is the person.
            name, role = subj, role or _role_from("", f.get("object") or "")[1]
        name = name.strip()
        if not _looks_like_name(name):
            continue
        out.setdefault(name.lower(), Person(name, role))
    return sorted(out.values(), key=lambda p: -len(p.name))  # longest first: "Anna Maria" before "Anna"


def _looks_like_name(s: str) -> bool:
    return bool(s) and len(s) <= 40 and s[0].isupper() and s.lower() not in NOT_NAMES and len(s.split()) <= 3


def anonymize(text: str, people: list[Person], language: str = "en") -> str:
    for p in people:
        pattern = re.compile(rf"(?<![\wäöüß]){re.escape(p.name)}(?![\wäöüß])")
        # "my sister Lena" -> "my sister" (avoid "my sister my sister")
        if p.role:
            role_then_name = (
                rf"(?i)\b(my|mein|meine|meiner|meinem|meinen)\s+({re.escape(p.role)})\s+{re.escape(p.name)}\b"
            )
            text = re.sub(role_then_name, r"\1 \2", text)
        text = pattern.sub(p.phrase(language), text)
    return text


def names_left(text: str, people: list[Person]) -> list[str]:
    return [p.name for p in people if re.search(rf"(?<![\wäöüß]){re.escape(p.name)}(?![\wäöüß])", text)]
