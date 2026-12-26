# SPDX-License-Identifier: Apache-2.0
"""Privacy/trust contract: local-only default, no hidden egress, auth on new routes."""

from __future__ import annotations

import httpx

from onsaemiro.adapters.fakes import FakeLanguageModel


def test_protected_routes_require_token(fh):
    for method, path in [
        ("get", "/api/library/format"),
        ("get", "/api/export"),
        ("get", "/api/graph"),
        ("get", "/api/graph/report"),
        ("post", "/api/graph/apply"),
        ("post", "/api/graph/cloud"),
        ("get", "/api/cloud/settings"),
        ("put", "/api/cloud/settings"),
        ("post", "/api/cloud/test"),
        ("post", "/api/captures/c1/cloud-compare"),
    ]:
        r = getattr(fh.anon, method)(path)
        assert r.status_code == 401, (method, path, r.status_code)


def test_local_processing_and_core_flow_do_not_touch_cloud_or_network(fh, monkeypatch):
    cloud = FakeLanguageModel()
    fh.services.cloud_llm = cloud
    fh.config.cloud_api_url = "https://cloud.example/v1"
    fh.config.cloud_model = "cloud-test"

    def fail(*args, **kwargs):
        raise AssertionError(f"unexpected outbound HTTP call: {args!r}")

    # Adapters use an httpx.Client; the in-process TestClient does not.
    monkeypatch.setattr(httpx, "post", fail)
    monkeypatch.setattr(httpx, "get", fail)
    monkeypatch.setattr(httpx, "Client", fail)

    fh.llm.filing_results = [
        {"segments": [{"text": "Order tiles", "language": "en"}]},
        {
            "language": "en",
            "items": [{"kind": "todo", "type": None, "text": "Order tiles", "space": "kitchen-renovation",
                       "people": [], "things": [], "importance": 2, "language": "en"}],
        },
    ]
    fh.llm.answer_results = [{"answer": "Order tiles.", "language": "en", "memory_ids": []}]
    assert fh.hand_off_text("c1", "Order tiles").status_code == 200
    assert fh.worker.run_once() == "c1"
    [capture] = fh.client.get("/api/review").json()["captures"]
    pid = capture["proposals"][0]["id"]
    assert fh.client.post("/api/review/actions", json={"action": "approve", "proposal_id": pid}).status_code == 200
    assert fh.client.post("/api/ask/preload", json={"space_id": "kitchen-renovation", "conversation_id": "conv"}).status_code == 200
    assert fh.client.post("/api/ask", data={"space_id": "kitchen-renovation", "conversation_id": "conv",
                                            "channel": "laptop", "mode": "typed", "question": "What to do?"}).status_code == 200
    export = fh.client.get("/api/export")
    assert export.status_code == 200
    assert fh.client.get("/api/library/format").json()["validation"]["ok"] is True

    # Cloud adapter was never called and no egress event was written.
    assert cloud.file_calls == [] and cloud.image_calls == [] and cloud.answer_calls == []
    assert [e for e in fh.events() if e["type"].startswith("cloud_")] == []
    trust = fh.client.get("/api/trust").json()
    assert trust["egress"] == []


def test_cloud_calls_only_after_explicit_feature_and_confirmation(fh, monkeypatch):
    cloud = FakeLanguageModel()
    cloud.filing_results = [{"language": "en", "items": [], "summary": "cloud"}]
    fh.services.cloud_llm = cloud
    fh.config.cloud_api_url = "https://cloud.example/v1"
    fh.config.cloud_model = "cloud-test"
    fh.llm.filing_results = [
        {"segments": [{"text": "Do it", "language": "en"}]},
        {
            "language": "en",
            "items": [{"kind": "todo", "type": None, "text": "Do it", "space": "health",
                       "people": [], "things": [], "importance": 2, "language": "en"}],
        },
    ]
    fh.hand_off_text("c1", "Do it")
    fh.worker.run_once()
    # No confirm => refused, no cloud call.
    assert fh.client.post("/api/captures/c1/cloud-compare", json={}).status_code == 422
    assert cloud.file_calls == []
    # Confirmed => cloud called once and egress event logged.
    assert fh.client.post("/api/captures/c1/cloud-compare", json={"confirm": True}).status_code == 200
    assert len(cloud.file_calls) == 1
    assert any(e["type"] == "cloud_capture_analysis" for e in fh.client.get("/api/trust").json()["egress"])
