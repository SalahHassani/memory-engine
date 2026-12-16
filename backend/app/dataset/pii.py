"""PII / secret scanner for training examples (Phase 2 spec section 9).

Runs on every example when it is generated, before approval and before export.
Export is blocked while any example still has a finding of a *blocking* kind
(IBAN, card, ID numbers, passwords, API keys). Leftover redaction placeholders such
as [EMAIL_1] also count: they mean something was masked and must not be trained on.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.security.redaction import _PLACEHOLDER, _iban_ok, _luhn_ok

BLOCKING = {"iban", "card", "tax_id", "id_number", "password", "api_key", "placeholder"}


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int
    preview: str  # masked, safe to show and log

    def as_dict(self) -> dict:
        return {"kind": self.kind, "start": self.start, "end": self.end, "preview": self.preview}


def _mask(value: str) -> str:
    v = value.strip()
    if len(v) <= 4:
        return "•" * len(v)
    return v[:2] + "•" * (len(v) - 4) + v[-2:]


def steuer_id_ok(value: str) -> bool:
    """German tax ID (Steuerliche Identifikationsnummer): 11 digits, ISO 7064 MOD 11,10 check digit."""
    d = re.sub(r"\D", "", value)
    if len(d) != 11 or d[0] == "0":
        return False
    product = 10
    for c in d[:10]:
        s = (int(c) + product) % 10 or 10
        product = (s * 2) % 11
    check = 11 - product
    return (0 if check == 10 else check) == int(d[10])


_ID_CARD_CHARS = "CFGHJKLMNPRTVWXYZ0123456789"


def id_card_ok(value: str) -> bool:
    """German ID card / passport number (9 chars + check digit, weights 7-3-1)."""
    v = value.upper()
    if len(v) != 10 or any(c not in _ID_CARD_CHARS for c in v[:9]) or not v[9].isdigit():
        return False
    if not any(c.isalpha() for c in v[:9]):
        return False
    weights = (7, 3, 1)
    total = sum((int(c) if c.isdigit() else ord(c) - 55) * weights[i % 3] for i, c in enumerate(v[:9]))
    return total % 10 == int(v[9])


_RULES: list[tuple[str, re.Pattern, int, object]] = [
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b"), 0, _iban_ok),
    ("card", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), 0, _luhn_ok),
    ("tax_id", re.compile(r"\b\d{2} ?\d{3} ?\d{3} ?\d{3}\b"), 0, steuer_id_ok),
    ("tax_id", re.compile(r"\b\d{2,3}/\d{3,4}/\d{4,5}\b"), 0, None),  # Steuernummer
    ("tax_id", re.compile(r"\bDE\d{9}\b"), 0, None),  # USt-IdNr.
    ("id_number", re.compile(r"\b[CFGHJKLMNPRTVWXYZ0-9]{9}\d\b"), 0, id_card_ok),
    (
        "password",
        re.compile(
            r"(?i)\b(?:password|passwort|kennwort|passcode|pwd|pin|pw)\b\s*(?:is|ist|lautet|=|:)\s*[\"']?([^\s\"',;]{3,})"
        ),
        1,
        None,
    ),
    (
        "api_key",
        re.compile(
            r"\b(?:sk-ant-[A-Za-z0-9_\-]{8,}|sk-(?:proj-)?[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{30,}"
            r"|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{35}|xox[abpr]-[A-Za-z0-9\-]{10,}"
            r"|glpat-[A-Za-z0-9_\-]{20})"
        ),
        0,
        None,
    ),
    (
        "api_key",
        re.compile(r"(?i)\b(?:api[_ -]?key|secret|token)\b\s*(?:is|ist|=|:)\s*[\"']?([A-Za-z0-9_\-]{16,})"),
        1,
        None,
    ),
    ("placeholder", _PLACEHOLDER, 0, None),
]


def scan(text: str) -> list[Finding]:
    """All findings in `text`, best-first by position, overlaps removed."""
    out: list[Finding] = []
    for kind, pattern, group, validator in _RULES:
        for m in pattern.finditer(text or ""):
            value = m.group(group)
            if validator and not validator(value):  # type: ignore[operator]
                continue
            start, end = m.span(group)
            if any(f.start < end and start < f.end for f in out):
                continue
            out.append(Finding(kind, start, end, _mask(value)))
    return sorted(out, key=lambda f: f.start)


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.kind in BLOCKING]


def scan_messages(messages: list[dict]) -> list[dict]:
    """Findings across an example's messages: [{role, kind, preview}]."""
    found = []
    for m in messages:
        for f in scan(m.get("content", "")):
            found.append({"role": m.get("role"), "kind": f.kind, "preview": f.preview})
    return found
