"""Synthetic documents for "Alex Beispiel" (Phase 5 tests). Generated in code, never real."""

from __future__ import annotations

import io
import zipfile
from email.message import EmailMessage

MIETVERTRAG = (
    "Mietvertrag fuer Wohnraum. Vermieter: Hausverwaltung Beispiel GmbH. Mieter: Alex Beispiel. "
    "Mietbeginn 01.04.2026. Kaltmiete 780 EUR monatlich. Kuendigungsfrist drei Monate."
)
AUFENTHALT = (
    "Aufenthaltstitel. Name: Alex Beispiel. Gueltig bis 15.09.2027. Ausstellende Behoerde: Stadt Beispielstadt."
)
FINANZAMT = (
    "Finanzamt Beispielstadt. Sehr geehrte Frau Beispiel, bitte reichen Sie die fehlenden Belege "
    "bis zum 15.03.2027 ein. Steuernummer siehe oben."
)


def pdf(text: str) -> bytes:
    """A one-page PDF with a real text layer."""
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    lines = [safe[i : i + 80] for i in range(0, len(safe), 80)]
    ops = "BT /F1 10 Tf 40 800 Td 12 TL " + " ".join(f"({ln}) Tj T*" for ln in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(ops)} >>\nstream\n{ops}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def docx(text: str) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in text.split(". "))
    xml = (
        '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def odt(text: str) -> bytes:
    xml = (
        '<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text>'
        f"<text:p>{text}</text:p></office:text></office:body></office:document-content>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("content.xml", xml)
    return buf.getvalue()


def eml(subject: str, body: str) -> bytes:
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject, "amt@beispiel.example", "alex@beispiel.example"
    m.set_content(body)
    return bytes(m)
