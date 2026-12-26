# SPDX-License-Identifier: Apache-2.0
"""Staged filing: segment (stage 1) then classify+route (stage 2)."""

from onsaemiro.adapters.fakes import FakeLanguageModel
from onsaemiro.app import create_app
from onsaemiro.config import Config
from onsaemiro.filing import CLASSIFY_SYSTEM, SEGMENT_SYSTEM
from onsaemiro.models import filing_schema, segmentation_schema
from onsaemiro.spaces import UNSURE_ID
from onsaemiro.worker import format_spaces


def _space_ids(fh):
    return [s.id for s in fh.store.load_spaces()] + [UNSURE_ID]


def test_filing_model_defaults_to_empty():
    assert Config(library_dir="/tmp/x", token="abc").filing_model == ""


def test_worker_uses_a_separate_filing_model(fh, monkeypatch):
    filing = FakeLanguageModel()
    filing.filing_results = [
        {"segments": [{"text": "Buy milk", "language": "en"}]},
        {"language": "en", "items": []},
    ]
    app = create_app(fh.config, store=fh.store, llm=fh.llm, stt=fh.stt, tts=fh.tts,
                     clock=fh.clock, background=False, filing_llm=filing)
    from fastapi.testclient import TestClient
    client = TestClient(app, headers={"X-Onsaemiro-Token": "test-token"})
    client.post("/api/captures", data={"capture_id": "c1", "kind": "text",
                "captured_at": "2026-12-10T08:30:00+01:00", "text": "Buy milk"})
    app.state.services.worker.run_once()
    assert filing.file_calls, "filing model should have been used for filing"
    assert fh.llm.file_calls == [], "main model should not be used for filing when a filing model is set"


def test_segment_then_classify_runs_in_order(fh):
    fh.llm.filing_results = [
        {"segments": [{"text": "Buy milk", "language": "en"}]},
        {"language": "en", "items": [{"kind": "todo", "type": None, "text": "Buy milk",
                                       "space": "unsure", "people": [], "things": [], "importance": 2}]},
    ]
    fh.hand_off_text("c1", "Buy milk")
    fh.worker.run_once()
    assert len(fh.llm.file_calls) == 2
    first, second = fh.llm.file_calls
    assert first.schema == segmentation_schema()
    assert second.schema == filing_schema(_space_ids(fh))
    # Stage 1 is segmentation, stage 2 is classification/routing.
    assert SEGMENT_SYSTEM in first.system
    assert CLASSIFY_SYSTEM.format(today="2026-12-10",
                                  spaces=format_spaces(fh.store.load_spaces())) in second.system
    # Stage 2 receives the output of stage 1.
    assert "Buy milk" in second.user
    assert '"language": "en"' in second.user
    assert "2026-12-10" in second.system
    [capture] = fh.client.get("/api/review").json()["captures"]
    assert capture["proposals"][0]["kind"] == "todo"
    assert capture["proposals"][0]["text"] == "Buy milk"


def test_empty_segmentation_files_nothing(fh):
    fh.llm.filing_results = [{"segments": []}]
    fh.hand_off_text("c1", "testing one two three")
    fh.worker.run_once()
    # Classification is skipped when there is nothing to classify.
    assert len(fh.llm.file_calls) == 1
    assert fh.llm.file_calls[0].schema == segmentation_schema()
    [capture] = fh.client.get("/api/review").json()["captures"]
    assert capture["proposals"] == []
    assert capture["status"] == "processed"


def test_staged_output_still_goes_through_guard_filing(fh):
    capture_text = "For the trip, I booked the train. Außerdem muss ich meinen Parkausweis verlängern."
    space_ids = _space_ids(fh)
    repaired = {
        "language": "en",
        "items": [
            {"kind": "memory", "type": "fact", "text": "For the trip, I booked the train.",
             "space": "unsure", "people": [], "things": ["train"], "importance": 2, "language": "en"},
            {"kind": "memory", "type": "fact",
             "text": "Außerdem muss ich meinen Parkausweis verlängern.",
             "space": "unsure", "people": [], "things": ["Parkausweis"], "importance": 2, "language": "de"},
        ],
    }
    fh.llm.filing_results = [
        {"segments": [
            {"text": "For the trip, I booked the train.", "language": "en"},
            {"text": "Außerdem muss ich meinen Parkausweis verlängern.", "language": "de"},
        ]},
        {
            "language": "en",
            "items": [
                {"kind": "memory", "type": "fact", "text": "For the trip, I booked the train.",
                 "space": "unsure", "people": [], "things": ["train"], "importance": 2, "language": "en"},
                # Silently translated item: the guard must detect and repair it.
                {"kind": "memory", "type": "fact", "text": "Extend my parking permit.",
                 "space": "unsure", "people": [], "things": ["parking permit"],
                 "importance": 2, "language": "en"},
            ],
        },
        repaired,
    ]
    fh.hand_off_text("c1", capture_text)
    fh.worker.run_once()
    assert len(fh.llm.file_calls) == 3
    repair_call = fh.llm.file_calls[2]
    assert repair_call.schema == filing_schema(space_ids)
    assert "repair ONLY language errors" in repair_call.system
    [capture] = fh.client.get("/api/review").json()["captures"]
    first, second = capture["proposals"]
    assert first["text"] == "For the trip, I booked the train."
    assert second["text"] == "Außerdem muss ich meinen Parkausweis verlängern."
    assert second["language"] == "de"
