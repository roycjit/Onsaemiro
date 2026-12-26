# SPDX-License-Identifier: Apache-2.0
"""Photo Capture: an image from the camera or gallery, with an optional note."""


IMAGE = b"\xff\xd8\xff\xe0fake-jpeg-bytes"


def test_photo_capture_is_stored_raw_with_its_note(h):
    r = h.hand_off_photo("p1", IMAGE, note="Whiteboard from the kitchen planning")
    assert r.status_code == 200
    assert r.json() == {"capture_id": "p1", "result": "stored"}
    meta = h.store.get_capture("p1")
    assert meta.kind == "photo"
    assert meta.note == "Whiteboard from the kitchen planning"
    assert meta.raw_file == "raw.jpg"
    assert h.store.read_raw("p1") == IMAGE
    [event] = h.events("capture_received")
    assert event["kind"] == "photo" and event["capture_id"] == "p1"


def test_photo_capture_without_a_note_is_stored(h):
    r = h.hand_off_photo("p1", IMAGE)
    assert r.status_code == 200
    assert h.store.get_capture("p1").note is None


def test_photo_duplicate_is_stored_once(h):
    h.hand_off_photo("p1", IMAGE, note="first")
    assert h.hand_off_photo("p1", b"other", note="second").json()["result"] == "duplicate"
    assert h.store.read_raw("p1") == IMAGE
    assert h.store.get_capture("p1").note == "first"
    assert len(h.events("capture_received")) == 1


def test_photo_capture_without_an_image_is_refused(h):
    r = h.client.post(
        "/api/captures",
        data={"capture_id": "p1", "kind": "photo", "captured_at": "2026-12-10T08:30:00+01:00", "text": "note"},
    )
    assert r.status_code == 422
    assert r.json()["error"]
    assert h.anon.get("/api/health").json()["captures_waiting"] == 0
    assert h.events() == []


def test_photo_extension_is_kept_or_defaults_to_jpg(fh):
    fh.hand_off_photo("p1", IMAGE, filename="page.png")
    fh.hand_off_photo("p2", IMAGE, filename="camera.bin")
    assert (fh.library_dir / "captures" / "p1" / "raw.png").read_bytes() == IMAGE
    assert (fh.library_dir / "captures" / "p2" / "raw.jpg").read_bytes() == IMAGE
    assert fh.store.get_capture("p1").raw_file == "raw.png"
    assert fh.store.get_capture("p2").raw_file == "raw.jpg"


PHOTO_FILING = {
    "language": "en",
    "summary": "A white tile sample.",
    "items": [
        {
            "kind": "memory",
            "type": "decision",
            "text": "Kitchen tiles will be white.",
            "space": "kitchen-renovation",
            "people": ["Anna"],
            "things": ["tiles"],
            "importance": 2,
        },
        {
            "kind": "todo",
            "type": None,
            "text": "Order tiles",
            "space": "kitchen-renovation",
            "people": [],
            "things": ["tiles"],
            "importance": 3,
        },
    ],
}


def test_photo_note_is_passed_to_the_vision_model_and_review_shows_the_summary(h):
    h.llm.image_results = [PHOTO_FILING]
    h.hand_off_photo("p1", IMAGE, note="White tiles, order them")
    assert h.worker.run_once() == "p1"
    call = h.llm.image_calls[0]
    assert "White tiles, order them" in call.user
    assert "(photo)" in call.user
    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["kind"] == "photo"
    assert capture["transcript"] == "A white tile sample."
    assert capture["note"] == "White tiles, order them"
    assert capture["photo"] == "/api/captures/p1/raw"
    assert len(capture["proposals"]) == 2
    assert h.store.get_capture("p1").language == "en"


def test_photo_without_a_note_is_filed_by_the_vision_model(h):
    h.llm.image_results = [PHOTO_FILING]
    h.hand_off_photo("p1", IMAGE)
    assert h.worker.run_once() == "p1"
    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["kind"] == "photo"
    assert capture["status"] == "processed"
    assert capture["transcript"] == "A white tile sample."
    assert capture["photo"] == "/api/captures/p1/raw"
    assert [p["space"] for p in capture["proposals"]] == ["kitchen-renovation", "kitchen-renovation"]
    assert len(h.events("item_proposed")) == 2
    assert len(h.events("capture_processed")) == 1


def test_raw_photo_is_served_only_with_the_token(h):
    h.hand_off_photo("p1", IMAGE, filename="photo.jpg")
    assert h.anon.get("/api/captures/p1/raw").status_code == 401
    r = h.client.get("/api/captures/p1/raw")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/jpeg")
    assert r.content == IMAGE
    assert h.client.get("/api/captures/nope/raw").status_code == 404


def test_raw_photo_content_type_follows_the_extension(h):
    h.hand_off_photo("p1", IMAGE, filename="page.png")
    r = h.client.get("/api/captures/p1/raw")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/png")


def test_approved_photo_memory_keeps_the_source_capture(fh):
    fh.llm.image_results = [PHOTO_FILING]
    fh.hand_off_photo("p1", IMAGE, note="White tiles, order them")
    fh.worker.run_once()
    proposal_id = fh.client.get("/api/review").json()["captures"][0]["proposals"][0]["id"]
    r = fh.client.post("/api/review/actions", json={"action": "approve", "proposal_id": proposal_id})
    assert r.status_code == 200
    [memory] = fh.store.list_memories("kitchen-renovation")
    assert memory.source == "p1"
    assert memory.text == "Kitchen tiles will be white."
    assert (fh.library_dir / "captures" / "p1" / "raw.jpg").read_bytes() == IMAGE
    assert (fh.library_dir / "captures" / "p1" / "meta.json").exists()


def test_photo_proposal_can_be_edited_and_moved_in_review(h):
    h.llm.image_results = [PHOTO_FILING]
    h.hand_off_photo("p1", IMAGE)
    h.worker.run_once()
    proposal = h.client.get("/api/review").json()["captures"][0]["proposals"][0]
    r = h.client.post("/api/review/actions", json={"action": "move", "proposal_id": proposal["id"], "space": "health"})
    assert r.status_code == 200
    r = h.client.post("/api/review/actions", json={"action": "edit", "proposal_id": proposal["id"], "text": "Doctor's note on the fridge"})
    assert r.status_code == 200
    r = h.client.post("/api/review/actions", json={"action": "approve", "proposal_id": proposal["id"]})
    assert r.status_code == 200
    [memory] = h.store.list_memories("health")
    assert (memory.text, memory.source) == ("Doctor's note on the fridge", "p1")


def test_review_page_shows_a_photo_for_photo_captures(h):
    html = h.anon.get("/review").text
    assert 'class="photo"' in html
    assert "c.photo" in html
    js = h.anon.get("/app/app.js").text
    assert "What the photo says" in js
    assert "c.note" in js
