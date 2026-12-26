# SPDX-License-Identifier: Apache-2.0
"""Ticket 02: Hand-off of a typed Capture."""

import pytest


def test_text_capture_is_stored_with_a_receipt(h):
    r = h.hand_off_text("c1", "Buy tiles")
    assert r.status_code == 200
    assert r.json() == {"capture_id": "c1", "result": "stored"}
    assert h.anon.get("/api/health").json()["captures_waiting"] == 1


def test_same_capture_id_again_is_a_duplicate_and_stores_nothing_new(h):
    h.hand_off_text("c1", "Buy tiles")
    r = h.hand_off_text("c1", "Something else entirely")
    assert r.status_code == 200
    assert r.json() == {"capture_id": "c1", "result": "duplicate"}
    assert h.store.read_raw("c1") == "Buy tiles".encode()
    assert len(h.events("capture_received")) == 1


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "text", "captured_at": "2026-12-10T08:30:00+01:00", "text": "x"},  # no id
        {"capture_id": "c1", "captured_at": "2026-12-10T08:30:00+01:00", "text": "x"},  # no kind
        {"capture_id": "c1", "kind": "text", "text": "x"},  # no captured_at
        {"capture_id": "c1", "kind": "text", "captured_at": "2026-12-10T08:30:00+01:00"},  # no text
        {"capture_id": "c1", "kind": "text", "captured_at": "2026-12-10T08:30:00+01:00", "text": "   "},
        {"capture_id": "c1", "kind": "photo", "captured_at": "2026-12-10T08:30:00+01:00", "text": "x"},
        {"capture_id": "c1", "kind": "text", "captured_at": "yesterday", "text": "x"},
        {"capture_id": "c1", "kind": "text", "captured_at": "2026-12-10T08:30:00", "text": "x"},  # no offset
        {"capture_id": "../evil", "kind": "text", "captured_at": "2026-12-10T08:30:00+01:00", "text": "x"},
        {"capture_id": "c1", "kind": "voice", "captured_at": "2026-12-10T08:30:00+01:00"},  # no audio
    ],
)
def test_missing_or_malformed_fields_are_refused_and_nothing_is_stored(h, data):
    r = h.client.post("/api/captures", data=data)
    assert r.status_code == 422
    assert r.json()["error"]
    assert h.anon.get("/api/health").json()["captures_waiting"] == 0
    assert h.events() == []


def test_raw_text_capture_and_metadata_are_kept_as_arrived(fh):
    fh.hand_off_text("c1", "Kauf Fliesen für die Küche\n")
    d = fh.library_dir / "captures" / "c1"
    assert (d / "raw.txt").read_bytes() == "Kauf Fliesen für die Küche\n".encode()
    meta = fh.store.get_capture("c1")
    assert meta.kind == "text"
    assert meta.status == "waiting"
    assert meta.captured_at.isoformat() == "2026-12-10T08:30:00+01:00"
    assert meta.received_at == fh.clock.now()


def test_capture_received_is_logged_with_captured_at(h):
    h.hand_off_text("c1", captured_at="2026-12-10T07:15:00+01:00")
    [event] = h.events("capture_received")
    assert event["capture_id"] == "c1"
    assert event["kind"] == "text"
    assert event["captured_at"] == "2026-12-10T07:15:00+01:00"
