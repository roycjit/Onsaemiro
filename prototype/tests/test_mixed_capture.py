# SPDX-License-Identifier: Apache-2.0
"""Multi-modal Capture: several photos + voice + text in one Capture."""

from onsaemiro.adapters import Transcript

IMAGE_A = b"\xff\xd8\xff\xe0fake-jpeg-a"
IMAGE_B = b"\x89PNG\r\n\x1a\nfake-png-b"
AUDIO = b"\x00\x00\x00\x18ftypM4A fake audio"


def post_mixed(client, capture_id="m1", *, text="Check the two pages", images=None, audio=AUDIO,
               captured_at="2026-12-10T08:30:00+01:00", template=None, context=None):
    data = {"capture_id": capture_id, "kind": "mixed", "captured_at": captured_at}
    if text is not None:
        data["text"] = text
    if template:
        data["template"] = template
    if context:
        data["context"] = context
    files = []
    for name, content, mime in images or []:
        files.append(("images", (name, content, mime)))
    if audio is not None:
        files.append(("audio", ("clip.m4a", audio, "audio/mp4")))
    if not files:
        return client.post("/api/captures", data=data)
    return client.post("/api/captures", data=data, files=files)


def test_mixed_capture_stores_all_raw_files_and_metadata(fh):
    r = post_mixed(
        fh.client,
        images=[("page1.jpg", IMAGE_A, "image/jpeg"), ("page2.png", IMAGE_B, "image/png")],
        text="Check the two pages",
    )
    assert r.status_code == 200
    assert r.json() == {"capture_id": "m1", "result": "stored"}
    meta = fh.store.get_capture("m1")
    assert meta.kind == "mixed"
    assert meta.note == "Check the two pages"
    assert [a.kind for a in meta.attachments] == ["text", "audio", "image", "image"]
    assert [a.file for a in meta.attachments] == ["raw.txt", "audio.m4a", "image-1.jpg", "image-2.png"]
    capture_dir = fh.library_dir / "captures" / "m1"
    assert (capture_dir / "raw.txt").read_bytes() == b"Check the two pages"
    assert (capture_dir / "audio.m4a").read_bytes() == AUDIO
    assert (capture_dir / "image-1.jpg").read_bytes() == IMAGE_A
    assert (capture_dir / "image-2.png").read_bytes() == IMAGE_B
    assert fh.store.read_raw("m1") == b"Check the two pages"
    assert fh.store.read_file("m1", "image-2.png") == IMAGE_B
    [event] = fh.events("capture_received")
    assert event["kind"] == "mixed" and event["capture_id"] == "m1"


def test_mixed_capture_duplicate_is_idempotent(h):
    assert post_mixed(h.client, images=[("page1.jpg", IMAGE_A, "image/jpeg")], audio=None, text=None).json()["result"] == "stored"
    r = post_mixed(h.client, images=[("page1.jpg", IMAGE_A, "image/jpeg")], audio=None, text=None)
    assert r.json()["result"] == "duplicate"
    assert len(h.events("capture_received")) == 1


def test_mixed_capture_without_content_is_refused(h):
    r = post_mixed(h.client, text="   ", images=[], audio=None)
    assert r.status_code == 422
    assert h.events() == []


def test_mixed_capture_is_transcribed_and_filed_with_all_images(h):
    h.stt.results = [Transcript("Remember the two pages", "en")]
    h.llm.image_results = [{
        "language": "en",
        "summary": "Two pages about kitchen tiles.",
        "items": [
            {"kind": "memory", "type": "fact", "text": "The tiles are white.", "space": "kitchen-renovation",
             "people": [], "things": ["tiles"], "importance": 2, "language": "en"},
            {"kind": "todo", "type": None, "text": "Order tiles", "space": "kitchen-renovation",
             "people": [], "things": ["tiles"], "importance": 3, "language": "en"},
        ],
    }]
    post_mixed(h.client, images=[("page1.jpg", IMAGE_A, "image/jpeg"), ("page2.png", IMAGE_B, "image/png")],
               text="Check the two pages")
    assert h.worker.run_once() == "m1"
    assert [(a, f) for a, f in h.stt.calls] == [(AUDIO, "clip.m4a")]
    [call] = h.llm.images_calls
    assert [(img, name) for img, name in call.images] == [(IMAGE_A, "page1.jpg"), (IMAGE_B, "page2.png")]
    assert "Check the two pages" in call.user
    assert "Remember the two pages" in call.user
    assert "2 photos" in call.user
    assert "(mixed)" in call.user
    meta = h.store.get_capture("m1")
    assert meta.status == "processed"
    assert meta.transcript == "Remember the two pages"
    assert meta.summary == "Two pages about kitchen tiles."
    assert meta.language == "en"
    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["kind"] == "mixed"
    assert capture["note"] == "Check the two pages"
    assert capture["transcript"] == "Remember the two pages"
    assert [a["kind"] for a in capture["attachments"]] == ["text", "audio", "image", "image"]
    assert all(a["url"].startswith("/api/captures/m1/raw?file=") for a in capture["attachments"])
    assert len(capture["proposals"]) == 2


def test_image_free_mixed_capture_does_not_bake_section_labels_into_text(h):
    h.llm.filing_results = [
        {"segments": [{"text": "Call the plumber", "language": "en"}]},
        {"language": "en", "items": [{
            "kind": "todo", "type": None, "text": "Call the plumber", "space": "unsure",
            "people": [], "things": [], "importance": 2, "language": "en",
        }]},
    ]
    r = post_mixed(h.client, text="Call the plumber", images=[], audio=None)
    assert r.status_code == 200
    assert h.worker.run_once() == "m1"
    first_call = h.llm.file_calls[0]
    assert "Typed note:" not in first_call.user
    assert "Transcribed audio:" not in first_call.user
    assert "Captured at 2026-12-10 08:30 (mixed):" in first_call.user
    assert "Call the plumber" in first_call.user
    [capture] = h.client.get("/api/review").json()["captures"]
    assert len(capture["proposals"]) == 1
    for proposal in capture["proposals"]:
        assert "Typed note:" not in proposal["text"]
        assert "Transcribed audio:" not in proposal["text"]
    assert capture["proposals"][0]["text"] == "Call the plumber"


def test_raw_attachment_endpoint_serves_allowed_files_only(h):
    post_mixed(h.client, images=[("page1.jpg", IMAGE_A, "image/jpeg")], text="note")
    r = h.client.get("/api/captures/m1/raw?file=image-1.jpg")
    assert r.status_code == 200 and r.content == IMAGE_A
    assert r.headers["content-type"].startswith("image/jpeg")
    assert h.client.get("/api/captures/m1/raw?file=../meta.json").status_code == 404
    assert h.client.get("/api/captures/m1/raw?file=other.bin").status_code == 404
    assert h.anon.get("/api/captures/m1/raw").status_code == 401
