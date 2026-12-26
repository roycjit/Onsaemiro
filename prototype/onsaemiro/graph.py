# SPDX-License-Identifier: Apache-2.0
"""Knowledge-graph inspection and independent cloud restructuring analysis.

The local graph is derived deterministically from the Library (Spaces, Memories,
people/things and links). Cloud restructuring sends that graph to the optional
cloud model only after an explicit confirmation, stores the proposal separately
from the Library, and never changes Spaces or Memories by itself.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .spaces import UNSURE, Space, slugify
from .store import LibraryStore


class GraphError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


ANALYSIS_FILE = "graph-analyses.json"


class ProposedSpace(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    kind: Literal["Project", "Area", "Resource"]
    purpose: str = ""
    memory_ids: list[str] = Field(default_factory=list)


class Cluster(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    memory_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


class Entity(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=1)
    kind: Literal["person", "organization", "project", "topic", "place", "other"]
    memory_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


class Relationship(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    type: str = Field(min_length=1)
    evidence_memory_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


class MemoryMove(BaseModel):
    model_config = ConfigDict(extra="ignore")
    memory_id: str = Field(min_length=1)
    current_space: str = ""
    proposed_space: str = Field(min_length=1)
    reason: str = ""


class NewLink(BaseModel):
    model_config = ConfigDict(extra="ignore")
    memory_id: str = Field(min_length=1)
    space_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class GraphProposal(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str = ""
    proposed_spaces: list[ProposedSpace] = Field(default_factory=list)
    clusters: list[Cluster] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    moves: list[MemoryMove] = Field(default_factory=list)
    new_links: list[NewLink] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    notes: str = ""


def _space_dict(space: Space) -> dict:
    return {
        "id": space.id,
        "name": space.name,
        "kind": space.kind,
        "inside": space.inside,
        "outside": space.outside,
    }


def _memory_dict(memory) -> dict:
    return {
        "id": memory.id,
        "type": memory.type,
        "space": memory.space,
        "text": memory.text,
        "links": list(memory.links),
        "people": list(memory.people),
        "things": list(memory.things),
        "importance": memory.importance,
        "language": memory.language,
        "created": memory.created.isoformat() if memory.created else None,
        "source": memory.source,
    }


def local_graph(store: LibraryStore, space_id: str | None = None) -> dict:
    """Build the deterministic local knowledge graph view (read-only)."""
    all_spaces = [*store.load_spaces(), UNSURE]
    if space_id in (None, "", "all"):
        scope = "all"
        spaces = [s for s in all_spaces if s.id != UNSURE.id or store.list_memories(UNSURE.id)]
        space_id = None
    else:
        space = next((s for s in all_spaces if s.id == space_id), None)
        if space is None:
            raise GraphError(f"no Space {space_id!r}", 404)
        scope = space.id
        spaces = [space]

    memories: list[dict] = []
    space_cards: list[dict] = []
    entity_map: dict[tuple[str, str], dict] = {}
    links: list[dict] = []
    for space in spaces:
        space_memories = store.list_memories(space.id)
        todos = store.list_todos(space.id)
        card = _space_dict(space)
        card.update({
            "memory_count": len(space_memories),
            "todo_count": len(todos),
            "open_todo_count": sum(1 for todo in todos if not todo.done),
        })
        space_cards.append(card)
        for memory in space_memories:
            item = _memory_dict(memory)
            memories.append(item)
            for person in memory.people:
                key = ("person", person)
                entity_map.setdefault(key, {"name": person, "kind": "person", "memory_ids": []})["memory_ids"].append(memory.id)
            for thing in memory.things:
                key = ("thing", thing)
                entity_map.setdefault(key, {"name": thing, "kind": "thing", "memory_ids": []})["memory_ids"].append(memory.id)
            for target_space in memory.links:
                links.append({"type": "memory_link_space", "memory_id": memory.id, "space_id": target_space})
            if memory.source:
                links.append({"type": "memory_source", "memory_id": memory.id, "source_id": memory.source})
    memories.sort(key=lambda item: (item["created"] or "", item["id"]))
    entities = sorted(
        ({**value, "count": len(set(value["memory_ids"]))} for value in entity_map.values()),
        key=lambda item: (-item["count"], item["kind"], item["name"].lower()),
    )
    for entity in entities:
        entity["memory_ids"] = list(dict.fromkeys(entity["memory_ids"]))
    isolated = sum(1 for m in memories if not (m["people"] or m["things"] or m["links"]))
    stats = {
        "spaces": len(space_cards),
        "memories": len(memories),
        "people": sum(1 for e in entities if e["kind"] == "person"),
        "things": sum(1 for e in entities if e["kind"] == "thing"),
        "entities": len(entities),
        "memory_links": sum(1 for l in links if l["type"] == "memory_link_space"),
        "memory_source_links": sum(1 for l in links if l["type"] == "memory_source"),
        "isolated_memories": isolated,
    }
    return {
        "scope": scope,
        "spaces": space_cards,
        "memories": memories,
        "entities": entities,
        "links": links,
        "stats": stats,
    }


def _analysis_path(library_dir) -> Path:
    return Path(library_dir) / ANALYSIS_FILE


def load_analyses(library_dir) -> dict:
    path = _analysis_path(library_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_analysis(library_dir, scope: str, analysis: dict) -> None:
    data = load_analyses(library_dir)
    data[scope] = analysis
    path = _analysis_path(library_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


GRAPH_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "proposed_spaces": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "kind": {"type": "string", "enum": ["Project", "Area", "Resource"]},
                    "purpose": {"type": "string"},
                    "memory_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "name", "kind", "purpose", "memory_ids"],
            },
        },
        "clusters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "memory_ids": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string"},
                },
                "required": ["id", "name", "description", "memory_ids", "rationale"],
            },
        },
        "entities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "kind": {"type": "string", "enum": ["person", "organization", "project", "topic", "place", "other"]},
                    "memory_ids": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string"},
                },
                "required": ["name", "kind", "memory_ids", "rationale"],
            },
        },
        "relationships": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "target": {"type": "string"},
                    "type": {"type": "string"},
                    "evidence_memory_ids": {"type": "array", "items": {"type": "string"}},
                    "rationale": {"type": "string"},
                },
                "required": ["source", "target", "type", "evidence_memory_ids", "rationale"],
            },
        },
        "moves": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string"},
                    "current_space": {"type": "string"},
                    "proposed_space": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["memory_id", "current_space", "proposed_space", "reason"],
            },
        },
        "new_links": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string"},
                    "space_ids": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string"},
                },
                "required": ["memory_id", "space_ids", "reason"],
            },
        },
        "gaps": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "string"},
    },
    "required": ["summary", "proposed_spaces", "clusters", "entities", "relationships", "moves", "new_links", "gaps", "notes"],
}


GRAPH_SYSTEM = """You are a knowledge-graph analyst for a private personal Memory Library.

The Library is currently organized into Spaces (Project = goal with an end, Area = ongoing responsibility, Resource = topic collection). Memories are short items with one home Space; they may link to other Spaces and mention people and things.

Analyse the supplied current graph and propose an independent, better structure for how the knowledge graph could be created. Do not invent facts, people, Spaces or Memory ids. Every memory_id and evidence_memory_id you cite must exist in the supplied graph. Cite Memory ids for moves, spaces, clusters, entities and relationships. Keep the user's original Memory text/language unchanged; you are suggesting structure, not rewriting facts.

Return one JSON object matching the schema:
- proposed_spaces: an alternative Space taxonomy (ids slugs, names, kind, purpose, memory_ids).
- clusters: notable groups/themes with rationale and memory_ids.
- entities: important people, organizations, projects, places or topics not already obvious, with memory_ids.
- relationships: edges between entities/spaces/themes, with evidence_memory_ids and rationale.
- moves: Memory ids that should move to a different proposed_space, with reason.
- new_links: memories that should link to extra spaces, with reason.
- gaps: missing information or structural gaps you notice (no invented facts).
- notes/summary: concise explanation of the alternative graph structure.
"""


def _cloud_schema() -> dict:
    return GRAPH_SCHEMA


def _validate_proposal(raw: dict, local: dict) -> GraphProposal:
    if not isinstance(raw, dict):
        raise GraphError("cloud graph proposal does not match the schema: expected a JSON object", 502)
    missing = [key for key in GRAPH_SCHEMA["required"] if key not in raw]
    if missing:
        raise GraphError(f"cloud graph proposal does not match the schema: missing {', '.join(missing)}", 502)
    try:
        proposal = GraphProposal.model_validate(raw)
    except ValidationError as e:
        raise GraphError(f"cloud graph proposal does not match the schema: {e.errors()[0]['msg']}", 502) from e
    known = {m["id"] for m in local["memories"]}
    unknown: list[str] = []
    for space in proposal.proposed_spaces:
        unknown.extend(i for i in space.memory_ids if i not in known)
    for cluster in proposal.clusters:
        unknown.extend(i for i in cluster.memory_ids if i not in known)
    for entity in proposal.entities:
        unknown.extend(i for i in entity.memory_ids if i not in known)
    for rel in proposal.relationships:
        unknown.extend(i for i in rel.evidence_memory_ids if i not in known)
    for move in proposal.moves:
        if move.memory_id not in known:
            unknown.append(move.memory_id)
    for link in proposal.new_links:
        if link.memory_id not in known:
            unknown.append(link.memory_id)
    if unknown:
        raise GraphError(f"cloud graph proposal cites unknown Memory ids: {', '.join(sorted(set(unknown))[:5])}", 502)
    return proposal


def apply_proposal(store: LibraryStore, clock, config, scope: str, analysis: dict) -> dict:
    """Apply a stored cloud proposal to the local Library (explicit user action)."""
    proposal_raw = analysis.get("proposal") if isinstance(analysis, dict) else None
    if not isinstance(proposal_raw, dict):
        raise GraphError("No cloud graph analysis to apply for this scope.", 409)
    proposal = GraphProposal.model_validate(proposal_raw)
    mapping: dict[str, str] = {}
    created_spaces: list[str] = []
    # 1. Create missing proposed Spaces and map proposed ids to real Space ids.
    for sp in proposal.proposed_spaces:
        candidate = slugify(sp.name) or sp.id.strip().lower()
        if candidate == UNSURE.id:
            candidate = f"{candidate}-space"
        if candidate not in mapping:
            created = store.ensure_space(candidate, sp.name, sp.kind, sp.purpose, "")
            mapping[sp.id] = candidate
            if created:
                created_spaces.append(candidate)
    # 2. Compute desired moves: proposed_space memory assignments plus explicit moves.
    moves: dict[str, tuple[str, str]] = {}
    space_by_id = {s.id: s for s in [*store.load_spaces(), UNSURE]}
    for sp in proposal.proposed_spaces:
        target = mapping.get(sp.id)
        if not target:
            continue
        for memory_id in sp.memory_ids:
            memory = next((m for s in space_by_id.values() for m in store.list_memories(s.id) if m.id == memory_id), None)
            if memory is not None and memory.space != target:
                moves[memory_id] = (memory.space, target)
    for mv in proposal.moves:
        target = mapping.get(mv.proposed_space) or (mv.proposed_space if mv.proposed_space in space_by_id else "")
        if not target:
            continue
        memory = next((m for s in space_by_id.values() for m in store.list_memories(s.id) if m.id == mv.memory_id), None)
        if memory is not None and memory.space != target:
            moves[mv.memory_id] = (memory.space, target)
    # 3. New links, mapping proposed space ids to real ids where possible.
    link_updates: dict[str, set[str]] = {}
    for link in proposal.new_links:
        targets = []
        for space_id in link.space_ids:
            real = mapping.get(space_id) or (space_id if space_id in space_by_id else None)
            if real:
                targets.append(real)
        if targets:
            link_updates.setdefault(link.memory_id, set()).update(targets)

    moved: list[dict] = []
    linked: list[dict] = []
    skipped: list[str] = []
    updated_ids = set()
    for memory_id, (old_space, new_space) in moves.items():
        try:
            store.update_memory(memory_id, {"space": new_space})
            moved.append({"memory_id": memory_id, "from": old_space, "to": new_space})
            updated_ids.add(memory_id)
        except Exception:
            skipped.append(memory_id)
    for memory_id, targets in link_updates.items():
        try:
            memory = store.get_memory(memory_id)
            merged = list(dict.fromkeys([*memory.links, *sorted(targets)]))
            if merged != list(memory.links):
                store.update_memory(memory_id, {"links": merged})
                linked.append({"memory_id": memory_id, "space_ids": sorted(targets)})
                updated_ids.add(memory_id)
        except Exception:
            skipped.append(memory_id)
    if created_spaces or updated_ids:
        store.refresh_indexes()
    now = clock.now()
    summary = {
        "applied_at": now.isoformat(),
        "scope": scope,
        "created_spaces": created_spaces,
        "moved_memories": moved,
        "added_links": linked,
        "skipped": sorted(set(skipped)),
    }
    updated = {**analysis, "applied": summary}
    save_analysis(config.library_dir, scope, updated)
    store.append_event({
        "type": "cloud_graph_applied",
        "time": now.isoformat(),
        "scope": scope,
        "created_spaces": len(created_spaces),
        "moved_memories": len(moved),
        "added_links": len(linked),
        "skipped": len(summary["skipped"]),
    })
    return {"analysis": updated, "applied": summary}


def _md_memory_text(analysis: dict, memory_id: str) -> str:
    for memory in (analysis.get("local", {}).get("memories") or []):
        if memory["id"] == memory_id:
            return memory["text"]
    return memory_id


def analysis_markdown(analysis: dict) -> str:
    """Render a stored cloud graph analysis as a portable Markdown report."""
    p = analysis.get("proposal") or {}
    m = analysis.get("metrics") or {}
    lines = [
        f"# Knowledge graph cloud analysis ({analysis.get('scope', 'all')})",
        "",
        f"- Created: {analysis.get('created_at', '')}",
        f"- Cloud model: {analysis.get('cloud_model', '')}",
        f"- Latency: {analysis.get('latency_ms', 0)} ms",
        f"- Local structure: {m.get('local_spaces', 0)} Spaces, {(analysis.get('local') or {}).get('stats', {}).get('memories', 0)} Memories",
        f"- Proposed: {m.get('proposed_spaces', 0)} Spaces, {m.get('clusters', 0)} clusters, {m.get('entities', 0)} entities, {m.get('relationships', 0)} relationships, {m.get('moves', 0)} moves, {m.get('new_links', 0)} new links, {m.get('gaps', 0)} gaps",
        "",
        "> Independent analysis report. It does not change the Library unless you explicitly apply it.",
        "",
        "## Summary",
        "",
        p.get("summary") or "",
        "",
        "## Proposed Spaces",
        "",
    ]
    for sp in p.get("proposed_spaces") or []:
        lines.append(f"### {sp.get('name')} ({sp.get('kind')})")
        if sp.get("purpose"):
            lines.append(f"{sp.get('purpose')}")
        for memory_id in sp.get("memory_ids") or []:
            lines.append(f"- {_md_memory_text(analysis, memory_id)}")
        lines.append("")
    if p.get("clusters"):
        lines += ["## Clusters", ""]
        for cl in p["clusters"]:
            lines.append(f"### {cl.get('name')}")
            if cl.get("description"):
                lines.append(cl["description"])
            if cl.get("rationale"):
                lines.append(cl["rationale"])
            for memory_id in cl.get("memory_ids") or []:
                lines.append(f"- {_md_memory_text(analysis, memory_id)}")
            lines.append("")
    if p.get("moves"):
        lines += ["## Suggested moves", ""]
        for mv in p["moves"]:
            lines.append(f"- {_md_memory_text(analysis, mv.get('memory_id'))} — {mv.get('current_space')} → {mv.get('proposed_space')}" + (f" ({mv.get('reason')})" if mv.get("reason") else ""))
        lines.append("")
    if p.get("entities"):
        lines += ["## Entities", ""]
        for en in p["entities"]:
            lines.append(f"- **{en.get('name')}** ({en.get('kind')}) — {en.get('rationale', '')}")
        lines.append("")
    if p.get("relationships"):
        lines += ["## Relationships", ""]
        for rel in p["relationships"]:
            lines.append(f"- **{rel.get('source')}** —{rel.get('type')}→ **{rel.get('target')}**" + (f" — {rel.get('rationale')}" if rel.get("rationale") else ""))
        lines.append("")
    if p.get("new_links"):
        lines += ["## New links", ""]
        for link in p["new_links"]:
            lines.append(f"- {_md_memory_text(analysis, link.get('memory_id'))} → {', '.join(link.get('space_ids') or [])}" + (f" ({link.get('reason')})" if link.get("reason") else ""))
        lines.append("")
    if p.get("gaps"):
        lines += ["## Gaps", ""]
        lines += [f"- {gap}" for gap in p["gaps"]]
        lines.append("")
    if p.get("notes"):
        lines += ["## Notes", "", p["notes"], ""]
    if analysis.get("applied"):
        a = analysis["applied"]
        lines += ["## Applied", "", f"- Applied at: {a.get('applied_at')}",
                  f"- Created Spaces: {len(a.get('created_spaces') or [])}",
                  f"- Moved Memories: {len(a.get('moved_memories') or [])}",
                  f"- Added links: {len(a.get('added_links') or [])}", ""]
    return "\n".join(lines).rstrip() + "\n"


def cloud_restructure(store: LibraryStore, clock, config, cloud_llm, space_id: str | None = None) -> dict:
    """Run an explicit, read-only cloud restructuring analysis on the local graph."""
    from .analysis import cloud_available

    try:
        available, reason = cloud_available(config, cloud_llm)
    except Exception:
        available, reason = False, "Cloud model is not configured."
    if not available:
        raise GraphError(reason, 422)
    local = local_graph(store, space_id)
    scope = local["scope"]
    if not local["memories"]:
        raise GraphError("There are no Memories to analyse in this scope.", 422)
    max_memories = 500
    memories = local["memories"]
    truncated = len(memories) > max_memories
    payload = {
        "scope": scope,
        "spaces": local["spaces"],
        "memories": memories[:max_memories],
        "entities": local["entities"],
        "stats": {**local["stats"], "truncated": truncated},
    }
    user = (
        "Current knowledge graph (JSON):\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\nPropose the alternative knowledge graph structure as specified."
    )
    started = time.perf_counter()
    try:
        raw = cloud_llm.file(GRAPH_SYSTEM, user, _cloud_schema())
    except Exception as e:
        raise GraphError(f"The cloud model could not analyse the graph: {e}", 502) from e
    latency_ms = round((time.perf_counter() - started) * 1000)
    proposal = _validate_proposal(raw, local)
    now = clock.now()
    cloud_model = config.cloud_model or "cloud"
    analysis = {
        "created_at": now.isoformat(),
        "scope": scope,
        "cloud_model": cloud_model,
        "latency_ms": latency_ms,
        "input": {
            "spaces": len(local["spaces"]),
            "memories_sent": min(len(memories), max_memories),
            "memories_total": len(memories),
            "truncated": truncated,
        },
        "local": local,
        "proposal": proposal.model_dump(),
        "metrics": {
            "local_spaces": len(local["spaces"]),
            "proposed_spaces": len(proposal.proposed_spaces),
            "clusters": len(proposal.clusters),
            "entities": len(proposal.entities),
            "relationships": len(proposal.relationships),
            "moves": len(proposal.moves),
            "new_links": len(proposal.new_links),
            "gaps": len(proposal.gaps),
        },
    }
    save_analysis(config.library_dir, scope, analysis)
    store.append_event({
        "type": "cloud_graph_analysis",
        "time": now.isoformat(),
        "scope": scope,
        "model": cloud_model,
        "spaces": len(local["spaces"]),
        "memories_sent": min(len(memories), max_memories),
        "truncated": truncated,
        "latency_ms": latency_ms,
        "proposed_spaces": len(proposal.proposed_spaces),
        "moves": len(proposal.moves),
    })
    return analysis
