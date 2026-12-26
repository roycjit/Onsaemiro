# SPDX-License-Identifier: Apache-2.0
"""Per-Space cloud policy and the local 'what left my devices' log."""

from __future__ import annotations

import json
from pathlib import Path

from .spaces import UNSURE
from .store import LibraryStore, NotFound

POLICY_FILE = "space-policies.json"
EGRESS_TYPES = {"outbound_research", "outbound_fetch", "cloud_export", "cloud_capture_analysis", "cloud_graph_analysis"}


def _path(library_dir) -> Path:
    return Path(library_dir) / POLICY_FILE


def load_policies(library_dir) -> dict:
    path = _path(library_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cloud_allowed(library_dir, space_id: str) -> bool:
    return bool(load_policies(library_dir).get(space_id, {}).get("cloud_allowed", False))


def set_cloud_allowed(store: LibraryStore, clock, library_dir, space_id: str, allowed: bool) -> dict:
    spaces = {s.id for s in [*store.load_spaces(), UNSURE]}
    if space_id not in spaces:
        raise NotFound(f"no Space {space_id!r}")
    policies = load_policies(library_dir)
    policies[space_id] = {"cloud_allowed": bool(allowed)}
    path = _path(library_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(policies, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    store.append_event({
        "type": "space_policy_changed", "time": clock.now().isoformat(),
        "space": space_id, "cloud_allowed": bool(allowed),
    })
    return {"space": space_id, "cloud_allowed": bool(allowed)}


def summary(store: LibraryStore, library_dir, limit: int = 100) -> dict:
    policies = load_policies(library_dir)
    spaces = []
    for space in [*store.load_spaces(), UNSURE]:
        spaces.append({
            "id": space.id, "name": space.name,
            "cloud_allowed": bool(policies.get(space.id, {}).get("cloud_allowed", False)),
        })
    egress = [e for e in store.read_events() if e.get("type") in EGRESS_TYPES]
    return {"spaces": spaces, "egress": list(reversed(egress))[:max(1, min(int(limit), 500))],
            "egress_types": sorted(EGRESS_TYPES)}
