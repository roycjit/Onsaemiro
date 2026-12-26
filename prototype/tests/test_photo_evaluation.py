# SPDX-License-Identifier: Apache-2.0
"""Photo Captures are read by the local vision model and filed like notes."""

from onsaemiro.adapters import ModelError

PHOTO_FILING = {
    "language": "en",
    "summary": "A training page about negotiating with a big ego.",
    "items": [
        {
            "kind": "memory",
            "type": "idea",
            "text": "Shut up and listen first when negotiating with a big ego.",
            "space": "health",
            "people": [],
            "things": ["listening"],
            "importance": 2,
            "language": "en",
        },
        {
            "kind": "memory",
            "type": "idea",
            "text": "Label the other side's emotion before responding.",
            "space": "health",
            "people": [],
            "things": ["Labels"],
            "importance": 2,
        },
    ],
}

IMAGE = b"\xff\xd8\xff\xe0fake-jpeg-bytes"


def test_photo_is_read_by_the_vision_model_with_its_note(h):
    h.llm.image_results = [PHOTO_FILING]
    h.hand_off_photo("p1", IMAGE, note="Next page")
    assert h.worker.run_once() == "p1"

    [call] = h.llm.image_calls
    assert call.image == IMAGE
    assert call.filename == "raw.jpg"
    assert "Next page" in call.user
    assert "(photo)" in call.user
    assert "photo" in call.system.lower()
    assert "note" in call.system.lower()
    assert "description" in call.system.lower()  # pick the Space by its in/out description
    assert "example" in call.system.lower()  # keep concrete example phrases
    assert "3 to 6" in call.system  # concise list per spec
    assert h.llm.file_calls == []  # the photo is filed by the vision call itself

    meta = h.store.get_capture("p1")
    assert meta.status == "processed"
    assert meta.transcript == "A training page about negotiating with a big ego."
    assert meta.note == "Next page"
    assert meta.language == "en"

    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["transcript"] == "A training page about negotiating with a big ego."
    assert capture["note"] == "Next page"
    assert capture["photo"] == "/api/captures/p1/raw"
    assert [p["text"] for p in capture["proposals"]] == [
        "Shut up and listen first when negotiating with a big ego.",
        "Label the other side's emotion before responding.",
    ]
    assert all(p["space"] == "health" for p in capture["proposals"])


def test_photo_without_a_note_is_still_read_by_the_vision_model(h):
    h.llm.image_results = [PHOTO_FILING]
    h.hand_off_photo("p1", IMAGE)
    assert h.worker.run_once() == "p1"
    [call] = h.llm.image_calls
    assert "no note" in call.user.lower()
    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["transcript"] == "A training page about negotiating with a big ego."
    assert capture["proposals"]
    assert all(p["text"] != "Photo (add a note)" for p in capture["proposals"])


def test_photo_that_shows_nothing_worth_keeping_still_processes(h):
    h.llm.image_results = [{"language": "en", "summary": "A blank wall.", "items": []}]
    h.hand_off_photo("p1", IMAGE)
    assert h.worker.run_once() == "p1"
    meta = h.store.get_capture("p1")
    assert meta.status == "processed"
    assert meta.transcript == "A blank wall."
    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["proposals"] == []


def test_photo_vision_failure_is_retried_and_keeps_the_photo(fh):
    fh.llm.image_results = [ModelError("vision model down")]
    fh.hand_off_photo("p1", IMAGE)
    assert fh.worker.run_once() == "p1"
    meta = fh.store.get_capture("p1")
    assert (meta.status, meta.attempts) == ("waiting", 1)
    assert "vision model down" in meta.failure_reason
    assert fh.store.read_raw("p1") == IMAGE
    assert fh.llm.image_calls  # the call was attempted


def test_photo_language_falls_back_to_the_filing_language(h):
    h.llm.image_results = [PHOTO_FILING]
    h.hand_off_photo("p1", IMAGE)
    h.worker.run_once()
    meta = h.store.get_capture("p1")
    assert meta.language == "en"
