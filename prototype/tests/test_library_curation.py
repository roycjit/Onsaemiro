# SPDX-License-Identifier: Apache-2.0
"""Mac app backend: curation of Memories, Space context inspector, activity feed,
Obsidian index notes, and the worker waiting while the model is not loaded."""

import json
import math

import pytest
import yaml

from .test_processing import FILING, SEGMENTS


# --- Worker waits for the model server -------------------------------------------------


def test_worker_waits_while_the_model_server_is_down(h):
    h.llm.server_up = False
    h.hand_off_text("c1", "Buy tiles")
    assert h.worker.run_once() is None
    assert h.anon.get("/api/health").json()["captures_waiting"] == 1
    assert h.events("capture_failed") == []
    assert h.store.get_capture("c1").attempts == 0
    h.llm.server_up = True
    assert h.worker.run_once() == "c1"
    assert h.anon.get("/api/health").json()["captures_waiting"] == 0


# --- Overview and Space detail ------------------------------------------------------------


def test_overview_counts_memories_and_todos_per_space(h):
    h.client.post("/api/spaces/health/memories", json={"text": "Sleep 8 hours", "type": "preference"})
    h.client.post("/api/spaces/health/memories", json={"text": "Doctor on Friday", "type": "fact"})
    h.client.post("/api/spaces/kitchen-renovation/memories", json={"text": "Tiles are white", "type": "decision"})
    r = h.client.get("/api/library/overview")
    assert r.status_code == 200
    spaces = {s["id"]: s for s in r.json()["spaces"]}
    assert spaces["health"]["memory_count"] == 2
    assert spaces["kitchen-renovation"]["memory_count"] == 1
    assert spaces["unsure"]["memory_count"] == 0
    assert spaces["health"]["inside"] == "sleep, training, doctor visits"
    assert spaces["health"]["name"] == "Health"


def test_unknown_space_detail_and_context_are_404(h):
    assert h.client.get("/api/spaces/nope/memories").status_code == 404
    assert h.client.get("/api/spaces/nope/context").status_code == 404
    assert h.client.post("/api/spaces/nope/memories", json={"text": "x"}).status_code == 404


# --- Create -------------------------------------------------------------------------------


def test_create_memory_writes_markdown_and_obsidian_index(fh):
    r = fh.client.post("/api/spaces/health/memories", json={
        "text": "Go to the gym on Mondays",
        "type": "preference",
        "people": ["Anna"],
        "things": ["gym"],
        "importance": 3,
        "links": ["sport"],
    })
    assert r.status_code == 200
    memory = r.json()
    assert memory["id"].startswith("m-manual-")
    assert memory["space"] == "health"
    assert memory["source"] == "manual"
    assert memory["created"] == "2026-12-10"
    assert memory["people"] == ["Anna"]
    assert memory["importance"] == 3
    [listed] = fh.store.list_memories("health")
    assert (listed.id, listed.text, listed.type) == (memory["id"], "Go to the gym on Mondays", "preference")
    if fh.store_kind == "file":
        [path] = [p for p in (fh.library_dir / "Spaces" / "health").glob("*.md")
                  if p.name not in ("To-dos.md", "Health.md")]
        text = path.read_text(encoding="utf-8")
        fm = yaml.safe_load(text.split("---\n", 2)[1])
        assert fm["id"] == memory["id"]
        assert fm["type"] == "preference"
        assert fm["people"] == ["Anna"]
        assert text.rstrip().endswith("Go to the gym on Mondays")
        index = (fh.library_dir / "Spaces" / "health" / "Health.md").read_text(encoding="utf-8")
        assert f"[[Spaces/health/{path.stem}|Go to the gym on Mondays]]" in index
        assert "**In:** sleep, training, doctor visits" in index
    [event] = fh.events("memory_curated")
    assert (event["action"], event["memory_id"], event["space"]) == ("create", memory["id"], "health")


@pytest.mark.parametrize("body", [
    {"text": "   ", "type": "fact"},
    {"text": "x", "type": "nope"},
    {"text": "x", "type": "fact", "importance": 4},
    {},
])
def test_create_memory_refuses_bad_fields(h, body):
    r = h.client.post("/api/spaces/health/memories", json=body)
    assert r.status_code == 422
    assert r.json()["error"]
    assert h.store.list_memories("health") == []
    assert h.events("memory_curated") == []


# --- Edit and move -------------------------------------------------------------------------


def test_edit_memory_changes_text_type_people_and_importance(h):
    created = h.client.post("/api/spaces/health/memories", json={"text": "Walk", "type": "idea"}).json()
    r = h.client.patch(f"/api/memories/{created['id']}", json={
        "text": "Walk 30 minutes every day",
        "type": "preference",
        "people": "Anna, Tom",
        "things": ["walking"],
        "importance": 1,
    })
    assert r.status_code == 200
    updated = r.json()
    assert updated["text"] == "Walk 30 minutes every day"
    assert updated["type"] == "preference"
    assert updated["people"] == ["Anna", "Tom"]
    assert updated["importance"] == 1
    assert updated["id"] == created["id"]
    [listed] = h.store.list_memories("health")
    assert listed.text == "Walk 30 minutes every day"
    event = h.events("memory_curated")[-1]
    assert event["action"] == "edit" and event["memory_id"] == created["id"]


def test_edit_memory_refuses_bad_changes(h):
    created = h.client.post("/api/spaces/health/memories", json={"text": "Walk"}).json()
    assert h.client.patch(f"/api/memories/{created['id']}", json={}).status_code == 422
    assert h.client.patch(f"/api/memories/{created['id']}", json={"type": "nope"}).status_code == 422
    assert h.client.patch(f"/api/memories/{created['id']}", json={"importance": 9}).status_code == 422
    assert h.client.patch(f"/api/memories/{created['id']}", json={"space": "nope"}).status_code == 422
    assert h.client.patch("/api/memories/m-nope", json={"text": "x"}).status_code == 404


def test_move_memory_updates_files_and_indexes(fh):
    created = fh.client.post("/api/spaces/health/memories", json={"text": "Kitchen tiles are white"}).json()
    r = fh.client.patch(f"/api/memories/{created['id']}", json={"space": "kitchen-renovation"})
    assert r.status_code == 200
    assert r.json()["space"] == "kitchen-renovation"
    assert fh.store.list_memories("health") == []
    [moved] = fh.store.list_memories("kitchen-renovation")
    assert moved.id == created["id"] and moved.space == "kitchen-renovation"
    if fh.store_kind == "file":
        assert not [p for p in (fh.library_dir / "Spaces" / "health").glob("*.md")
                    if p.name not in ("To-dos.md", "Health.md")]
        health_index = (fh.library_dir / "Spaces" / "health" / "Health.md").read_text(encoding="utf-8")
        kitchen_index = (fh.library_dir / "Spaces" / "kitchen-renovation" / "Kitchen Renovation.md").read_text(encoding="utf-8")
        assert "Kitchen tiles are white" not in health_index
        assert "[[Spaces/kitchen-renovation/" in kitchen_index
        assert "Kitchen tiles are white" in kitchen_index
    event = fh.events("memory_curated")[-1]
    assert event["action"] == "move" and event["space"] == "kitchen-renovation"


def test_edit_an_approved_memory_from_a_capture(fh):
    fh.llm.filing_results = [SEGMENTS, FILING]
    fh.hand_off_text("c1", "White tiles, order them, pottery")
    fh.worker.run_once()
    [capture] = fh.client.get("/api/review").json()["captures"]
    pid = capture["proposals"][0]["id"]
    fh.client.post("/api/review/actions", json={"action": "approve", "proposal_id": pid})
    [memory] = fh.client.get("/api/spaces/kitchen-renovation/memories").json()["memories"]
    assert memory["source"] == "c1"
    r = fh.client.patch(f"/api/memories/{memory['id']}", json={"text": "Tiles: white, matte."})
    assert r.status_code == 200
    [edited] = fh.store.list_memories("kitchen-renovation")
    assert (edited.text, edited.source) == ("Tiles: white, matte.", "c1")


# --- Delete ---------------------------------------------------------------------------------


def test_delete_memory_removes_it_and_logs(h):
    created = h.client.post("/api/spaces/health/memories", json={"text": "Temporary"}).json()
    r = h.client.delete(f"/api/memories/{created['id']}")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert h.store.list_memories("health") == []
    assert h.client.delete(f"/api/memories/{created['id']}").status_code == 404
    event = h.events("memory_curated")[-1]
    assert event["action"] == "delete" and event["memory_id"] == created["id"]


# --- Obsidian index ---------------------------------------------------------------------------


def test_obsidian_index_is_not_listed_as_a_memory_and_links_todos(fh):
    fh.llm.filing_results = [SEGMENTS, FILING]
    fh.hand_off_text("c1", "White tiles, order them, pottery")
    fh.worker.run_once()
    [capture] = fh.client.get("/api/review").json()["captures"]
    todo_id = capture["proposals"][1]["id"]
    fh.client.post("/api/review/actions", json={"action": "approve", "proposal_id": todo_id})
    detail = fh.client.get("/api/spaces/kitchen-renovation/memories").json()
    assert detail["memories"] == []
    assert detail["todos"] == [{"text": "Order tiles", "done": False}]
    index = (fh.library_dir / "Spaces" / "kitchen-renovation" / "Kitchen Renovation.md").read_text(encoding="utf-8")
    assert "[[Spaces/kitchen-renovation/To-dos|Open the To-do checklist]]" in index
    assert "- [ ] Order tiles" in index
    assert fh.client.post("/api/library/refresh-index").json() == {"ok": True}


# --- Space context inspector --------------------------------------------------------------------


def test_space_context_shows_exact_prompt_and_included_memories(h):
    h.client.post("/api/spaces/health/memories", json={"text": "Sleep 8 hours", "type": "preference"})
    h.client.post("/api/spaces/health/memories", json={"text": "Doctor on Friday", "type": "fact"})
    r = h.client.get("/api/spaces/health/context")
    assert r.status_code == 200
    data = r.json()
    assert data["space"]["name"] == "Health"
    assert data["model"] == h.config.model
    assert data["num_ctx"] == 16000
    assert data["memories_in_space"] == 2
    assert data["memories_in_prefix"] == 2
    assert data["truncated"] is False
    assert data["estimated_tokens"] == math.ceil(len(data["prompt"]) / 3)
    assert "Sleep 8 hours" in data["prompt"] and "Doctor on Friday" in data["prompt"]
    assert "Health" in data["prompt"]
    assert sorted(m["text"] for m in data["memories"]) == ["Doctor on Friday", "Sleep 8 hours"]
    assert all(m["included"] for m in data["memories"])
    # The preview lists Memories in the same order as the prompt, same as a real Ask.
    positions = [data["prompt"].index(m["line"]) for m in data["memories"]]
    assert positions == sorted(positions)


def test_space_context_marks_memories_dropped_by_the_context_window(h):
    h.client.post("/api/spaces/health/memories", json={"text": "Sleep 8 hours"})
    h.config.num_ctx = 100
    data = h.client.get("/api/spaces/health/context").json()
    assert data["truncated"] is True
    assert data["memories_in_space"] == 1
    assert data["memories_in_prefix"] == 0
    assert data["memories"][0]["included"] is False
    assert "Sleep 8 hours" not in data["prompt"]


# --- Activity feed -------------------------------------------------------------------------------


def test_activity_lists_newest_events_first_and_honours_limit(h):
    h.hand_off_text("c1", "Buy tiles")
    h.worker.run_once()
    created = h.client.post("/api/spaces/health/memories", json={"text": "Sleep 8 hours"}).json()
    r = h.client.get("/api/activity?limit=2")
    assert r.status_code == 200
    data = r.json()
    assert len(data["events"]) == 2
    assert data["total"] >= 3
    assert data["events"][0]["type"] == "memory_curated"
    assert data["events"][0]["memory_id"] == created["id"]
    assert data["events"][1]["type"] == "capture_processed"
    all_events = h.client.get("/api/activity").json()["events"]
    assert all_events[0]["time"] >= all_events[-1]["time"]


# --- Auth and pages ------------------------------------------------------------------------------


@pytest.mark.parametrize("method,path", [
    ("get", "/api/library/overview"),
    ("post", "/api/library/refresh-index"),
    ("get", "/api/spaces/health/memories"),
    ("post", "/api/spaces/health/memories"),
    ("patch", "/api/memories/m-1"),
    ("delete", "/api/memories/m-1"),
    ("get", "/api/spaces/health/context"),
    ("get", "/api/activity"),
    ("get", "/api/connectivity"),
])
def test_new_api_calls_need_the_token(h, method, path):
    assert getattr(h.anon, method)(path).status_code == 401
    wrong = getattr(h.anon, method)(path, headers={"X-Onsaemiro-Token": "nope"})
    assert wrong.status_code == 401


def test_new_mac_pages_are_served_and_linked(h):
    spaces_page = h.anon.get("/spaces")
    assert spaces_page.status_code == 200 and "text/html" in spaces_page.headers["content-type"]
    assert "Refresh Obsidian links" in spaces_page.text
    context_page = h.anon.get("/context")
    assert context_page.status_code == 200 and "Prompt the model receives" in context_page.text
    activity_page = h.anon.get("/activity")
    assert activity_page.status_code == 200 and "Model proposals and Review" in activity_page.text
    for page in ("/review", "/ask", "/report", "/"):
        html = h.anon.get(page).text
        for href in ('href="/spaces"', 'href="/context"', 'href="/activity"'):
            assert href in html


# --- Connectivity provisions -------------------------------------------------------


def test_connectivity_lists_provisions_with_default_and_tailscale_url(h, tmp_path, monkeypatch):
    monkeypatch.setenv("ONSAEMIRO_APP_SUPPORT", str(tmp_path))
    r = h.client.get("/api/connectivity")
    assert r.status_code == 200
    data = r.json()
    assert data["default"] == "router-wireguard"
    assert data["provisions"][0]["id"] == "router-wireguard"
    assert data["provisions"][0]["enabled"] is True
    assert data["provisions"][0]["url"] == "https://192.168.1.20:8765/app/" or data["provisions"][0]["url"].endswith("/app/")
    assert data["provisions"][1]["id"] == "tailscale"
    assert data["provisions"][1]["enabled"] is False
    assert data["provisions"][1]["url"] == ""
    (tmp_path / "connections.json").write_text(json.dumps({
        "routerEnabled": True, "tailscaleEnabled": True, "defaultRoute": "router-wireguard",
    }))
    (tmp_path / "tunnel-status.json").write_text(json.dumps({
        "state": "running", "url": "https://onsaemiro-base.example.ts.net/app/",
    }))
    data = h.client.get("/api/connectivity").json()
    assert data["default"] == "router-wireguard"
    assert data["provisions"][1]["enabled"] is True
    assert data["provisions"][1]["url"] == "https://onsaemiro-base.example.ts.net/app/"
    # When the router provision is disabled, tailscale becomes the default.
    (tmp_path / "connections.json").write_text(json.dumps({
        "routerEnabled": False, "tailscaleEnabled": True, "defaultRoute": "router-wireguard",
    }))
    data = h.client.get("/api/connectivity").json()
    assert data["default"] == "tailscale"
    assert data["provisions"][0]["enabled"] is False
