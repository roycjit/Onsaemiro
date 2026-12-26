# SPDX-License-Identifier: Apache-2.0
"""Local scheduled assistants: a question for a Space run on the Base."""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from pathlib import Path

from .spaces import UNSURE
from .store import LibraryStore, NotFound

log = logging.getLogger(__name__)
FILE = "assistants.json"


class AssistantError(ValueError):
    pass


def _path(library_dir) -> Path:
    return Path(library_dir) / FILE


def _load(library_dir) -> list[dict]:
    path = _path(library_dir)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _save(library_dir, items: list[dict]) -> None:
    path = _path(library_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _find(items: list[dict], assistant_id: str) -> dict:
    for item in items:
        if item.get("id") == assistant_id:
            return item
    raise NotFound(f"no assistant {assistant_id}")


def list_assistants(library_dir) -> dict:
    return {"assistants": _load(library_dir)}


def create_assistant(store: LibraryStore, clock, library_dir, data: dict) -> dict:
    if not isinstance(data, dict):
        raise AssistantError("body must be a JSON object")
    name = " ".join(str(data.get("name") or "").split())
    question = " ".join(str(data.get("question") or "").split())
    space_id = str(data.get("space_id") or "").strip()
    if not name or not question:
        raise AssistantError("name and question are required")
    spaces = {s.id for s in [*store.load_spaces(), UNSURE]}
    if space_id not in spaces:
        raise AssistantError(f"unknown Space {space_id!r}")
    try:
        minutes = int(data.get("schedule_minutes") or 60)
    except (TypeError, ValueError):
        raise AssistantError("schedule_minutes must be an integer") from None
    if minutes < 1:
        raise AssistantError("schedule_minutes must be at least 1")
    now = clock.now()
    item = {
        "id": f"asst-{uuid.uuid4().hex[:10]}", "name": name, "question": question,
        "space_id": space_id, "schedule_minutes": minutes,
        "enabled": bool(data.get("enabled", True)), "created": now.isoformat(),
        "last_run_at": None, "last_answer": None,
    }
    items = _load(library_dir)
    items.append(item)
    _save(library_dir, items)
    store.append_event({"type": "assistant_added", "time": now.isoformat(), "assistant_id": item["id"],
                        "space": space_id})
    return {"assistant": item}


def delete_assistant(store: LibraryStore, clock, library_dir, assistant_id: str) -> dict:
    items = _load(library_dir)
    assistant = _find(items, assistant_id)
    items = [a for a in items if a.get("id") != assistant_id]
    _save(library_dir, items)
    store.append_event({"type": "assistant_removed", "time": clock.now().isoformat(), "assistant_id": assistant_id})
    return {"ok": True, "assistant": assistant}


def run_assistant(store: LibraryStore, clock, library_dir, asker, assistant_id: str) -> dict:
    items = _load(library_dir)
    item = _find(items, assistant_id)
    result = asker.ask(
        space_id=item["space_id"], conversation_id=f"assistant-{assistant_id}", channel="laptop",
        mode="typed", question=item["question"],
    )
    now = clock.now()
    item["last_run_at"] = now.isoformat()
    item["last_answer"] = result["answer"]
    _save(library_dir, items)
    store.append_event({
        "type": "assistant_run", "time": now.isoformat(), "assistant_id": assistant_id,
        "space": item["space_id"], "ask_id": result.get("ask_id"),
    })
    return {"assistant": item, "answer": result["answer"], "ask_id": result.get("ask_id")}


def run_due(store: LibraryStore, clock, library_dir, asker) -> list[dict]:
    now = clock.now()
    ran = []
    for item in _load(library_dir):
        if not item.get("enabled"):
            continue
        last = item.get("last_run_at")
        due = True
        if last:
            try:
                due = now - dt.datetime.fromisoformat(last) >= dt.timedelta(minutes=int(item.get("schedule_minutes") or 60))
            except (ValueError, TypeError):
                due = True
        if not due:
            continue
        try:
            ran.append(run_assistant(store, clock, library_dir, asker, item["id"]))
        except Exception as e:  # one failed assistant must not stop the scheduler
            log.warning("assistant %s failed: %s", item.get("id"), e)
            item["last_error"] = str(e)[:300]
            item["last_run_at"] = now.isoformat()
            items = _load(library_dir)
            for stored in items:
                if stored.get("id") == item["id"]:
                    stored.update({"last_error": item["last_error"], "last_run_at": item["last_run_at"]})
            _save(library_dir, items)
    return ran
