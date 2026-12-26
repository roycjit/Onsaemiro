# SPDX-License-Identifier: Apache-2.0
"""Phase 2/3: templates, sources, briefs, consolidation and Hex meetings."""

from __future__ import annotations

import datetime as dt

from companion.models import Memory


def test_a_capture_template_adds_guidance_to_the_filing_prompt(h):
    h.client.post("/api/captures", data={
        "capture_id": "c2", "kind": "text", "captured_at": "2026-12-10T08:30:00+01:00",
        "text": "Weekly sync: we decided to ship Friday. Anna sends the report on Monday.", "template": "meeting",
    })
    assert h.store.get_capture("c2").template == "meeting"
    h.worker.run_once()
    assert "This Capture is from a meeting or call" in h.llm.file_calls[0].system
    r = h.client.get("/api/review").json()["captures"]
    assert r[0]["summary"]


def test_templates_api_lists_builtin_and_local_file(h):
    r = h.client.get("/api/templates")
    assert r.status_code == 200
    ids = {t["id"] for t in r.json()["templates"]}
    assert {"standard", "meeting", "brain-dump", "to-dos"} <= ids


def test_sources_are_stored_as_plain_markdown_and_listed(fh):
    r = fh.client.post("/api/sources", json={
        "title": "WHO guideline", "kind": "web", "url": "https://example.test/who",
        "tags": ["health", "reference"], "text": "Wash hands for 20 seconds.",
    })
    assert r.status_code == 200
    source = r.json()["source"]
    assert source["id"].startswith("src-")
    assert (fh.library_dir / "Sources").is_dir()
    files = list((fh.library_dir / "Sources").glob("*.md"))
    assert len(files) == 1
    text = files[0].read_text()
    assert "WHO guideline" in text and "Wash hands for 20 seconds." in text
    listed = fh.client.get("/api/sources").json()["sources"]
    assert listed[0]["title"] == "WHO guideline"
    detail = fh.client.get(f"/api/sources/{source['id']}").json()["source"]
    assert detail["content"] == "Wash hands for 20 seconds."
    assert fh.client.delete(f"/api/sources/{source['id']}").status_code == 200
    assert fh.client.get("/api/sources").json()["sources"] == []


def test_brief_is_rebuilt_from_space_memories_and_todos(h):
    h.store.create_memory(Memory(id="m1", type="decision", space="kitchen-renovation",
                                 text="Kitchen tiles will be white.", created=dt.date(2026, 12, 1), language="en"))
    h.store._append_todo("kitchen-renovation", "Order tiles")
    r = h.client.get("/api/spaces/kitchen-renovation/brief")
    assert r.status_code == 200
    brief = r.json()
    assert "Kitchen tiles will be white." in brief["markdown"]
    assert "Order tiles" in brief["markdown"]
    assert "Decisions" in brief["markdown"]
    assert "Open questions" in brief["markdown"] or "To-dos" in brief["markdown"]


def test_consolidation_finds_and_can_merge_duplicate_memories(h):
    h.store.create_memory(Memory(id="m1", type="fact", space="health", text="I sleep better without evening training.",
                                 created=dt.date(2026, 12, 1), language="en"))
    h.store.create_memory(Memory(id="m2", type="fact", space="health", text="I sleep better without evening training",
                                 created=dt.date(2026, 12, 2), language="en"))
    scan = h.client.get("/api/consolidate").json()
    assert any({m["id"] for m in group["memories"]} == {"m1", "m2"} for group in scan["duplicate_memories"])
    merged = h.client.post("/api/consolidate/merge", json={"space_id": "health", "keep_id": "m1", "delete_ids": ["m2"]})
    assert merged.status_code == 200
    assert len(h.store.list_memories("health")) == 1
    assert h.store.list_memories("health")[0].id == "m1"


def test_hex_meeting_import_creates_source_and_meeting_capture(h, monkeypatch):
    class R:
        def __init__(self, code, out):
            self.returncode = code
            self.stdout = out
            self.stderr = ""

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[-4:] == ["meetings", "list", "--limit", "20"] or "list" in cmd:
            return R(0, '{"version":1,"meetings":[{"id":"1790000500000-1002","title":"Design sync","timestamp_ms":1790000500000,"duration_ms":600000,"status":"complete"}]}')
        if "show" in cmd:
            return R(0, '{"version":1,"meeting":{"id":"1790000500000-1002","title":"Design sync","tags":["client-work"]},"notes":{"title":"Design sync","summary":"We agreed to ship Friday."},"entries":[{"source":"microphone","start_ms":0,"end_ms":5000,"text":"We agreed to ship Friday.","speaker":"s1"}],"speakers":[{"id":"s1","name":"Anna"}]}')
        return R(1, "")

    monkeypatch.setattr("companion.hex_meetings.subprocess.run", fake_run)
    r = h.client.post("/api/import/hex-meetings")
    assert r.status_code == 200
    result = r.json()
    assert result["imported"] == 1
    sources = h.client.get("/api/sources").json()["sources"]
    assert any(s["kind"] == "meeting" and "Design sync" in s["title"] for s in sources)
    caps = [m for m in h.store.list_captures() if "Design sync" in (m.transcript or "") or m.id.startswith("hm-")]
    assert caps and caps[0].kind == "text"
    assert caps[0].template == "meeting"
    again = h.client.post("/api/import/hex-meetings").json()
    assert again["imported"] == 0


def test_phase23_pages_and_custom_template_api(h):
    for page, marker in [("/sources", "Sources"), ("/research", "Deep Research"), ("/consolidate", "Consolidate")]:
        r = h.anon.get(page)
        assert r.status_code == 200 and marker in r.text
    r = h.client.post("/api/templates", json={"id": "weekly-review", "name": "Weekly review", "addendum": "Summarize wins and next week's priorities."})
    assert r.status_code == 200
    assert any(t["id"] == "weekly-review" for t in r.json()["templates"])
    assert h.client.post("/api/sources", json={"text": ""}).status_code == 422


def test_space_cloud_policy_and_cloud_ask_gate_with_egress_log(h):
    from companion.adapters.fakes import FakeLanguageModel
    cloud = FakeLanguageModel()
    cloud.answer_results = [{"answer": "Cloud says hi.", "language": "en", "memory_ids": []}]
    h.services.asker.cloud_llm = cloud
    base = {"space_id": "health", "conversation_id": "cl", "channel": "laptop", "mode": "typed", "question": "Hi?"}
    refused = h.client.post("/api/ask", data={**base, "use_cloud": "1"})
    assert refused.status_code == 403
    assert h.client.put("/api/spaces/health/policy", json={"cloud_allowed": True}).status_code == 200
    r = h.client.post("/api/ask", data={**base, "use_cloud": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["answer"] == "Cloud says hi."
    assert len(cloud.answer_calls) == 1
    trust = h.client.get("/api/trust").json()
    assert trust["spaces"][1]["id"] == "health" and trust["spaces"][1]["cloud_allowed"] is True
    assert any(e["type"] == "cloud_export" and e["space"] == "health" for e in trust["egress"])


def test_language_preferences_update_whisper_list(h):
    r = h.client.get("/api/settings")
    assert r.status_code == 200 and "en" in r.json()["languages"]
    h.services.stt.languages = ["en", "de"]
    r = h.client.put("/api/settings/languages", json={"languages": ["en", "de", "fr"]})
    assert r.status_code == 200
    assert h.config.whisper_languages == ["en", "de", "fr"]
    assert h.services.stt.languages == ["en", "de", "fr"]
    assert h.client.put("/api/settings/languages", json={"languages": ["not-a-code"]}).status_code == 422


def test_challenges_can_be_added_listed_and_resolved(h):
    h.store.create_memory(Memory(id="m-ch", type="fact", space="health", text="Walking helps.",
                                 created=dt.date(2026, 12, 1), language="en"))
    r = h.client.post("/api/challenges", json={"target_type": "memory", "target_id": "m-ch", "text": "Is this always true?"})
    assert r.status_code == 200
    cid = r.json()["challenge"]["id"]
    assert len(h.client.get("/api/challenges", params={"target_type": "memory", "target_id": "m-ch"}).json()["challenges"]) == 1
    resolved = h.client.post(f"/api/challenges/{cid}/resolve", json={"resolution": "Only when consistent."})
    assert resolved.status_code == 200 and resolved.json()["challenge"]["status"] == "resolved"


def test_calendar_context_reads_ics_and_capture_context_reaches_prompt(h, tmp_path):
    ics = tmp_path / "calendar.ics"
    ics.write_text("BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Kitchen renovation planning\nDTSTART:20261210T080000Z\nDTEND:20261210T090000Z\nLOCATION:Office\nATTENDEE;CN=Anna:mailto:anna@example.test\nEND:VEVENT\nEND:VCALENDAR\n", encoding="utf-8")
    h.config.calendar_ics = str(ics)
    r = h.client.get("/api/calendar/now")
    assert r.status_code == 200
    body = r.json()
    assert body["event"]["title"] == "Kitchen renovation planning"
    assert body["suggested_space"] == "kitchen-renovation"
    assert "Anna" in body["context"]
    h.client.post("/api/captures", data={
        "capture_id": "cc", "kind": "text", "captured_at": "2026-12-10T09:00:00+01:00",
        "text": "We decided to order the tiles.", "context": body["context"],
    })
    h.worker.run_once()
    assert "Calendar event: Kitchen renovation planning" in h.llm.file_calls[0].user


def test_export_zip_and_share_capture(fh):
    import io
    import zipfile
    fh.hand_off_text("c1", "Hello library")
    r = fh.client.get("/api/export")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    assert any(name.endswith("spaces.md") for name in names)
    shared = fh.client.post("/api/share", json={"title": "Shared link", "text": "Read this later", "url": "https://example.test"})
    assert shared.status_code == 200
    cid = shared.json()["capture_id"]
    assert "Shared link" in fh.store.read_raw(cid).decode() and "https://example.test" in fh.store.read_raw(cid).decode()


def test_assistant_can_be_created_run_and_respects_schedule(h):
    from companion import assistants
    h.llm.answer_results = [
        {"answer": "One.", "language": "en", "memory_ids": []},
        {"answer": "Two.", "language": "en", "memory_ids": []},
    ]
    r = h.client.post("/api/assistants", json={"name": "Health check", "space_id": "health", "question": "How am I?", "schedule_minutes": 60})
    assert r.status_code == 200
    aid = r.json()["assistant"]["id"]
    run = h.client.post(f"/api/assistants/{aid}/run")
    assert run.status_code == 200 and run.json()["answer"] == "One."
    assert h.events("assistant_run")[0]["assistant_id"] == aid
    assert assistants.run_due(h.store, h.clock, h.config.library_dir, h.services.asker) == []
    h.clock.advance(minutes=61)
    ran = assistants.run_due(h.store, h.clock, h.config.library_dir, h.services.asker)
    assert len(ran) == 1 and ran[0]["answer"] == "Two."
    assert h.client.delete(f"/api/assistants/{aid}").status_code == 200
