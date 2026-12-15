"""Redaction filter applied to everything before it leaves the computer.

Sensitive values are replaced with placeholders such as [IBAN_1]; the mapping
stays local and placeholders in the model's reply are restored on this machine.
One Redactor instance is used per AI request so the same value always gets the
same placeholder across the system prompt, memories and messages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CATEGORIES = ("iban", "card", "password", "tax_id", "email", "phone", "address")
LABELS = {
    "iban": "IBAN",
    "card": "CARD",
    "password": "PASSWORD",
    "tax_id": "TAX_ID",
    "email": "EMAIL",
    "phone": "PHONE",
    "address": "ADDRESS",
}


def _iban_ok(s: str) -> bool:
    s = re.sub(r"\s", "", s).upper()
    if not (15 <= len(s) <= 34):
        return False
    rearranged = s[4:] + s[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(digits) % 97 == 1


def _luhn_ok(s: str) -> bool:
    digits = [int(c) for c in re.sub(r"\D", "", s)]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_STREET_SUFFIX = r"(?:straße|strasse|str\.|weg|allee|platz|gasse|ring|damm|ufer|chaussee)"

# (category, pattern, group-to-replace, validator)
_RULES: list[tuple[str, re.Pattern, int, object]] = [
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b"), 0, _iban_ok),
    ("card", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), 0, _luhn_ok),
    (
        "password",
        re.compile(
            r"(?i)\b(?:password|passwort|kennwort|passcode|pwd|pin)\b\s*(?:is|ist|lautet|=|:)?\s*[\"']?([^\s\"',;]{3,})"
        ),
        1,
        None,
    ),
    (
        "tax_id",
        re.compile(r"\b(?:DE\d{9}|\d{3}-\d{2}-\d{4}|\d{2,3}/\d{3,4}/\d{4,5}|\d{2} ?\d{3} ?\d{3} ?\d{3})\b"),
        0,
        None,
    ),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), 0, None),
    (
        "phone",
        re.compile(
            r"(?<![\w/])(?:\+|00)\d{1,3}[\s\-/]?(?:\(0\)\s?)?\d(?:[\s\-/]?\d){5,13}\b"
            r"|(?<![\w/])0\d{2,5}[\s\-/]?\d(?:[\s\-]?\d){4,10}\b"
        ),
        0,
        None,
    ),
    (
        "address",
        re.compile(
            rf"(?i)\b[A-ZÄÖÜa-zäöüß][\wäöüß\-]*{_STREET_SUFFIX}\s+\d+\s?[a-z]?\b"
            rf"|\b[A-ZÄÖÜa-zäöüß][\wäöüß\-]*\s(?:Straße|Strasse|Weg|Allee|Platz|Gasse|Ring)\s+\d+\s?[a-z]?\b"
            r"|\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}(?:Street|St\.|Avenue|Ave\.?|Road|Rd\.?|Lane|Ln\.?|Drive|Dr\.?|Boulevard|Blvd\.?)"
            r"|\b\d{5}\s+[A-ZÄÖÜ][a-zäöüß]+(?:\s(?:am|an der)\s[A-ZÄÖÜ][a-zäöüß]+)?\b"
        ),
        0,
        None,
    ),
]

# Public help lines used in our own prompts; never masked.
PUBLIC_VALUES = {"0800 111 0 111", "0800 111 0 222", "112"}

_PLACEHOLDER = re.compile(r"\[(?:" + "|".join(LABELS.values()) + r")_\d+\]")


@dataclass
class Redactor:
    allowed: frozenset[str] = frozenset()
    mapping: dict[str, str] = field(default_factory=dict)  # placeholder -> original
    _reverse: dict[tuple[str, str], str] = field(default_factory=dict)
    _counts: dict[str, int] = field(default_factory=dict)

    def _placeholder(self, cat: str, value: str) -> str:
        key = (cat, value)
        if key in self._reverse:
            return self._reverse[key]
        self._counts[cat] = self._counts.get(cat, 0) + 1
        ph = f"[{LABELS[cat]}_{self._counts[cat]}]"
        self._reverse[key] = ph
        self.mapping[ph] = value
        return ph

    def redact(self, text: str) -> str:
        if not text:
            return text
        for cat, pattern, group, validator in _RULES:
            if cat in self.allowed:
                continue

            def repl(m: re.Match, cat=cat, group=group, validator=validator) -> str:
                value = m.group(group)
                if value in PUBLIC_VALUES or _PLACEHOLDER.fullmatch(value) or (validator and not validator(value)):
                    return m.group(0)
                ph = self._placeholder(cat, value)
                if group == 0:
                    return ph
                start, end = m.span(group)
                s0 = m.start(0)
                full = m.group(0)
                return full[: start - s0] + ph + full[end - s0 :]

            text = pattern.sub(repl, text)
        return text

    def restore(self, text: str) -> str:
        if not text or not self.mapping:
            return text
        return _PLACEHOLDER.sub(lambda m: self.mapping.get(m.group(0), m.group(0)), text)

    @property
    def counts(self) -> dict[str, int]:
        return dict(self._counts)
