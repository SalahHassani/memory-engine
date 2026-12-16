"""Photo journaling and link/quote save (Phase 4 spec 2.3, 8, 14)."""

import io
import json

import httpx
from PIL import Image
from PIL.ExifTags import IFD

from app.ai.ollama_client import OllamaClient
from app.capture import photo
from tests.test_ollama import fake_ollama, refuse_all


def _jpeg_with_gps(orientation: int | None = None) -> bytes:
    img = Image.new("RGB", (40, 20), (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x0110] = "Model X"  # Model
    if orientation:
        exif[0x0112] = orientation
    exif.get_ifd(IFD.GPSInfo).update({1: "N", 2: (52.0, 31.0, 12.0), 3: "E", 4: (13.0, 24.0, 18.0)})
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def _use_ollama(state, reply, seen):
    state.session.local_ai = OllamaClient(state.session.store, transport=fake_ollama(reply, seen=seen))


def test_exif_gps_and_device_stripped_by_default():
    raw = _jpeg_with_gps()
    assert b"PhoneMaker" in raw
    clean, mime, info = photo.clean_image(raw)
    assert mime == "image/jpeg" and "location" not in info
    assert b"PhoneMaker" not in clean and b"Model X" not in clean
    exif = Image.open(io.BytesIO(clean)).getexif()
    assert not exif.get_ifd(IFD.GPSInfo) and 0x010F not in exif


def test_location_kept_only_when_allowed_and_never_in_file():
    clean, _, info = photo.clean_image(_jpeg_with_gps(), keep_location=True)
    assert info["location"] == {"lat": 52.52, "lon": 13.405}
    assert not Image.open(io.BytesIO(clean)).getexif().get_ifd(IFD.GPSInfo)


def test_photo_turned_upright_before_orientation_dropped():
    clean, _, info = photo.clean_image(_jpeg_with_gps(orientation=6))  # rotated 90°
    assert (info["width"], info["height"]) == (20, 40)


def test_transparent_png_stays_png_and_junk_is_refused():
    out = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(out, "PNG")
    assert photo.clean_image(out.getvalue())[1] == "image/png"
    try:
        photo.clean_image(b"not an image")
    except photo.PhotoError as exc:
        assert "isn't a photo" in str(exc)
    else:
        raise AssertionError("junk accepted")


def test_photo_entry_described_by_local_ollama_only(unlocked, fake_ai):
    client, state, config = unlocked
    seen: list = []
    _use_ollama(state, {"description": "A red square.", "question": "Why red?"}, seen)
    r = client.post(
        "/api/entries/photo", files={"photo": ("IMG_1.jpg", _jpeg_with_gps(), "image/jpeg")}, data={"caption": "Art"}
    )
    assert r.status_code == 200, r.text
    e = client.get("/api/entries").json()[0]
    assert e["kind"] == "photo" and e["text"] == "Art"
    assert e["meta"]["description"] == "A red square." and e["meta"]["question"] == "Why red?"
    assert "location" not in e["meta"]
    # the picture went to the local Ollama, as an image, with the vision model
    assert seen and seen[0]["model"] == "qwen3-vl:4b" and seen[0]["messages"][-1]["images"]
    assert fake_ai.calls == [] or all("image" not in json.dumps(c) for c in fake_ai.calls)  # never to Claude
    log = client.get("/api/settings/ai-log").json()
    entry = next(x for x in (log if isinstance(log, list) else log["items"]) if "describe_photo" in json.dumps(x))
    assert "sent to local Ollama only" in json.dumps(entry) and len(json.dumps(entry)) < 3000  # no image data
    # the stored file has no metadata
    stored = state.session.vault.get(e["media_id"])
    assert b"PhoneMaker" not in stored


def test_without_ollama_the_twin_still_asks(unlocked):
    client, state, _ = unlocked
    state.session.local_ai = OllamaClient(state.session.store, transport=refuse_all())
    client.post("/api/entries/photo", files={"photo": ("a.jpg", _jpeg_with_gps(), "image/jpeg")})
    e = client.get("/api/entries").json()[0]
    assert e["meta"]["question"] == photo.FALLBACK_QUESTION["en"] and e["meta"]["description"] is None


def test_answer_goes_into_my_words(unlocked):
    client, state, _ = unlocked
    _use_ollama(state, {"description": "Two people at a lake.", "question": "Who is this?"}, [])
    eid = client.post(
        "/api/entries/photo", files={"photo": ("a.jpg", _jpeg_with_gps(), "image/jpeg")}, data={"caption": "Sunday"}
    ).json()["id"]
    r = client.post(f"/api/entries/{eid}/answer", json={"text": "My sister and me, first swim of the year."})
    assert r.status_code == 200
    e = r.json()
    assert e["text"] == "Sunday\n\nMy sister and me, first swim of the year."
    assert "lake" not in e["text"]  # the AI description never becomes my words
    assert e["meta"]["answered"] is True
    assert client.post("/api/entries/999/answer", json={"text": "x"}).status_code == 404


def test_photo_from_inbox_becomes_photo_entry(unlocked):
    client, state, config = unlocked
    client.post("/api/auth/lock")
    client.cookies.clear()
    r = client.post(
        "/api/capture",
        data={"kind": "photo", "source": "hotkey", "text": "from the hotkey"},
        files={"file": ("photo", _jpeg_with_gps(), "image/jpeg")},
    )
    assert r.status_code == 200
    from tests.conftest import PASS

    state.ollama_transport = fake_ollama({"description": "d", "question": "q?"})
    u = client.post("/api/auth/unlock", json={"passphrase": PASS})
    client.headers["X-CSRF-Token"] = u.json()["csrf"]
    e = client.get("/api/entries").json()[0]
    assert e["kind"] == "photo" and e["text"] == "from the hotkey" and e["meta"]["source"] == "hotkey"
    assert e["meta"]["question"] == "q?"


def test_link_and_quote_saved_without_fetching(unlocked, monkeypatch):
    client, _, _ = unlocked

    def no_network(*a, **k):
        raise AssertionError("the app must never fetch a saved link")

    monkeypatch.setattr(httpx.Client, "send", no_network)
    r = client.post(
        "/api/entries/link",
        json={
            "url": "https://example.org/essay",
            "quote": "Simplicity is prerequisite for reliability.",
            "thought": "True for code and for my week.",
        },
    )
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["kind"] == "link" and e["text"] == "True for code and for my week."
    assert e["meta"] == {"url": "https://example.org/essay", "quote": "Simplicity is prerequisite for reliability."}
    assert "Simplicity" in e["context"]
    assert client.post("/api/entries/link", json={"thought": "no source"}).status_code == 422
    assert client.post("/api/entries/link", json={"url": "javascript:alert(1)", "thought": "x"}).status_code == 422


def test_migration_keeps_old_entries_and_their_links(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    assert store.one("PRAGMA foreign_keys")["foreign_keys"] == 1
    cols = {r["name"] for r in store.q("PRAGMA table_info(entries)")}
    assert {"meta", "context", "import_id"} <= cols
