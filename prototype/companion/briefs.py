# SPDX-License-Identifier: Apache-2.0
"""Briefs: a derived one-page picture of one Space, rebuilt from its Memories."""

from __future__ import annotations

from .spaces import UNSURE
from .store import LibraryStore, NotFound


def _space(store: LibraryStore, space_id: str):
    for space in [*store.load_spaces(), UNSURE]:
        if space.id == space_id:
            return space
    raise NotFound(f"no Space {space_id!r}")


def build_brief(store: LibraryStore, clock, space_id: str, *, persist: bool = True) -> dict:
    space = _space(store, space_id)
    memories = store.list_memories(space.id)
    todos = store.list_todos(space.id)
    sections = {"decisions": [], "facts": [], "preferences": [], "ideas": [], "todos": []}
    for memory in sorted(memories, key=lambda m: (m.created or __import__("datetime").date.min, m.id)):
        key = {"decision": "decisions", "fact": "facts", "preference": "preferences", "idea": "ideas"}.get(memory.type or "", "facts")
        sections[key].append({"id": memory.id, "text": memory.text, "created": memory.created.isoformat() if memory.created else None})
    for todo in todos:
        if not todo.done:
            sections["todos"].append({"text": todo.text})

    lines = [
        "---",
        f"id: brief-{space.id}",
        "type: brief",
        f"space: {space.id}",
        f"updated: {clock.now().isoformat()}",
        "---",
        "",
        f"# Brief: {space.name}",
        "",
        f"_Rebuilt from {len(memories)} Memories and {sum(1 for t in todos if not t.done)} open To-dos on {clock.now().date().isoformat()}._",
        "",
    ]
    if space.inside or space.outside:
        lines += ["## Scope", ""]
        if space.inside:
            lines.append(f"- **In:** {space.inside}")
        if space.outside:
            lines.append(f"- **Out:** {space.outside}")
        lines.append("")
    for title, key in [("Decisions", "decisions"), ("Facts", "facts"), ("Preferences", "preferences"), ("Ideas", "ideas")]:
        lines += [f"## {title}", ""]
        if sections[key]:
            lines += [f"- {item['text']}" for item in sections[key]]
        else:
            lines.append("_None yet._")
        lines.append("")
    lines += ["## Open questions / To-dos", ""]
    if sections["todos"]:
        lines += [f"- [ ] {item['text']}" for item in sections["todos"]]
    else:
        lines.append("_None open._")
    lines.append("")
    markdown = "\n".join(lines)
    if persist:
        store.save_brief(space.id, markdown)
    return {
        "space": {"id": space.id, "name": space.name},
        "updated": clock.now().isoformat(),
        "counts": {k: len(v) for k, v in sections.items()},
        "sections": sections,
        "markdown": markdown,
    }
