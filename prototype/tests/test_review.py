# SPDX-License-Identifier: Apache-2.0
"""Ticket 04: review actions write the Library and log the Filing events."""

import datetime as dt

import pytest
import yaml

from .test_processing import FILING, SEGMENTS


@pytest.fixture
def pending(h):
    h.llm.filing_results = [SEGMENTS, FILING]
    h.hand_off_text("c1", "White tiles, order them, pottery")
    h.worker.run_once()
    return h


def proposals(h):
    caps = h.client.get("/api/review").json()["captures"]
    return caps[0]["proposals"] if caps else []


def act(h, **body):
    return h.client.post("/api/review/actions", json=body)


def front_matter(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    fm, body = text[4:].split("\n---\n", 1)
    return yaml.safe_load(fm), body.strip()


def test_approving_a_memory_writes_one_markdown_file_in_its_space(pending):
    fh = pending
    memory_id = proposals(fh)[0]["id"]
    r = act(fh, action="approve", proposal_id=memory_id)
    assert r.status_code == 200
    [m] = fh.store.list_memories("kitchen-renovation")
    assert m.text == "Kitchen tiles will be white."
    assert m.type == "decision"
    assert m.source == "c1"
    assert m.created == dt.date(2026, 12, 10)
    if fh.store_kind == "file":
        [path] = [p for p in (fh.library_dir / "Spaces" / "kitchen-renovation").glob("*.md")
                  if p.name not in ("To-dos.md", "Kitchen Renovation.md")]
        fm, body = front_matter(path)
        assert body == "Kitchen tiles will be white."
        assert set(fm) >= {"id", "type", "space", "links", "people", "things", "importance", "language", "created", "source"}
        assert fm["type"] == "decision"
        assert fm["space"] == "kitchen-renovation"
        assert fm["people"] == ["Anna"]
        assert fm["things"] == ["tiles"]
        assert fm["importance"] == 2
        assert fm["language"] == "en"
        assert fm["created"] == dt.date(2026, 12, 10)
        assert fm["source"] == "c1"


def test_approving_a_todo_adds_an_open_item_to_the_spaces_checklist(pending):
    todo_id = proposals(pending)[1]["id"]
    act(pending, action="approve", proposal_id=todo_id)
    [todo] = pending.store.list_todos("kitchen-renovation")
    assert todo.text == "Order tiles"
    assert todo.done is False
    assert pending.store.list_memories("kitchen-renovation") == []
    if pending.store_kind == "file":
        text = (pending.library_dir / "Spaces" / "kitchen-renovation" / "To-dos.md").read_text(encoding="utf-8")
        assert "- [ ] Order tiles" in text


def test_approve_all_approves_every_remaining_proposal_of_one_capture(pending):
    act(pending, action="delete", proposal_id=proposals(pending)[2]["id"])
    r = act(pending, action="approve_all", capture_id="c1")
    assert r.status_code == 200
    assert pending.client.get("/api/review").json()["captures"] == []
    assert len(pending.store.list_memories("kitchen-renovation")) == 1
    assert len(pending.store.list_todos("kitchen-renovation")) == 1
    assert pending.store.list_memories("unsure") == []
    assert len(pending.events("item_approved")) == 2


def test_move_changes_the_space_and_logs_a_fix(pending):
    pid = proposals(pending)[2]["id"]
    r = act(pending, action="move", proposal_id=pid, space="health")
    assert r.status_code == 200
    moved = next(p for p in r.json()["proposals"] if p["id"] == pid)
    assert moved["space"] == "health"
    [fix] = pending.events("item_fixed")
    assert fix["fix"] == "move" and fix["proposal_id"] == pid
    act(pending, action="approve", proposal_id=pid)
    assert [m.text for m in pending.store.list_memories("health")] == ["Maybe learn pottery."]
    [approved] = pending.events("item_approved")
    assert approved["fixed"] is True


def test_edit_changes_text_or_type_and_logs_a_fix(pending):
    pid = proposals(pending)[0]["id"]
    act(pending, action="edit", proposal_id=pid, text="Tiles: white, matte.")
    act(pending, action="edit", proposal_id=pid, type="fact")
    p = proposals(pending)[0]
    assert (p["text"], p["type"]) == ("Tiles: white, matte.", "fact")
    assert [e["fix"] for e in pending.events("item_fixed")] == ["edit", "edit"]
    act(pending, action="approve", proposal_id=pid)
    [m] = pending.store.list_memories("kitchen-renovation")
    assert (m.text, m.type) == ("Tiles: white, matte.", "fact")


def test_edit_can_turn_a_memory_into_a_todo(pending):
    pid = proposals(pending)[0]["id"]
    act(pending, action="edit", proposal_id=pid, type="todo")
    act(pending, action="approve", proposal_id=pid)
    assert [t.text for t in pending.store.list_todos("kitchen-renovation")] == ["Kitchen tiles will be white."]


def test_delete_removes_the_proposal_without_writing_to_the_library(pending):
    pid = proposals(pending)[0]["id"]
    act(pending, action="delete", proposal_id=pid)
    assert pid not in [p["id"] for p in proposals(pending)]
    assert pending.store.list_memories("kitchen-renovation") == []
    [fix] = pending.events("item_fixed")
    assert fix["fix"] == "delete"


def test_approving_unchanged_logs_item_approved_without_a_fix(pending):
    pid = proposals(pending)[0]["id"]
    act(pending, action="approve", proposal_id=pid)
    [e] = pending.events("item_approved")
    assert e["proposal_id"] == pid and e["fixed"] is False
    assert pending.events("item_fixed") == []


def test_approved_and_deleted_proposals_leave_the_pending_list(pending):
    ids = [p["id"] for p in proposals(pending)]
    act(pending, action="approve", proposal_id=ids[0])
    act(pending, action="delete", proposal_id=ids[1])
    assert [p["id"] for p in proposals(pending)] == [ids[2]]
    act(pending, action="approve", proposal_id=ids[2])
    assert pending.client.get("/api/review").json()["captures"] == []


def test_wanted_this_sooner_logs_one_event_per_tap(pending):
    assert pending.client.post("/api/captures/c1/wanted-sooner").json() == {"ok": True}
    pending.client.post("/api/captures/c1/wanted-sooner")
    events = pending.events("wanted_sooner")
    assert len(events) == 2 and events[0]["capture_id"] == "c1"


def test_wanted_this_sooner_for_an_unknown_capture_is_refused(h):
    assert h.client.post("/api/captures/nope/wanted-sooner").status_code == 404


@pytest.mark.parametrize(
    "body,status",
    [
        ({"action": "approve", "proposal_id": "nope~1"}, 404),
        ({"action": "approve", "proposal_id": "c1~99"}, 404),
        ({"action": "move", "proposal_id": "c1~1", "space": "nowhere"}, 422),
        ({"action": "move", "proposal_id": "c1~1", "space": "kitchen-renovation"}, 422),
        ({"action": "edit", "proposal_id": "c1~1"}, 422),
        ({"action": "edit", "proposal_id": "c1~1", "text": "  "}, 422),
        ({"action": "explode", "proposal_id": "c1~1"}, 422),
        ({"action": "approve_all"}, 422),
    ],
)
def test_bad_review_actions_are_refused(pending, body, status):
    r = act(pending, **body)
    assert r.status_code == status
    assert r.json()["error"]
    assert pending.events("item_approved") == pending.events("item_fixed") == []


def test_a_proposal_cannot_be_approved_twice(pending):
    pid = proposals(pending)[0]["id"]
    act(pending, action="approve", proposal_id=pid)
    assert act(pending, action="approve", proposal_id=pid).status_code == 409
    assert len(pending.store.list_memories("kitchen-renovation")) == 1


def test_review_page_marks_unsure_and_offers_the_actions(h):
    text = h.anon.get("/review").text
    for marker in ["unsure", "approve_all", "wanted-sooner", '"move"', '"edit"', '"delete"']:
        assert marker in text


@pytest.mark.parametrize("bad", ["../..", "..", "../library", "a/b", "..\\x"])
def test_ids_from_requests_cannot_leave_the_captures_folder(fh, bad):
    outside = fh.library_dir.parent / "meta.json"
    outside.write_text('{"id": "x"}', encoding="utf-8")
    assert fh.client.post("/api/review/actions", json={"action": "approve_all", "capture_id": bad}).status_code == 404
    assert fh.client.post("/api/review/actions", json={"action": "approve", "proposal_id": f"{bad}~1"}).status_code == 404
    with pytest.raises(Exception):
        fh.store.get_capture(bad)
