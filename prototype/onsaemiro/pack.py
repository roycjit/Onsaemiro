# SPDX-License-Identifier: Apache-2.0
"""The Pack: an offline snapshot of active Spaces, Briefs, Memories and To-dos for phones."""

from __future__ import annotations

import json

from . import briefs, library
from .spaces import UNSURE_ID

PACK_VERSION = 1
PACK_MAX_BYTES = 5 * 1024 * 1024


def _memory_order(memory) -> tuple:
    importance = memory.importance if memory.importance is not None else 2
    created = memory.created.toordinal() if memory.created else 0
    return (-importance, -created, memory.id)


def _serialized_size(pack: dict) -> int:
    return len(json.dumps(pack, ensure_ascii=False).encode("utf-8"))


def _dict_size(item: dict) -> int:
    return len(json.dumps(item, ensure_ascii=False).encode("utf-8"))


def build_pack(store, clock, *, max_bytes: int = PACK_MAX_BYTES) -> dict:
    spaces: list[dict] = []
    rows: list[tuple[int, object, dict]] = []  # (space index, memory, memory dict)
    for space in store.load_spaces():
        if space.id == UNSURE_ID:
            continue
        brief = briefs.build_brief(store, clock, space.id, persist=False)
        memories = sorted(store.list_memories(space.id), key=_memory_order)
        index = len(spaces)
        packed_space = {
            **space.as_dict(),
            "brief": {
                "updated": brief["updated"],
                "counts": brief["counts"],
                "sections": brief["sections"],
            },
            "memories": [],
            "todos": [{"text": todo.text, "done": todo.done} for todo in store.list_todos(space.id)],
        }
        spaces.append(packed_space)
        for memory in memories:
            item = library.memory_dict(memory)
            packed_space["memories"].append(item)
            rows.append((index, memory, item))

    # Lowest-ranked last: lowest importance, then oldest, then highest id.
    rows.sort(key=lambda row: _memory_order(row[1]))
    pack = {
        "version": PACK_VERSION,
        "generated_at": clock.now().isoformat(),
        "truncated": False,
        "spaces": spaces,
    }
    size = _serialized_size(pack)
    while size > max_bytes and rows:
        index, _, item = rows.pop()
        memories = spaces[index]["memories"]
        size -= _dict_size(item) + (2 if len(memories) > 1 else 0)
        memories.remove(item)
        pack["truncated"] = True
    return pack
