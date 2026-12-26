from onsaemiro.config import Config
from onsaemiro.app import create_app
from onsaemiro.adapters.fakes import FakeLanguageModel

def test_filing_model_defaults_to_empty():
    assert Config(library_dir="/tmp/x", token="abc").filing_model == ""

def test_worker_uses_a_separate_filing_model(fh, monkeypatch):
    filing = FakeLanguageModel()
    filing.filing_results = [{"language": "en", "items": []}]
    app = create_app(fh.config, store=fh.store, llm=fh.llm, stt=fh.stt, tts=fh.tts,
                     clock=fh.clock, background=False, filing_llm=filing)
    from fastapi.testclient import TestClient
    client = TestClient(app, headers={"X-Onsaemiro-Token": "test-token"})
    client.post("/api/captures", data={"capture_id": "c1", "kind": "text",
                "captured_at": "2026-12-10T08:30:00+01:00", "text": "Buy milk"})
    app.state.services.worker.run_once()
    assert filing.file_calls, "filing model should have been used for filing"
    assert fh.llm.file_calls == [], "main model should not be used for filing when a filing model is set"
