# SPDX-License-Identifier: Apache-2.0
"""Phase 1: capture summary header, global search, and All Spaces Ask."""

from __future__ import annotations

import datetime as dt

from onsaemiro.models import Memory


def _seed_memory(store, space, mem_id, text):
    store.create_memory(Memory(id=mem_id, type="fact", space=space, text=text,
                               created=dt.date(2026, 12, 10), language="en"))


def test_review_shows_a_short_summary_of_the_capture(h):
    h.hand_off_text("c1", "First important thing happened today. Another detail follows here.")
    h.worker.run_once()
    [capture] = h.client.get("/api/review").json()["captures"]
    assert capture["summary"] == "First important thing happened today."
    assert capture["transcript"] == "First important thing happened today. Another detail follows here."


def test_global_search_finds_memories_todos_and_captures_across_spaces(h):
    _seed_memory(h.store, "kitchen-renovation", "m-k1", "The plumber is Jonas.")
    h.store._append_todo("health", "Call Jonas about the kitchen tiles")
    h.hand_off_text("c1", "Jonas measured the kitchen today.")
    h.worker.run_once()

    r = h.client.get("/api/search", params={"q": "jonas"})
    assert r.status_code == 200
    data = r.json()
    kinds = {item["kind"] for item in data["results"]}
    assert {"memory", "todo", "capture"} <= kinds
    assert any(item["space"] == "kitchen-renovation" and "plumber" in item["text"] for item in data["results"])
    assert any(item["space"] == "health" and "Call Jonas" in item["text"] for item in data["results"])
    assert data["query"] == "jonas"

    empty = h.client.get("/api/search", params={"q": "   "}).json()
    assert empty["results"] == []


def test_global_search_needs_the_token(h):
    assert h.anon.get("/api/search", params={"q": "x"}).status_code == 401


def test_phone_and_mac_ui_expose_search_summary_and_all_spaces(h):
    html = h.anon.get("/app/").text
    js = h.anon.get("/app/app.js").text
    manifest = h.anon.get("/app/manifest.webmanifest").json()
    assert 'data-tab="search"' in html and "view-search" in html
    assert "/api/search" in js and "All Spaces" in js and "capture-summary" in js
    assert any(s.get("url") == "/app/?tab=search" for s in manifest.get("shortcuts", []))
    mac_page = h.anon.get("/search").text
    assert "Search the Library" in mac_page and "/api/search" in mac_page
    review_page = h.anon.get("/review").text
    assert "capture-summary" in review_page
    ask_page = h.anon.get("/ask").text
    assert "All Spaces" in ask_page


def test_shortcut_endpoint_accepts_simple_text_and_generates_ids(h):
    r = h.client.post("/api/shortcut/capture", json={"text": "Siri quick capture"})
    assert r.status_code == 200
    body = r.json()
    assert body["result"] == "stored"
    assert body["capture_id"].startswith("s-")
    meta = h.store.get_capture(body["capture_id"])
    assert meta.kind == "text" and meta.status == "waiting"
    assert h.store.read_raw(meta.id) == b"Siri quick capture"
    assert h.client.post("/api/shortcut/capture", json={"text": "  "}).status_code == 422
