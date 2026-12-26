# SPDX-License-Identifier: Apache-2.0
"""Challenge notes attached to Sources, Memories or claims (kept beside the item)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

from .store import LibraryStore, NotFound

FILE = "challenges.json"


class ChallengeError(ValueError):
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


def _exists(store: LibraryStore, target_type: str, target_id: str) -> bool:
    if target_type == "memory":
        try:
            store.get_memory(target_id)
            return True
        except NotFound:
            return False
    if target_type == "source":
        try:
            store.get_source(target_id)
            return True
        except NotFound:
            return False
    return target_type in ("claim", "capture", "brief")


def list_challenges(library_dir, target_type: str | None = None, target_id: str | None = None) -> dict:
    items = _load(library_dir)
    if target_type:
        items = [c for c in items if c.get("target_type") == target_type]
    if target_id:
        items = [c for c in items if c.get("target_id") == target_id]
    return {"challenges": items}


def add_challenge(store: LibraryStore, clock, library_dir, data: dict) -> dict:
    if not isinstance(data, dict):
        raise ChallengeError("body must be a JSON object")
    target_type = str(data.get("target_type") or "").strip().lower()
    target_id = str(data.get("target_id") or "").strip()
    text = " ".join(str(data.get("text") or "").split())
    if not target_type or not target_id:
        raise ChallengeError("target_type and target_id are required")
    if not _exists(store, target_type, target_id):
        raise ChallengeError(f"unknown {target_type} {target_id!r}")
    if not text:
        raise ChallengeError("challenge text is required")
    kind = str(data.get("kind") or "devil").strip().lower()
    if kind not in ("friend", "devil", "self"):
        raise ChallengeError("kind must be friend, devil or self")
    now = clock.now()
    item = {
        "id": f"ch-{uuid.uuid4().hex[:10]}", "target_type": target_type, "target_id": target_id,
        "text": text, "kind": kind, "status": "open", "created": now.isoformat(), "resolution": None,
    }
    items = _load(library_dir)
    items.append(item)
    _save(library_dir, items)
    store.append_event({"type": "challenge_added", "time": now.isoformat(), "challenge_id": item["id"],
                        "target_type": target_type, "target_id": target_id})
    return {"challenge": item}


def resolve_challenge(store: LibraryStore, clock, library_dir, challenge_id: str, resolution: str) -> dict:
    items = _load(library_dir)
    for item in items:
        if item.get("id") == challenge_id:
            item["status"] = "resolved"
            item["resolution"] = " ".join(str(resolution or "").split())
            item["resolved_at"] = clock.now().isoformat()
            _save(library_dir, items)
            store.append_event({"type": "challenge_resolved", "time": clock.now().isoformat(),
                                "challenge_id": challenge_id})
            return {"challenge": item}
    raise NotFound(f"no challenge {challenge_id}")
