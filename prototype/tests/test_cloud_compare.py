# SPDX-License-Identifier: Apache-2.0
"""Explicit local-vs-cloud comparison of one Capture."""


from onsaemiro.adapters import Transcript
from onsaemiro.adapters.fakes import FakeLanguageModel


LOCAL_FILING = {
    "language": "en",
    "items": [
        {"kind": "memory", "type": "decision", "text": "Kitchen tiles will be white.", "space": "kitchen-renovation",
         "people": ["Anna"], "things": ["tiles"], "importance": 2, "language": "en"},
        {"kind": "todo", "type": None, "text": "Order tiles", "space": "kitchen-renovation",
         "people": [], "things": ["tiles"], "importance": 3, "language": "en"},
    ],
}

CLOUD_FILING = {
    "language": "en",
    "summary": "Cloud summary of the white tiles.",
    "items": [
        {"kind": "memory", "type": "fact", "text": "Kitchen tiles will be white.", "space": "kitchen-renovation",
         "people": ["Anna"], "things": ["tiles"], "importance": 3, "language": "en"},
        {"kind": "todo", "type": None, "text": "Buy tile adhesive", "space": "kitchen-renovation",
         "people": [], "things": ["adhesive"], "importance": 2, "language": "en"},
    ],
}


SEGMENTS = {"segments": [
    {"text": "Kitchen tiles will be white.", "language": "en"},
    {"text": "Order tiles", "language": "en"},
]}


def setup_capture(h):
    h.llm.filing_results = [SEGMENTS, LOCAL_FILING]
    h.hand_off_text("c1", "White tiles; order tiles")
    h.worker.run_once()


def use_cloud(h, filing=None):
    cloud = FakeLanguageModel()
    cloud.filing_results = [filing or CLOUD_FILING]
    h.services.cloud_llm = cloud
    h.config.cloud_model = "cloud-test"
    h.config.cloud_api_url = "https://cloud.example/v1"
    return cloud


def test_cloud_compare_requires_configuration_and_confirmation(h):
    setup_capture(h)
    r = h.client.post("/api/captures/c1/cloud-compare", json={"confirm": True})
    assert r.status_code == 422
    use_cloud(h)
    r = h.client.post("/api/captures/c1/cloud-compare", json={})
    assert r.status_code == 422
    assert h.events("cloud_capture_analysis") == []


def test_cloud_compare_does_not_change_local_proposals_and_shows_diff(h):
    setup_capture(h)
    cloud = use_cloud(h)
    [before] = h.client.get("/api/review").json()["captures"]
    local_before = [p["text"] for p in before["proposals"]]

    r = h.client.post("/api/captures/c1/cloud-compare", json={"confirm": True})
    assert r.status_code == 200
    result = r.json()
    assert result["local"]["model"] == h.config.model
    assert result["cloud"]["model"] == "cloud-test"
    assert [p["text"] for p in result["local"]["proposals"]] == local_before
    assert [p["text"] for p in result["cloud"]["proposals"]] == ["Kitchen tiles will be white.", "Buy tile adhesive"]
    items = result["diff"]["items"]
    assert len(items["changed"]) == 1
    assert items["changed"][0]["fields"] == ["type", "importance"]
    assert [p["text"] for p in items["local_only"]] == ["Order tiles"]
    assert [p["text"] for p in items["cloud_only"]] == ["Buy tile adhesive"]
    assert result["diff"]["summary_changed"] is True
    assert cloud.file_calls and cloud.file_calls[0].user.endswith("White tiles; order tiles")

    # The review response exposes the stored comparison; local proposals are unchanged.
    [after] = h.client.get("/api/review").json()["captures"]
    assert [p["text"] for p in after["proposals"]] == local_before
    assert after["cloud_analysis"]["cloud"]["model"] == "cloud-test"

    # Egress is logged and visible in Trust; it does not store raw content.
    [event] = h.events("cloud_capture_analysis")
    assert event["capture_id"] == "c1" and event["model"] == "cloud-test"
    assert event["cloud_items"] == 2
    assert "White tiles" not in str(event)
    trust = h.client.get("/api/trust").json()
    assert any(e["type"] == "cloud_capture_analysis" for e in trust["egress"])


def test_cloud_compare_waits_for_processing_and_handles_bad_cloud_output(h):
    setup_capture(h)
    use_cloud(h)
    h.llm.filing_results = [SEGMENTS, LOCAL_FILING]
    h.hand_off_text("c2", "Second")
    r = h.client.post("/api/captures/c2/cloud-compare", json={"confirm": True})
    assert r.status_code == 409

    use_cloud(h, {"language": "en", "items": [{"kind": "memory", "type": "fact", "text": "x",
                                               "space": "not-a-space", "importance": 2}]})
    r = h.client.post("/api/captures/c1/cloud-compare", json={"confirm": True})
    assert r.status_code == 502
    assert h.events("cloud_capture_analysis") == []


def test_cloud_compare_uses_attachments_for_mixed_capture(h):
    h.stt.results = [Transcript("voice note", "en")]
    h.llm.image_results = [{
        "language": "en", "summary": "Local summary",
        "items": [{"kind": "todo", "type": None, "text": "Check page", "space": "kitchen-renovation",
                   "people": [], "things": [], "importance": 2, "language": "en"}],
    }]
    r = h.client.post(
        "/api/captures",
        data={"capture_id": "m1", "kind": "mixed", "captured_at": "2026-12-10T08:30:00+01:00",
              "text": "typed note"},
        files=[("images", ("p1.jpg", b"\xff\xd8\xff\xe0one", "image/jpeg")),
               ("images", ("p2.png", b"\x89PNG\r\n\x1a\n two", "image/png")),
               ("audio", ("clip.m4a", b"audio-bytes", "audio/mp4"))],
    )
    assert r.status_code == 200
    h.worker.run_once()
    cloud = FakeLanguageModel()
    cloud.image_results = [{
        "language": "en", "summary": "Cloud summary",
        "items": [{"kind": "todo", "type": None, "text": "Check pages", "space": "kitchen-renovation",
                   "people": [], "things": [], "importance": 2, "language": "en"}],
    }]
    h.services.cloud_llm = cloud
    h.config.cloud_model = "cloud-vision"
    h.config.cloud_api_url = "https://cloud.example/v1"
    r = h.client.post("/api/captures/m1/cloud-compare", json={"confirm": True})
    assert r.status_code == 200
    data = r.json()
    assert data["cloud"]["summary"] == "Cloud summary"
    [call] = cloud.images_calls
    assert [name for _, name in call.images] == ["p1.jpg", "p2.png"]
    assert "typed note" in call.user and "voice note" in call.user
    [event] = h.events("cloud_capture_analysis")
    assert event["images"] == 2 and event["has_audio"] is True
