# SPDX-License-Identifier: Apache-2.0
"""Deep Research local flow: cited report, explicit acceptance into Library."""

from __future__ import annotations

from companion import research


def test_research_returns_cited_items_and_accepts_only_selected(h, monkeypatch):
    monkeypatch.setattr(research, "search_web", lambda q, limit=4: [
        {"title": "Source A", "url": "https://example.test/a", "snippet": "A"},
    ])
    monkeypatch.setattr(research, "fetch_page", lambda url, max_chars=5000: {
        "url": url, "title": "Source A", "text": "Walking 7,000 steps daily is linked with better health.",
    })
    h.llm.filing_results = [{
        "summary": "Walking helps.",
        "items": [
            {"kind": "memory", "type": "fact", "text": "Walking 7,000 steps daily is linked with better health.",
             "space": "health", "source_indexes": [1]},
            {"kind": "todo", "type": None, "text": "Walk 7,000 steps tomorrow.",
             "space": "health", "source_indexes": [1]},
        ],
    }]
    r = h.client.post("/api/research", json={"question": "Is walking good for health?"})
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["summary"] == "Walking helps."
    assert [i["kind"] for i in report["items"]] == ["memory", "todo"]
    assert report["sources"][0]["url"] == "https://example.test/a"
    assert "Walking 7,000 steps" in h.llm.file_calls[0].user
    assert "My Memories" not in h.llm.file_calls[0].system

    accept = h.client.post("/api/research/accept", json={
        "question": report["question"], "summary": report["summary"],
        "sources": report["sources"], "items": [report["items"][0]],
    })
    assert accept.status_code == 200, accept.text
    result = accept.json()
    assert len(result["accepted"]) == 1
    assert result["source_id"].startswith("src-research-")
    [memory] = h.store.list_memories("health")
    assert memory.text == "Walking 7,000 steps daily is linked with better health."
    assert any(link.startswith("[[Sources/") for link in memory.links)
    assert h.store.list_sources()[0].kind == "note"
    assert h.store.list_todos("health") == []
    assert h.client.post("/api/research/accept", json={"items": []}).status_code == 422


def test_research_rejects_empty_or_unreadable_results(h, monkeypatch):
    monkeypatch.setattr(research, "search_web", lambda q, limit=4: [])
    assert h.client.post("/api/research", json={"question": "Something"}).status_code == 422
    monkeypatch.setattr(research, "search_web", lambda q, limit=4: [{"title": "A", "url": "https://example.test", "snippet": ""}])
    monkeypatch.setattr(research, "fetch_page", lambda url, max_chars=5000: {"url": url, "title": "A", "text": ""})
    assert h.client.post("/api/research", json={"question": "Something"}).status_code == 422


def test_research_logs_outbound_egress_but_never_library_text(h, monkeypatch):
    monkeypatch.setattr(research, "search_web", lambda q, limit=4: [
        {"title": "A", "url": "https://example.test/a", "snippet": ""},
    ])
    monkeypatch.setattr(research, "fetch_page", lambda url, max_chars=5000: {
        "url": url, "title": "A", "text": "Public fact.",
    })
    h.llm.filing_results = [{"summary": "S", "items": []}]
    assert h.client.post("/api/research", json={"question": "Public question"}).status_code == 200
    events = h.events("outbound_research")
    assert events and events[0]["question"] == "Public question"
    assert events[0]["urls"] == ["https://example.test/a"]
