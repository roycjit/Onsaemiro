# SPDX-License-Identifier: Apache-2.0
"""Consolidation scan: find duplicate Memories and To-dos without changing them."""

from __future__ import annotations

import re
import unicodedata

from .spaces import UNSURE
from .store import LibraryStore


def _norm(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    value = re.sub(r"[^\w\säöüß]+", " ", value)
    return re.sub(r"\s+", " ", value).strip().rstrip(".!?")


def _duplicate_groups(items: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for item in items:
        key = (item["space"], _norm(item["text"]))
        if key[1]:
            groups.setdefault(key, []).append(item)
    return [{"space": key[0], "memory_key": key[1], "memories": group}
            for key, group in groups.items() if len(group) > 1]


def scan(store: LibraryStore) -> dict:
    memories = []
    duplicate_todos = []
    for space in [*store.load_spaces(), UNSURE]:
        for memory in store.list_memories(space.id):
            memories.append({"id": memory.id, "space": space.id, "type": memory.type,
                             "text": memory.text, "created": memory.created.isoformat() if memory.created else None})
        todos: dict[str, list[str]] = {}
        for todo in store.list_todos(space.id):
            if todo.done:
                continue
            todos.setdefault(_norm(todo.text), []).append(todo.text)
        for norm, texts in todos.items():
            if norm and len(texts) > 1:
                duplicate_todos.append({"space": space.id, "text": texts[0], "copies": len(texts)})
    return {"duplicate_memories": _duplicate_groups(memories), "duplicate_todos": duplicate_todos}


def merge_memories(store: LibraryStore, clock, space_id: str, keep_id: str, delete_ids: list[str]) -> dict:
    if not keep_id:
        raise ValueError("keep_id is required")
    keep = store.get_memory(keep_id)
    if keep.space != space_id:
        raise ValueError("keep_id is not in that Space")
    removed = []
    for memory_id in dict.fromkeys(delete_ids or []):
        if memory_id == keep_id:
            continue
        memory = store.get_memory(memory_id)
        if memory.space != space_id:
            raise ValueError(f"{memory_id} is not in that Space")
        store.delete_memory(memory_id)
        removed.append(memory_id)
    store.refresh_space_index(space_id)
    store.append_event({
        "type": "memory_consolidated", "time": clock.now().isoformat(),
        "space": space_id, "keep_id": keep_id, "removed_ids": removed,
    })
    return {"keep_id": keep_id, "removed_ids": removed}
