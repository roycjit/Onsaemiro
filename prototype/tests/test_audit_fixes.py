# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the security/optimization audit fixes."""

from __future__ import annotations

import json

import httpx

from companion.adapters.openai_compat import OpenAICompatModel
from companion.models import CaptureMeta, Memory
from companion.store import parse_memory, render_memory


# --- Store caching (B1/B3) ----------------------------------------------------------


def test_file_store_caches_parsed_memories_and_picks_up_edits(fh, monkeypatch):
    path = fh.library_dir / "Spaces" / "health" / "m-h1.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_memory(Memory(
        id="m-h1", type="fact", space="health", text="Sleep 8 hours", created=None, language="en",
    )), encoding="utf-8")

    calls = {"n": 0}
    real = parse_memory

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr("companion.store.parse_memory", counting)
    assert [m.text for m in fh.store.list_memories("health")] == ["Sleep 8 hours"]
    after_first = calls["n"]
    assert [m.text for m in fh.store.list_memories("health")] == ["Sleep 8 hours"]
    assert calls["n"] == after_first  # second read used the cache

    path.write_text(render_memory(Memory(
        id="m-h1", type="fact", space="health", text="Sleep 9 hours", created=None, language="en",
    )), encoding="utf-8")
    assert [m.text for m in fh.store.list_memories("health")] == ["Sleep 9 hours"]
    assert calls["n"] == after_first + 1  # only the edited file was re-parsed


def test_file_store_caches_events_until_appended(fh, monkeypatch):
    fh.store.append_event({"type": "a", "time": "2026-12-10T09:00:00+01:00"})

    counter = {"n": 0}
    real_loads = json.loads

    def counting(raw, *args, **kwargs):
        counter["n"] += 1
        return real_loads(raw, *args, **kwargs)

    monkeypatch.setattr("companion.store.json.loads", counting)
    first = fh.store.read_events()
    assert len(first) == 1 and counter["n"] == 1
    second = fh.store.read_events()
    assert len(second) == 1
    assert counter["n"] == 1  # no re-parse while the log is unchanged

    fh.store.append_event({"type": "b", "time": "2026-12-10T09:01:00+01:00"})
    third = fh.store.read_events()
    assert [e["type"] for e in third] == ["a", "b"]
    assert counter["n"] == 3  # only the new line is parsed


def test_file_store_caches_capture_metadata(fh, monkeypatch):
    fh.hand_off_text("c1", "Buy tiles")
    calls = {"n": 0}
    original = CaptureMeta.model_validate_json.__func__

    def counting(cls, *args, **kwargs):
        calls["n"] += 1
        return original(cls, *args, **kwargs)

    monkeypatch.setattr(CaptureMeta, "model_validate_json", classmethod(counting))
    assert fh.store.get_capture("c1").id == "c1"
    assert fh.store.get_capture("c1").id == "c1"
    assert calls["n"] == 1
    fh.store.mark_transcribed("c1", "Buy tiles", "en")
    assert fh.store.get_capture("c1").transcript == "Buy tiles"
    assert calls["n"] == 2  # the write invalidated the cache


# --- Model adapter reuses one HTTP client (B4) --------------------------------------


def test_openai_adapter_reuses_one_http_client(monkeypatch):
    import companion.adapters.openai_compat as mod

    created = []
    replies = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            created.append((args, kwargs))

        def post(self, url, json=None, timeout=None, **kwargs):
            status, body = replies.pop(0)
            return httpx.Response(status, json=body, request=httpx.Request("POST", url))

    def reject(*args, **kwargs):
        raise AssertionError("adapter must reuse its httpx.Client, not call httpx.post/get")

    monkeypatch.setattr(mod.httpx, "Client", FakeClient)
    monkeypatch.setattr(mod.httpx, "post", reject)
    monkeypatch.setattr(mod.httpx, "get", reject)
    model = OpenAICompatModel("http://192.168.1.50:8000/v1", "m", 0)
    schema = {"type": "object"}
    for text in ("a", "b"):
        replies.append((200, {"choices": [{"message": {"content": json.dumps({"answer": text})}}]}))
        assert model.file("s", "u", schema) == {"answer": text}
    assert len(created) == 1


# --- Pack read must not write Briefs (B5) -------------------------------------------


def test_pack_read_does_not_write_brief_files(fh):
    fh.client.post("/api/spaces/kitchen-renovation/memories", json={"text": "Tiles are white"})
    brief_path = fh.library_dir / "Spaces" / "kitchen-renovation" / "Brief.md"
    assert not brief_path.exists()
    r = fh.client.get("/api/pack")
    assert r.status_code == 200
    assert not brief_path.exists(), "GET /api/pack must not write Brief.md"
    # The explicit brief endpoint still persists the file.
    assert fh.client.get("/api/spaces/kitchen-renovation/brief").status_code == 200
    assert brief_path.is_file()


# --- Unchanged Space index is not rewritten on read (B6) -----------------------------


def test_space_detail_does_not_rewrite_an_unchanged_index(fh, monkeypatch):
    assert fh.client.get("/api/spaces/health/memories").status_code == 200
    writes = []
    monkeypatch.setattr("companion.store._atomic_write", lambda path, text: writes.append(path))
    assert fh.client.get("/api/spaces/health/memories").status_code == 200
    assert writes == []
