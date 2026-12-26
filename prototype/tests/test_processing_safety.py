# SPDX-License-Identifier: Apache-2.0
"""Ticket 06: retries, failures and the short post-Ask pause."""

import pytest

from onsaemiro.adapters import ModelError

from .test_processing import FILING, SEGMENTS

BAD_OUTPUT = {"language": "en", "items": [{"kind": "memory", "text": "no type, no space"}]}


def test_invalid_output_is_retried_after_a_gap_then_succeeds(h):
    h.llm.filing_results = [SEGMENTS, BAD_OUTPUT, SEGMENTS, FILING]
    h.hand_off_text("c1")
    assert h.worker.run_once() == "c1"  # attempt 1 fails
    meta = h.store.get_capture("c1")
    assert (meta.status, meta.attempts) == ("waiting", 1)
    assert meta.failure_reason
    assert h.worker.run_once() is None  # the gap has not passed
    h.clock.advance(minutes=1)
    assert h.worker.run_once() == "c1"  # attempt 2 succeeds
    meta = h.store.get_capture("c1")
    assert meta.status == "processed"
    assert h.events("capture_failed") == []
    assert len(h.client.get("/api/review").json()["captures"][0]["proposals"]) == 3


def test_gaps_grow_between_retries(h):
    h.llm.filing_results = [ModelError("down")] * 3 + [SEGMENTS, FILING]
    h.hand_off_text("c1")
    h.worker.run_once()
    for gap in (1, 5, 15):
        h.clock.advance(minutes=gap - 0.5)
        assert h.worker.run_once() is None
        h.clock.advance(minutes=0.5)
        assert h.worker.run_once() == "c1"
    assert h.store.get_capture("c1").status == "processed"


@pytest.mark.parametrize(
    "failure",
    [BAD_OUTPUT, ModelError("Ollama call failed: connection refused"),
     {"language": "en", "items": [{"kind": "todo", "type": None, "text": "x", "space": "nowhere",
                                    "people": [], "things": [], "importance": 1}]}],
)
def test_after_the_last_retry_the_capture_is_failed_with_its_reason(h, failure):
    h.llm.filing_results = [failure] * 4
    h.hand_off_text("c1", "Keep me safe")
    h.worker.run_once()
    for gap in (1, 5, 15):
        h.clock.advance(minutes=gap)
        h.worker.run_once()
    meta = h.store.get_capture("c1")
    assert (meta.status, meta.attempts) == ("failed", 4)
    [event] = h.events("capture_failed")
    assert event["capture_id"] == "c1" and event["reason"] == meta.failure_reason
    [cap] = h.client.get("/api/review").json()["captures"]
    assert cap["status"] == "failed"
    assert cap["failure_reason"] == meta.failure_reason
    assert cap["transcript"] == "Keep me safe"
    h.clock.advance(hours=1)
    assert h.worker.run_once() is None  # failed Captures are not retried again
    assert h.store.read_raw("c1") == b"Keep me safe"


def test_a_transcription_error_counts_as_a_failed_attempt_and_keeps_the_audio(fh):
    fh.stt.results = [ModelError("Whisper could not decode")]
    fh.hand_off_voice("v1", b"audio-bytes")
    fh.worker.run_once()
    meta = fh.store.get_capture("v1")
    assert (meta.status, meta.attempts) == ("waiting", 1)
    assert "decode" in meta.failure_reason
    assert (fh.library_dir / "captures" / "v1" / "raw.m4a").read_bytes() == b"audio-bytes"


def test_a_capture_waiting_for_a_retry_does_not_block_the_next_one(h):
    h.llm.filing_results = [ModelError("down"), SEGMENTS, FILING]
    h.hand_off_text("a", captured_at="2026-12-10T08:00:00+01:00")
    h.hand_off_text("b", captured_at="2026-12-10T08:10:00+01:00")
    assert h.worker.run_once() == "a"
    assert h.worker.run_once() == "b"
    assert h.store.get_capture("b").status == "processed"


def test_processing_waits_only_a_short_idle_window_after_an_ask(h):
    h.client.post("/api/ask/preload", json={"space_id": "health", "conversation_id": "x"})
    h.hand_off_text("c1")
    assert h.worker.run_once() is None
    h.clock.advance(seconds=29)
    assert h.worker.run_once() is None
    h.clock.advance(seconds=2)
    assert h.worker.run_once() == "c1"


def test_the_idle_window_comes_from_the_config(h):
    h.config.ask_idle_seconds = 2
    h.client.post("/api/ask/preload", json={"space_id": "health", "conversation_id": "x"})
    h.hand_off_text("c1")
    h.clock.advance(seconds=1)
    assert h.worker.run_once() is None
    h.clock.advance(seconds=2)
    assert h.worker.run_once() == "c1"


def test_a_voice_capture_is_transcribed_while_the_ask_idle_window_is_open(fh):
    fh.client.post("/api/ask/preload", json={"space_id": "health", "conversation_id": "x"})
    fh.hand_off_voice("v1", b"audio-bytes")
    assert fh.worker.run_once() is None
    meta = fh.store.get_capture("v1")
    assert meta.status == "waiting"
    assert meta.transcript == "Fake transcript"
    assert len(fh.stt.calls) == 1
    assert fh.llm.file_calls == []
    fh.clock.advance(seconds=31)
    assert fh.worker.run_once() == "v1"
    assert len(fh.stt.calls) == 1  # the saved transcript is reused for filing
    assert len(fh.llm.file_calls) == 1  # empty default segmentation skips classification
    assert fh.store.get_capture("v1").status == "processed"


def test_processed_at_gives_the_time_from_capture_to_filing(h):
    h.hand_off_text("c1", captured_at="2026-12-10T07:00:00+01:00")
    h.clock.advance(minutes=30)
    h.worker.run_once()
    meta = h.store.get_capture("c1")
    assert (meta.processed_at - meta.captured_at).total_seconds() == 2.5 * 3600


def test_meta_read_survives_a_rename_in_progress(tmp_path, monkeypatch):
    """On Windows, opening meta.json while the worker replaces it raises PermissionError
    for a moment. Health is called every 30 s by the phone app, so it must not fail."""
    import datetime as dt
    import pathlib

    from onsaemiro.clock import FakeClock
    from onsaemiro.store import FileLibraryStore
    from onsaemiro.models import CaptureMeta

    clock = FakeClock(dt.datetime(2026, 12, 11, 9, tzinfo=dt.timezone.utc))
    store = FileLibraryStore(tmp_path, clock)
    when = clock.now()
    store.store_capture(CaptureMeta(id="c1", kind="text", captured_at=when, received_at=when, raw_file="raw.txt"), b"hi")
    real = pathlib.Path.read_text
    fails = {"left": 2}

    def flaky(self, *a, **k):
        if self.name == "meta.json" and fails["left"]:
            fails["left"] -= 1
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, *a, **k)

    monkeypatch.setattr(pathlib.Path, "read_text", flaky)
    assert store.count_waiting() == 1


def test_processing_runs_when_the_server_is_up_but_the_model_is_not_loaded_yet(h):
    h.llm.loaded = False
    h.llm.filing_results = [SEGMENTS, FILING]
    h.hand_off_text("c1")
    assert h.worker.run_once() == "c1"
    assert h.store.get_capture("c1").status == "processed"


def test_a_capture_waits_while_the_model_server_is_unreachable(h):
    h.llm.server_up = False
    h.llm.filing_results = [SEGMENTS, FILING]
    h.hand_off_text("c1")
    assert h.worker.run_once() is None
    meta = h.store.get_capture("c1")
    assert (meta.status, meta.attempts) == ("waiting", 0)
    h.llm.server_up = True
    assert h.worker.run_once() == "c1"
    assert h.store.get_capture("c1").status == "processed"
