# SPDX-License-Identifier: Apache-2.0
"""Global full-text search across the Library (Memories, To-dos, Captures)."""

from __future__ import annotations

import re
import unicodedata

from .spaces import UNSURE
from .store import LibraryStore


def _norm(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"\s+", " ", value).strip()


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9äöüß]+", _norm(text)) if len(t) > 1]


def _score(query: str, terms: list[str], text: str) -> int:
    low = _norm(text)
    if not low:
        return 0
    score = 0
    if query in low:
        score += 100 + low.count(query) * 5
    hits = sum(1 for term in terms if term in low)
    if hits == len(terms):
        score += hits * 10
    return score


def search_library(store: LibraryStore, query: str, limit: int = 50) -> dict:
    """Find matching Memories, To-dos and Captures in every Space."""
    q = " ".join(str(query or "").split())
    if not q:
        return {"query": "", "total": 0, "results": []}
    terms = _tokens(q) or [_norm(q)]
    needle = _norm(q)
    results: list[dict] = []
    spaces = [*store.load_spaces(), UNSURE]
    for space in spaces:
        for m in store.list_memories(space.id):
            score = _score(needle, terms, " ".join([m.text, *m.people, *m.things, space.name]))
            if score:
                results.append({
                    "kind": "memory", "id": m.id, "space": space.id, "space_name": space.name,
                    "type": m.type, "text": m.text,
                    "created": m.created.isoformat() if m.created else None,
                    "people": m.people, "things": m.things, "score": score,
                })
        for index, todo in enumerate(store.list_todos(space.id)):
            score = _score(needle, terms, todo.text)
            if score:
                results.append({
                    "kind": "todo", "id": f"{space.id}-todo-{index}", "space": space.id,
                    "space_name": space.name, "text": todo.text, "done": todo.done, "score": score,
                })
    for capture in store.list_captures():
        text = " ".join(filter(None, [capture.summary, capture.transcript, capture.note]))
        score = _score(needle, terms, text)
        if score:
            results.append({
                "kind": "capture", "id": capture.id, "space": None, "space_name": None,
                "capture_kind": capture.kind, "status": capture.status, "text": text,
                "captured_at": capture.captured_at.isoformat(), "score": score,
            })
    results.sort(key=lambda r: (-r["score"], r.get("created") or r.get("captured_at") or "", r["text"]))
    capped = max(1, min(int(limit), 200))
    return {"query": q, "total": len(results), "results": results[:capped]}
