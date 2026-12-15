"""My own emails: an .mbox of the Sent folder. Only mails from my address are kept; quoted
text of the mail I replied to becomes the (anonymized) context, never an answer."""

from __future__ import annotations

import re
from collections import Counter
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

from app.dataset.importers import Files, ImportFormatError, expand_zips

FROM_LINE = re.compile(rb"^From \S*.*$", re.M)
REPLY_HEADER = re.compile(
    r"^(?:On .{4,200} wrote:|Am .{4,200} schrieb .{1,200}:|-{2,} ?(?:Original Message|Ursprüngliche Nachricht) ?-{2,}|"
    r"From: .+|Von: .+)\s*$",
    re.M,
)


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in ("br", "p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()  # parses text only: no links are followed, no images loaded
    p.feed(html)
    return re.sub(r"\n{3,}", "\n\n", "".join(p.parts)).strip()


def split_reply(body: str) -> tuple[str, str | None]:
    """(my text, quoted text) for a reply."""
    body = body.replace("\r\n", "\n")
    sig = re.search(r"^-- ?$", body, re.M)
    m = REPLY_HEADER.search(body)
    cut = min(x.start() for x in (sig, m) if x) if (sig or m) else None
    head = body if cut is None else body[:cut]
    mine = "\n".join(ln for ln in head.split("\n") if not ln.lstrip().startswith(">")).strip()
    quoted_lines = [re.sub(r"^\s*>+ ?", "", ln) for ln in body.split("\n") if ln.lstrip().startswith(">")]
    if m and not quoted_lines:
        quoted_lines = body[m.end() :].split("\n")
    quote = "\n".join(quoted_lines).strip() or None
    return mine, quote


def _body(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        content = part.get_content()
    except (LookupError, ValueError):
        return ""
    return html_to_text(content) if part.get_content_type() == "text/html" else str(content)


def _split_mbox(data: bytes) -> list[bytes]:
    starts = [m.start() for m in FROM_LINE.finditer(data) if m.start() == 0 or data[m.start() - 1 : m.start()] == b"\n"]
    if not starts:
        return [data] if data.strip() else []
    starts.append(len(data))
    out = []
    for a, b in zip(starts, starts[1:], strict=False):
        chunk = data[a:b]
        out.append(chunk.split(b"\n", 1)[1] if b"\n" in chunk else b"")
    return out


def parse(files: Files, owner_name: str | None = None) -> dict:
    boxes, skipped = expand_zips(
        files, lambda n: n.lower().endswith((".mbox", ".mbx")) or "." not in n.rsplit("/", 1)[-1]
    )
    parser = BytesParser(policy=policy.default)
    messages: list[dict] = []
    senders: dict[str, str] = {}
    counts: Counter[str] = Counter()
    for name, data in boxes:
        for raw in _split_mbox(data):
            raw = re.sub(rb"(?m)^>(>*From )", rb"\1", raw)  # mboxrd unescaping
            try:
                msg = parser.parsebytes(raw)
            except Exception:  # noqa: BLE001 - a broken mail is skipped, not fatal
                skipped += 1
                continue
            addrs = getaddresses([str(msg.get("from", ""))])
            if not addrs or not addrs[0][1]:
                skipped += 1
                continue
            display, addr = addrs[0]
            addr = addr.lower()
            senders.setdefault(addr, display or addr)
            counts[addr] += 1
            try:
                date = parsedate_to_datetime(str(msg.get("date"))).astimezone().isoformat(timespec="seconds")
            except (TypeError, ValueError, IndexError):
                date = None
            mine, quote = split_reply(_body(msg))
            messages.append({"conv": name, "sender": addr, "text": mine, "date": date,
                             "type": "text" if mine else "media", "quote": quote})  # fmt: skip
    if not messages:
        raise ImportFormatError("No emails found. Export your Sent folder as .mbox and upload it.")
    return {
        "source": "mbox",
        "kind": "docs",
        "messages": messages,
        "senders": senders,
        # In a Sent folder, the most common sender is me.
        "owner_guess": counts.most_common(1)[0][0] if counts else None,
        "files": {"read": len(boxes), "skipped": skipped},
    }
