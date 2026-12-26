# SPDX-License-Identifier: Apache-2.0
from pathlib import Path


def test_todos_can_be_added_listed_and_toggled(h):
    r = h.client.post("/api/todos", json={"space": "kitchen-renovation", "text": "  Book the   dentist  "})
    assert r.status_code == 200
    assert r.json()["todo"] == {"space": "kitchen-renovation", "text": "Book the dentist", "done": False}

    r = h.client.get("/api/todos")
    assert r.status_code == 200
    todos = r.json()["todos"]
    assert len(todos) == 1
    assert todos[0] == {
        "space": "kitchen-renovation", "space_name": "Kitchen Renovation", "index": 0,
        "text": "Book the dentist", "done": False,
    }

    r = h.client.patch("/api/todos", json={"space": "kitchen-renovation", "index": 0, "done": True})
    assert r.status_code == 200
    assert r.json()["todo"]["done"] is True
    todos = h.client.get("/api/todos").json()["todos"]
    assert todos[0]["done"] is True

    r = h.client.patch("/api/todos", json={"space": "kitchen-renovation", "index": 0, "done": False})
    assert r.status_code == 200 and r.json()["todo"]["done"] is False

    events = h.events()
    assert [e["type"] for e in events] == ["todo_added", "todo_updated", "todo_updated"]


def test_todos_reject_bad_input(h):
    assert h.client.post("/api/todos", json={"space": "kitchen-renovation", "text": "   "}).status_code == 422
    assert h.client.post("/api/todos", json={"space": "nope", "text": "x"}).status_code == 404
    assert h.client.patch("/api/todos", json={"space": "kitchen-renovation", "index": "x"}).status_code == 422
    assert h.client.patch("/api/todos", json={"space": "kitchen-renovation", "index": 0, "done": True}).status_code == 404


def test_todo_toggle_rejects_unknown_and_traversal_spaces(fh):
    # An unknown Space id (including a path-traversal attempt) must be refused
    # before any file is touched; a paired device token must not be able to
    # rewrite arbitrary To-dos.md files.
    evil = fh.library_dir / "outside" / "To-dos.md"
    evil.parent.mkdir(parents=True, exist_ok=True)
    evil.write_text("# To-dos\n\n- [ ] keep me\n", encoding="utf-8")
    for space in ("nope", "../outside", "../../outside"):
        r = fh.client.patch("/api/todos", json={"space": space, "index": 0, "done": True})
        assert r.status_code == 404, space
    assert evil.read_text(encoding="utf-8") == "# To-dos\n\n- [ ] keep me\n"


def test_file_todo_toggle_keeps_markdown_shape(fh):
    path = Path(fh.library_dir) / "Spaces" / "kitchen-renovation" / "To-dos.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# To-dos\n\n- [ ] first\n- [x] second\n", encoding="utf-8")

    r = fh.client.patch("/api/todos", json={"space": "kitchen-renovation", "index": 0, "done": True})
    assert r.status_code == 200
    assert path.read_text(encoding="utf-8") == "# To-dos\n\n- [x] first\n- [x] second\n"

    r = fh.client.patch("/api/todos", json={"space": "kitchen-renovation", "index": 1, "done": False})
    assert r.status_code == 200
    assert path.read_text(encoding="utf-8") == "# To-dos\n\n- [x] first\n- [ ] second\n"


def test_todos_page_is_served(fh):
    r = fh.client.get("/todos")
    assert r.status_code == 200
    assert "To-dos" in r.text and "/api/todos" in r.text
