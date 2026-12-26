# SPDX-License-Identifier: Apache-2.0
"""Ticket 05: a voice Capture is transcribed and reaches the review."""

from onsaemiro.adapters import Transcript

AUDIO = b"\x00\x00\x00\x18ftypM4A fake audio bytes"


def test_voice_capture_is_stored_raw(fh):
    r = fh.hand_off_voice("v1", AUDIO)
    assert r.json() == {"capture_id": "v1", "result": "stored"}
    assert (fh.library_dir / "captures" / "v1" / "raw.m4a").read_bytes() == AUDIO
    assert fh.store.get_capture("v1").kind == "voice"


def test_voice_duplicate_is_stored_once(h):
    h.hand_off_voice("v1", AUDIO)
    assert h.hand_off_voice("v1", b"other").json()["result"] == "duplicate"
    assert h.store.read_raw("v1") == AUDIO


def test_the_transcript_reaches_filing(h):
    h.stt.results = [Transcript("Remember to call the tiler on Monday", "en")]
    h.hand_off_voice("v1", AUDIO)
    h.worker.run_once()
    [(audio, filename)] = h.stt.calls
    assert audio == AUDIO
    assert filename.endswith(".m4a")
    assert "Remember to call the tiler on Monday" in h.llm.file_calls[0].user


def test_detected_language_is_stored_and_used_for_proposals(h):
    h.stt.results = [Transcript("Ich muss den Fliesenleger anrufen", "de")]
    h.llm.filing_results = [
        {"segments": [{"text": "Ich muss den Fliesenleger anrufen", "language": "de"}]},
        {
            "language": "en",  # Whisper's detection wins over the model's guess
            "items": [{"kind": "todo", "type": None, "text": "Fliesenleger anrufen", "space": "kitchen-renovation",
                       "people": [], "things": [], "importance": 2}],
        },
    ]
    h.hand_off_voice("v1", AUDIO)
    h.worker.run_once()
    meta = h.store.get_capture("v1")
    assert meta.transcript == "Ich muss den Fliesenleger anrufen"
    assert meta.language == "de"
    [cap] = h.client.get("/api/review").json()["captures"]
    assert cap["transcript"] == "Ich muss den Fliesenleger anrufen"
    assert cap["language"] == "de"
    assert cap["proposals"][0]["language"] == "de"


def test_raw_audio_stays_untouched_after_processing(fh):
    fh.hand_off_voice("v1", AUDIO)
    fh.worker.run_once()
    assert (fh.library_dir / "captures" / "v1" / "raw.m4a").read_bytes() == AUDIO


def test_review_page_shows_the_transcript_for_voice(h):
    assert "transcript" in h.anon.get("/review").text


def test_a_mixed_capture_keeps_each_items_own_language(h):
    h.stt.results = [Transcript("Ich muss zum Arzt. We decided the tiles will be white.", "de")]
    h.llm.filing_results = [
        {"segments": [
            {"text": "Ich muss zum Arzt.", "language": "de"},
            {"text": "We decided the tiles will be white.", "language": "en"},
        ]},
        {
            "language": "de",
            "items": [
                {"kind": "todo", "type": None, "text": "Zum Arzt gehen", "space": "health", "people": [], "things": [],
                 "importance": 2, "language": "de"},
                {"kind": "memory", "type": "decision", "text": "The tiles will be white.", "space": "kitchen-renovation",
                 "people": [], "things": [], "importance": 2, "language": "en"},
            ],
        },
    ]
    h.hand_off_voice("v1", AUDIO)
    h.worker.run_once()
    props = h.client.get("/api/review").json()["captures"][0]["proposals"]
    assert [p["language"] for p in props] == ["de", "en"]
    segment_call, classify_call = h.llm.file_calls[:2]
    schema_item = classify_call.schema["properties"]["items"]["items"]
    assert "language" in schema_item["required"]
    system = segment_call.system
    assert "Never translate" in system and "mix German and English" in system
