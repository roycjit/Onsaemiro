# SPDX-License-Identifier: Apache-2.0
"""Library curation, the Space context inspector and the activity feed for the Mac app."""

from __future__ import annotations

import datetime as dt
import uuid

from .ask import context_preview
from .models import MEMORY_TYPES, Memory
from .spaces import UNSURE, Space
from .store import LibraryStore, NotFound


class CurationError(ValueError):
    pass


def _space(store: LibraryStore, space_id: str) -> Space:
    for space in [*store.load_spaces(), UNSURE]:
        if space.id == space_id:
            return space
    raise NotFound(f"no Space {space_id!r}")


def space_dict(space: Space) -> dict:
    return {
        "id": space.id,
        "name": space.name,
        "kind": space.kind,
        "inside": space.inside,
        "outside": space.outside,
        "description": space.description,
    }


def memory_dict(memory: Memory) -> dict:
    return {
        "id": memory.id,
        "type": memory.type,
        "space": memory.space,
        "text": memory.text,
        "links": memory.links,
        "people": memory.people,
        "things": memory.things,
        "importance": memory.importance,
        "language": memory.language,
        "created": memory.created.isoformat() if memory.created else None,
        "source": memory.source,
    }


# --- Spaces and Memories ---------------------------------------------------------


def overview(store: LibraryStore) -> dict:
    spaces = []
    for space in [*store.load_spaces(), UNSURE]:
        memories = store.list_memories(space.id)
        todos = store.list_todos(space.id)
        spaces.append(
            {
                **space_dict(space),
                "memory_count": len(memories),
                "todo_count": len(todos),
                "open_todo_count": sum(1 for todo in todos if not todo.done),
            }
        )
    return {"spaces": spaces}


def space_detail(store: LibraryStore, space_id: str) -> dict:
    space = _space(store, space_id)
    # Keep the Obsidian index note fresh whenever the Space is opened.
    store.refresh_space_index(space.id)
    memories = sorted(
        store.list_memories(space.id),
        key=lambda memory: (memory.created or dt.date.min, memory.id),
        reverse=True,
    )
    todos = store.list_todos(space.id)
    return {
        "space": space_dict(space),
        "memories": [memory_dict(memory) for memory in memories],
        "todos": [{"text": todo.text, "done": todo.done} for todo in todos],
    }


def _string_list(value, field: str) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        raise CurationError(f"{field} must be a list of strings")
    return [str(item).strip() for item in value if str(item).strip()]


def _validated_fields(data: dict, *, partial: bool) -> dict:
    if not isinstance(data, dict):
        raise CurationError("body must be a JSON object")
    fields: dict = {}
    if "text" in data or not partial:
        text = str(data.get("text") or "").strip()
        if not text:
            raise CurationError("text is required")
        fields["text"] = text
    if "type" in data or not partial:
        kind = data.get("type") or ("fact" if not partial else None)
        if kind not in MEMORY_TYPES:
            raise CurationError("type must be fact, preference, decision or idea")
        fields["type"] = kind
    for name in ("people", "things", "links"):
        if name in data:
            fields[name] = _string_list(data.get(name), name)
    if "importance" in data:
        try:
            importance = int(data.get("importance"))
        except (TypeError, ValueError):
            raise CurationError("importance must be 1, 2 or 3") from None
        if importance not in (1, 2, 3):
            raise CurationError("importance must be 1, 2 or 3")
        fields["importance"] = importance
    if "language" in data:
        language = data.get("language")
        fields["language"] = str(language).strip() if language and str(language).strip() else None
    if "space" in data:
        space_id = str(data.get("space") or "").strip()
        if not space_id:
            raise CurationError("space is required")
        fields["space"] = space_id
    return fields


def _event(store: LibraryStore, clock, action: str, memory_id: str, space: str, **extra) -> None:
    store.append_event(
        {
            "type": "memory_curated",
            "time": clock.now().isoformat(),
            "action": action,
            "memory_id": memory_id,
            "space": space,
            **extra,
        }
    )


def create_memory(store: LibraryStore, clock, space_id: str, data: dict) -> dict:
    space = _space(store, space_id)
    fields = _validated_fields(data, partial=False)
    now = clock.now()
    memory = Memory(
        id=f"m-manual-{uuid.uuid4().hex[:10]}",
        type=fields["type"],
        space=space.id,
        text=fields["text"],
        people=fields.get("people", []),
        things=fields.get("things", []),
        links=fields.get("links", []),
        importance=fields.get("importance", 2),
        language=fields.get("language"),
        created=now.date(),
        source="manual",
    )
    store.create_memory(memory)
    store.refresh_space_index(space.id)
    _event(store, clock, "create", memory.id, memory.space)
    return memory_dict(memory)


def edit_memory(store: LibraryStore, clock, memory_id: str, data: dict) -> dict:
    existing = store.get_memory(memory_id)  # raises NotFound
    changes = _validated_fields(data, partial=True)
    if not changes:
        raise CurationError("no changes given")
    if "space" in changes:
        if changes["space"] not in store.space_ids():
            raise CurationError(f"unknown Space {changes['space']!r}")
    moved = "space" in changes and changes["space"] != existing.space
    updated = store.update_memory(memory_id, changes)
    store.refresh_space_index(updated.space)
    if moved:
        store.refresh_space_index(existing.space)
    action = "move" if moved and set(changes) == {"space"} else "edit"
    _event(store, clock, action, memory_id, updated.space, moved=moved)
    return memory_dict(updated)


def delete_memory(store: LibraryStore, clock, memory_id: str) -> dict:
    existing = store.delete_memory(memory_id)  # raises NotFound
    store.refresh_space_index(existing.space)
    _event(store, clock, "delete", memory_id, existing.space)
    return {"ok": True, "memory": memory_dict(existing)}


# --- Space context inspector ---------------------------------------------------------


def space_context(store: LibraryStore, config, space_id: str) -> dict:
    space = _space(store, space_id)
    memories = store.list_memories(space.id)
    preview = context_preview(space, memories, config.num_ctx)
    return {
        "space": space_dict(space),
        "model": config.model,
        "num_ctx": config.num_ctx,
        **preview,
    }


# --- Activity feed -------------------------------------------------------------------


def activity(store: LibraryStore, limit: int = 200) -> dict:
    events = store.read_events()
    capped = max(1, min(int(limit), 1000))
    return {"events": list(reversed(events))[:capped], "total": len(events)}
