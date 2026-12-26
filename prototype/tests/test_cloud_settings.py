# SPDX-License-Identifier: Apache-2.0
"""Cloud intelligence settings from the Trust UI (LiteLLM / DeepSeek)."""

from __future__ import annotations

import json


from onsaemiro import cloud_settings
from onsaemiro.adapters.fakes import FakeLanguageModel


def save_cloud(client, **overrides):
    body = {
        "provider": "litellm",
        "api_url": "http://127.0.0.1:4000/v1",
        "model": "deepseek-chat",
        "api_key": "sk-secret-test-key",
        "enabled": True,
        "features": {"ask": True, "review_compare": True, "graph_analysis": True},
    }
    body.update(overrides)
    return client.put("/api/cloud/settings", json=body)


def test_cloud_settings_default_and_save_masks_key(fh):
    initial = fh.client.get("/api/cloud/settings").json()
    assert initial["api_key_set"] is False
    assert initial["enabled"] is False
    assert [p["id"] for p in initial["providers"]] == ["litellm", "deepseek", "openai_compatible"]

    r = save_cloud(fh.client)
    assert r.status_code == 200
    saved = r.json()
    assert saved["provider"] == "litellm"
    assert saved["api_url"] == "http://127.0.0.1:4000/v1"
    assert saved["model"] == "deepseek-chat"
    assert saved["api_key_set"] is True
    assert "sk-secret-test-key" not in r.text
    path = fh.library_dir / cloud_settings.FILE
    assert path.is_file()
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    raw = json.loads(path.read_text())
    assert raw["api_key"] == "sk-secret-test-key"

    # Runtime config and cloud adapter update immediately, no Base restart needed.
    assert fh.config.cloud_api_url == "http://127.0.0.1:4000/v1"
    assert fh.config.cloud_model == "deepseek-chat"
    assert fh.services.cloud_llm is not None
    review = fh.client.get("/api/review").json()
    assert review["cloud"] == {"available": True, "model": "deepseek-chat"}
    graph = fh.client.get("/api/graph").json()
    assert graph["cloud"]["available"] is True and graph["cloud"]["model"] == "deepseek-chat"


def test_cloud_settings_keep_or_clear_key_and_provider_defaults(fh):
    save_cloud(fh.client)
    # Blank key on a later save keeps the existing secret.
    r = save_cloud(fh.client, api_key="", model="deepseek-reasoner")
    assert r.status_code == 200 and r.json()["api_key_set"] is True
    assert json.loads((fh.library_dir / cloud_settings.FILE).read_text())["api_key"] == "sk-secret-test-key"
    # Provider default URL fills in when URL is blank.
    r = save_cloud(fh.client, provider="deepseek", api_url="", model="deepseek-chat")
    assert r.status_code == 200
    assert r.json()["api_url"] == "https://api.deepseek.com/v1"
    # Explicitly clearing the key removes it and disables cloud.
    r = save_cloud(fh.client, clear_key=True, enabled=False)
    assert r.status_code == 200
    assert r.json()["api_key_set"] is False
    assert fh.services.cloud_llm is None


def test_cloud_settings_validation(fh):
    r = save_cloud(fh.client, api_url="ftp://bad")
    assert r.status_code == 422 and "API base URL" in r.json()["error"]
    r = save_cloud(fh.client, model="")
    assert r.status_code == 422 and "model" in r.json()["error"]
    r = save_cloud(fh.client, provider="nope")
    assert r.status_code == 422


def test_cloud_feature_toggles_gate_review_ask_and_graph(fh):
    fh.llm.filing_results = [
        {"segments": [{"text": "Do it", "language": "en"}]},
        {"language": "en", "items": [{"kind": "todo", "type": None, "text": "Do it",
                                      "space": "health", "people": [], "things": [], "importance": 2}]},
    ]
    fh.llm.answer_results = [{"answer": "hi", "language": "en", "memory_ids": []}]
    fh.hand_off_text("c1", "Do it")
    fh.worker.run_once()
    cloud = FakeLanguageModel()
    fh.services.cloud_llm = cloud
    fh.config.cloud_api_url = "https://cloud.example/v1"
    fh.config.cloud_model = "cloud-test"
    save_cloud(fh.client, features={"ask": False, "review_compare": False, "graph_analysis": False})

    r = fh.client.post("/api/captures/c1/cloud-compare", json={"confirm": True})
    assert r.status_code == 403 and "Cloud intelligence" in r.json()["error"]
    r = fh.client.post("/api/graph/cloud", json={"confirm": True})
    assert r.status_code == 403
    r = fh.client.post("/api/ask", data={"space_id": "health", "conversation_id": "x", "channel": "laptop",
                                         "mode": "typed", "question": "hey", "use_cloud": "1"})
    assert r.status_code == 403
    assert fh.client.get("/api/review").json()["cloud"]["available"] is False
    assert fh.client.get("/api/graph").json()["cloud"]["available"] is False
    assert fh.client.get("/api/cloud/settings").json()["features"] == {
        "ask": False, "review_compare": False, "graph_analysis": False,
    }


def test_cloud_test_connection_uses_candidate_settings(fh, monkeypatch):
    calls = []

    def fake_up(self):
        calls.append((self.url, self.model, self.headers))
        return True

    monkeypatch.setattr("onsaemiro.adapters.openai_compat.OpenAICompatModel.is_up", fake_up)
    r = fh.client.post("/api/cloud/test", json={
        "provider": "litellm", "api_url": "http://127.0.0.1:4000/v1", "model": "deepseek-chat",
        "api_key": "sk-test",
    })
    assert r.status_code == 200
    assert r.json() == {"ok": True, "api_url": "http://127.0.0.1:4000/v1", "model": "deepseek-chat"}
    assert calls == [("http://127.0.0.1:4000/v1", "deepseek-chat", {"Authorization": "Bearer sk-test"})]
    assert fh.services.cloud_llm is None  # testing does not save/enable


def test_trust_page_has_cloud_settings_ui(fh):
    html = fh.anon.get("/trust").text
    for marker in ["cloud-intelligence", "cloud-provider", "cloud-url", "cloud-model", "cloud-key",
                   "cloud-save", "cloud-test", "cloud-feature-ask", "cloud-feature-review", "cloud-feature-graph"]:
        assert marker in html
    assert "LiteLLM" in html and "DeepSeek" in html
