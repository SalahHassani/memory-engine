"""Text extraction from documents (Phase 5 spec section 3), run in an isolated process.

Formats: PDF (text layer; pages without text go through OCR when `pdftoppm` and
`tesseract` are installed), DOCX, ODT, TXT/MD/RTF/CSV, EML, JPG/PNG (OCR). Nothing is
executed and nothing is fetched. The parent only gets JSON back."""

from __future__ import annotations

import email
import email.policy
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

MAX_TEXT = 2_000_000
MEMORY_LIMIT = 1024 * 1024 * 1024
CPU_SECONDS = 120
WALL_SECONDS = 180
OCR_LANGS = "deu+eng"
BACKEND_ROOT = str(Path(__file__).resolve().parents[2])
CHILD = "import sys; sys.path.insert(0, sys.argv[1]); from app.files.extract import child_main; child_main()"


class ExtractError(Exception):
    pass


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _ocr_image(data: bytes, langs: str = OCR_LANGS) -> str:
    if not ocr_available():
        return ""
    proc = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", langs], input=data, capture_output=True, timeout=90, check=False
    )
    return proc.stdout.decode("utf-8", "replace")


def _ocr_pdf_page(data: bytes, page: int) -> str:
    if not (ocr_available() and shutil.which("pdftoppm")):
        return ""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        subprocess.run(
            ["pdftoppm", "-r", "200", "-png", "-f", str(page), "-l", str(page), str(src), str(Path(tmp) / "p")],
            capture_output=True, timeout=60, check=False,
        )  # fmt: skip
        pngs = sorted(Path(tmp).glob("p*.png"))
        return _ocr_image(pngs[0].read_bytes()) if pngs else ""


def _pdf(data: bytes) -> dict[str, Any]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages, ocr_used, needs_ocr = [], False, False
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if len(text) < 20:  # scanned page
            ocr = _ocr_pdf_page(data, i).strip()
            if ocr:
                text, ocr_used = ocr, True
            else:
                needs_ocr = True
        pages.append(text)
    title = (reader.metadata.title if reader.metadata else None) or ""
    return {"text": "\n\f".join(pages), "pages": len(pages), "ocr": ocr_used, "needs_ocr": needs_ocr, "title": title}


def _xml_text(xml: bytes, para_tag: str) -> str:
    root = ElementTree.fromstring(xml)
    out = []
    for el in root.iter():
        if el.tag.endswith(para_tag):
            out.append("".join(t for t in el.itertext()).strip())
    return "\n".join(x for x in out if x)


def _office(data: bytes, member: str, para_tag: str) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info = z.getinfo(member)
        if info.file_size > 50 * 1024 * 1024:  # zip bomb guard
            raise ExtractError("The document is too large.")
        return {"text": _xml_text(z.read(member), para_tag), "pages": None}


def _plain(data: bytes) -> dict[str, Any]:
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return {"text": data.decode(enc)}
        except UnicodeDecodeError:
            continue
    return {"text": data.decode("utf-8", "replace")}


def _eml(data: bytes) -> dict[str, Any]:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body is not None else ""
    if body is not None and body.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    subject = str(msg.get("subject") or "")
    return {"text": f"{subject}\n\n{text}".strip(), "title": subject}


def extract_bytes(name: str, data: bytes) -> dict[str, Any]:
    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        out = _pdf(data)
    elif ext == ".docx":
        out = _office(data, "word/document.xml", "}p")
    elif ext == ".odt":
        out = _office(data, "content.xml", "}p")
    elif ext in (".txt", ".md", ".markdown", ".rtf", ".csv"):
        out = _plain(data)
    elif ext == ".eml":
        out = _eml(data)
    elif ext in (".jpg", ".jpeg", ".png"):
        text = _ocr_image(data)
        out = {"text": text, "ocr": bool(text), "needs_ocr": not ocr_available()}
    else:
        raise ExtractError("Unsupported file type.")
    text = re.sub(r"[ \t]+", " ", out.get("text") or "").strip()[:MAX_TEXT]
    return {"pages": None, "ocr": False, "needs_ocr": False, "title": "", **out, "text": text}


def child_main() -> None:
    try:
        import resource

        for res, val in ((resource.RLIMIT_AS, MEMORY_LIMIT), (resource.RLIMIT_CPU, CPU_SECONDS)):
            try:
                resource.setrlimit(res, (val, val))
            except (ValueError, OSError):
                pass
    except ImportError:
        pass
    stdin = sys.stdin.buffer
    header = json.loads(stdin.readline())
    data = stdin.read()
    try:
        out: dict[str, Any] = {"status": "ok", "payload": extract_bytes(header["name"], data)}
    except MemoryError:
        out = {"status": "error", "payload": "The file is too large to read."}
    except Exception as exc:  # noqa: BLE001 - a broken file must never crash the app
        out = {"status": "error", "payload": f"Could not read the file ({exc.__class__.__name__})."}
    sys.stdout.write(json.dumps(out))
    sys.stdout.flush()


def extract_isolated(name: str, data: bytes, timeout: float = WALL_SECONDS) -> dict[str, Any]:
    """Extract in a fresh `python -I` process with memory/CPU limits and a time-out."""
    stdin = json.dumps({"name": name}).encode() + b"\n" + data
    try:
        proc = subprocess.run(
            ["nice", "-n", "10", sys.executable, "-I", "-c", CHILD, BACKEND_ROOT]
            if shutil.which("nice")
            else [sys.executable, "-I", "-c", CHILD, BACKEND_ROOT],
            input=stdin, capture_output=True, timeout=timeout, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired as exc:
        raise ExtractError("Reading the file took too long and was stopped.") from exc
    try:
        out = json.loads(proc.stdout)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ExtractError("The file could not be read (the reader stopped).") from exc
    if out.get("status") != "ok":
        raise ExtractError(str(out.get("payload")))
    return out["payload"]
