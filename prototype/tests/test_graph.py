# SPDX-License-Identifier: Apache-2.0
"""Knowledge graph view and independent cloud restructuring analysis."""

from __future__ import annotations

import datetime as dt
import json

from companion.adapters.fakes import FakeLanguageModel
from companion.models import Memory


def seed_graph(fh):
    fh.store.create_memory(Memory(id="m1", type="decision", space="kitchen-renovation",
                                  text="Kitchen tiles will be white.", people=["Anna"], things=["tiles"],
                                  importance=2, created=dt.date(2026, 12, 1), source="c1"))
    fh.store.create_memory(Memory(id="m2", type="todo", space="kitchen-renovation",
                                  text="Order tiles from the supplier.", people=[], things=["tiles", "supplier"],
                                  importance=3, created=dt.date(2026, 12, 2)))
    fh.store.create_memory(Memory(id="m3", type="fact", space="health",
                                  text="Sleep is better without late training.", people=[], things=["sleep"],
                                  importance=2, created=dt.date(2026, 12, 3)))
    fh.store.append_event({"type": "capture_received", "time": fh.clock.now().isoformat(),
                           "capture_id": "c1", "kind": "text"})


PROPOSAL = {
    "summary": "Group kitchen decisions separately from health; make the tile supplier explicit.",
    "proposed_spaces": [
        {"id": "kitchen", "name": "Kitchen", "kind": "Project", "purpose": "Kitchen renovation work",
         "memory_ids": ["m1", "m2"]},
        {"id": "wellbeing", "name": "Wellbeing", "kind": "Area", "purpose": "Sleep and health",
         "memory_ids": ["m3"]},
    ],
    "clusters": [
        {"id": "tiles", "name": "Tiles", "description": "Tile choice and ordering",
         "memory_ids": ["m1", "m2"], "rationale": "Shared entity tiles"}
    ],
    "entities": [
        {"name": "Anna", "kind": "person", "memory_ids": ["m1"], "rationale": "Tiler/partner"},
        {"name": "Tile supplier", "kind": "organization", "memory_ids": ["m2"], "rationale": "Supplier to order from"},
    ],
    "relationships": [
        {"source": "Anna", "target": "Kitchen", "type": "works_on", "evidence_memory_ids": ["m1"],
         "rationale": "Anna chose tiles"}
    ],
    "moves": [
        {"memory_id": "m3", "current_space": "health", "proposed_space": "wellbeing", "reason": "Rename to Area"}
    ],
    "new_links": [
        {"memory_id": "m2", "space_ids": ["kitchen"], "reason": "Order belongs to the kitchen project"}
    ],
    "gaps": ["No deadline or budget for the kitchen project."],
    "notes": "This is an independent proposal only.",
}


def configure_cloud(h, proposal=None):
    cloud = FakeLanguageModel()
    cloud.filing_results = [proposal or PROPOSAL]
    h.services.cloud_llm = cloud
    h.config.cloud_api_url = "https://cloud.example/v1"
    h.config.cloud_model = "cloud-test"
    return cloud


def test_local_graph_endpoint_reports_spaces_entities_and_stats(fh):
    seed_graph(fh)
    r = fh.client.get("/api/graph")
    assert r.status_code == 200
    data = r.json()
    local = data["local"]
    assert local["scope"] == "all"
    assert local["stats"] == {
        "spaces": 2, "memories": 3, "people": 1, "things": 3, "entities": 4,
        "memory_links": 0, "memory_source_links": 1, "isolated_memories": 0,
    }
    assert [sp["memory_count"] for sp in local["spaces"]] == [2, 1]
    assert [m["id"] for m in local["memories"]] == ["m1", "m2", "m3"]
    assert {"name": "tiles", "kind": "thing", "count": 2}["name"] in [e["name"] for e in local["entities"]]
    assert data["cloud"]["available"] is False
    scoped = fh.client.get("/api/graph?space_id=health").json()["local"]
    assert scoped["scope"] == "health" and [m["id"] for m in scoped["memories"]] == ["m3"]


def test_graph_cloud_requires_confirm_and_configuration(fh):
    seed_graph(fh)
    r = fh.client.post("/api/graph/cloud", json={"confirm": True})
    assert r.status_code == 422 and "cloud" in r.json()["error"].lower()
    configure_cloud(fh)
    r = fh.client.post("/api/graph/cloud", json={})
    assert r.status_code == 422
    assert fh.events("cloud_graph_analysis") == []


def test_cloud_restructure_stores_analysis_logs_egress_and_keeps_library_unchanged(fh):
    seed_graph(fh)
    cloud = configure_cloud(fh)
    before = {s["id"]: s["memory_count"] for s in fh.client.get("/api/graph").json()["local"]["spaces"]}
    r = fh.client.post("/api/graph/cloud", json={"confirm": True, "space_id": "all"})
    assert r.status_code == 200
    analysis = r.json()
    assert analysis["cloud_model"] == "cloud-test"
    assert analysis["scope"] == "all"
    assert analysis["metrics"] == {
        "local_spaces": 2, "proposed_spaces": 2, "clusters": 1, "entities": 2,
        "relationships": 1, "moves": 1, "new_links": 1, "gaps": 1,
    }
    assert analysis["proposal"]["proposed_spaces"][0]["memory_ids"] == ["m1", "m2"]
    assert "Kitchen tiles will be white." in cloud.file_calls[0].user
    assert cloud.file_calls[0].schema["required"][0] == "summary"

    # Library Spaces/Memories unchanged; proposal is stored separately and shown in GET.
    after = {s["id"]: s["memory_count"] for s in fh.client.get("/api/graph").json()["local"]["spaces"]}
    assert after == before
    stored = fh.client.get("/api/graph").json()["analysis"]
    assert stored["proposal"]["summary"] == PROPOSAL["summary"]
    saved = json.loads((fh.library_dir / "graph-analyses.json").read_text())
    assert saved["all"]["cloud_model"] == "cloud-test"

    [event] = fh.events("cloud_graph_analysis")
    assert event["scope"] == "all" and event["model"] == "cloud-test"
    assert event["memories_sent"] == 3 and event["spaces"] == 2
    assert "Kitchen tiles" not in str(event)
    trust = fh.client.get("/api/trust").json()
    assert any(e["type"] == "cloud_graph_analysis" for e in trust["egress"])


def test_cloud_restructure_rejects_unknown_memory_ids_and_bad_schema(fh):
    seed_graph(fh)
    configure_cloud(fh)
    fh.services.cloud_llm.filing_results = [{
        **PROPOSAL,
        "moves": [{"memory_id": "does-not-exist", "current_space": "health",
                   "proposed_space": "wellbeing", "reason": "x"}],
    }]
    r = fh.client.post("/api/graph/cloud", json={"confirm": True})
    assert r.status_code == 502 and "unknown Memory ids" in r.json()["error"]
    fh.services.cloud_llm.filing_results = [{"summary": "missing fields"}]
    r = fh.client.post("/api/graph/cloud", json={"confirm": True})
    assert r.status_code == 502 and "schema" in r.json()["error"]


def test_apply_cloud_proposal_updates_library_spaces_memories_and_links(fh):
    seed_graph(fh)
    configure_cloud(fh)
    assert fh.client.post("/api/graph/cloud", json={"confirm": True}).status_code == 200

    r = fh.client.post("/api/graph/apply", json={})
    assert r.status_code == 422
    r = fh.client.post("/api/graph/apply", json={"confirm": True, "space_id": "all"})
    assert r.status_code == 200
    result = r.json()["applied"]
    assert sorted(result["created_spaces"]) == ["kitchen", "wellbeing"]
    moved = {item["memory_id"]: (item["from"], item["to"]) for item in result["moved_memories"]}
    assert moved["m1"] == ("kitchen-renovation", "kitchen")
    assert moved["m2"] == ("kitchen-renovation", "kitchen")
    assert moved["m3"] == ("health", "wellbeing")
    assert result["added_links"] == [{"memory_id": "m2", "space_ids": ["kitchen"]}]
    assert result["skipped"] == []

    spaces = {s.id: s for s in fh.store.load_spaces()}
    assert {"kitchen", "wellbeing"} <= set(spaces)
    assert spaces["kitchen"].name == "Kitchen" and spaces["kitchen"].kind == "Project"
    assert spaces["wellbeing"].name == "Wellbeing" and spaces["wellbeing"].kind == "Area"
    text = (fh.library_dir / "spaces.md").read_text()
    assert "## Kitchen" in text and "## Wellbeing" in text
    assert fh.store.get_memory("m1").space == "kitchen"
    assert fh.store.get_memory("m3").space == "wellbeing"
    assert "kitchen" in fh.store.get_memory("m2").links
    assert fh.store.list_memories("kitchen-renovation") == []
    assert {m.id for m in fh.store.list_memories("kitchen")} == {"m1", "m2"}
    assert [m.id for m in fh.store.list_memories("wellbeing")] == ["m3"]

    stored = fh.client.get("/api/graph").json()["analysis"]
    assert stored["applied"]["applied_at"]
    [event] = fh.events("cloud_graph_applied")
    assert event["created_spaces"] == 2 and event["moved_memories"] == 3 and event["added_links"] == 1
    # Applying the same proposal twice is refused.
    r = fh.client.post("/api/graph/apply", json={"confirm": True, "space_id": "all"})
    assert r.status_code == 409


def test_graph_report_export_and_page_markers(fh):
    seed_graph(fh)
    assert fh.client.get("/api/graph/report").status_code == 404
    configure_cloud(fh)
    assert fh.client.post("/api/graph/cloud", json={"confirm": True}).status_code == 200
    report = fh.client.get("/api/graph/report?space_id=all")
    assert report.status_code == 200
    data = report.json()
    assert data["filename"] == "companion-graph-analysis-all.md"
    md = data["markdown"]
    assert "# Knowledge graph cloud analysis (all)" in md
    assert "## Proposed Spaces" in md and "Kitchen" in md and "Kitchen tiles will be white." in md
    assert "## Suggested moves" in md and "## New links" in md
    assert "cloud-test" in md

    html = fh.anon.get("/graph").text
    for marker in ["Knowledge graph", "graph-scope", "graph-cloud-run", "graph-confirm",
                   "graph-confirm-go", "Independent cloud restructuring", "graph-analysis",
                   "graph-export", "graph-apply", "graph-apply-dialog", "graph-apply-confirm"]:
        assert marker in html
    assert "/api/graph/cloud" in html and "/api/graph" in html and "/api/graph/apply" in html
    js = fh.anon.get("/common.js").text
    assert "/graph" in js
