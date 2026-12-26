# SPDX-License-Identifier: Apache-2.0
"""Synthetic demo Library seed: spaces, memories and to-dos to explore immediately.

The data is synthetic only (no real user data), in English, and written through
the normal store API so the result stays a valid Library.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from . import library_format
from .clock import SystemClock
from .models import Memory
from .spaces import UNSURE
from .store import FileLibraryStore, LibraryStore

DEMO_SPACES = [
    {"id": "kitchen-renovation", "name": "Kitchen Renovation", "kind": "Project",
     "inside": "plans, costs, trades", "outside": "other rooms"},
    {"id": "health", "name": "Health", "kind": "Area",
     "inside": "sleep, training, doctor visits", "outside": "family"},
    {"id": "learning", "name": "Learning", "kind": "Resource",
     "inside": "books, courses, notes", "outside": "work topics"},
]
DEMO_MEMORIES = [
    {"id": "m-demo-tiles", "space": "kitchen-renovation", "type": "decision",
     "text": "Kitchen tiles will be white, matte.", "people": [], "things": ["tiles"], "importance": 3},
    {"id": "m-demo-plumber", "space": "kitchen-renovation", "type": "fact",
     "text": "The plumber is Jonas.", "people": ["Jonas"], "things": [], "importance": 2},
    {"id": "m-demo-sleep", "space": "health", "type": "preference",
     "text": "I sleep better without evening training.", "people": [], "things": ["sleep"], "importance": 2},
    {"id": "m-demo-book", "space": "learning", "type": "idea",
     "text": "Read Designing Data-Intensive Applications this quarter.", "people": [], "things": ["book"], "importance": 2},
]
DEMO_TODOS = [
    {"space": "kitchen-renovation", "text": "Order the white tiles"},
    {"space": "health", "text": "Book the dentist"},
]


def seed_demo(store: LibraryStore, clock) -> dict:
    """Seed the synthetic demo data through the store API and refresh indexes."""
    for space in DEMO_SPACES:
        store.ensure_space(
            space["id"], space["name"], space["kind"], space["inside"], space["outside"]
        )
    created = clock.now().date()
    for entry in DEMO_MEMORIES:
        store.create_memory(
            Memory(
                id=entry["id"],
                type=entry["type"],
                space=entry["space"],
                text=entry["text"],
                people=entry["people"],
                things=entry["things"],
                importance=entry["importance"],
                language="en",
                created=created,
                source="demo",
            )
        )
    for todo in DEMO_TODOS:
        store.add_todo(todo["space"], todo["text"])
    store.refresh_indexes()
    return {
        "spaces": len(DEMO_SPACES),
        "memories": len(DEMO_MEMORIES),
        "todos": len(DEMO_TODOS),
    }


def _has_content(store: LibraryStore) -> bool:
    """True if the Library already has Captures or any filed Memories."""
    if store.list_captures():
        return True
    return any(store.list_memories(s.id) for s in [*store.load_spaces(), UNSURE])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m onsaemiro.demo",
        description="Seed a synthetic demo Library to explore Onsaemiro immediately",
    )
    parser.add_argument("library_dir", help="Library folder to create or populate")
    parser.add_argument("--force", action="store_true", help="seed even if the Library is not empty")
    args = parser.parse_args(argv)

    clock = SystemClock(dt.datetime.now().astimezone().tzinfo)
    target = Path(args.library_dir)
    target.mkdir(parents=True, exist_ok=True)
    if not (target / "spaces.md").exists():
        # Pre-seed a clean spaces.md before ensure_layout so it never writes the
        # Example Project template (and its folder/index), while existing Spaces
        # files are left untouched.
        (target / "spaces.md").write_text("# Spaces\n", encoding="utf-8")
    store = FileLibraryStore(target, clock=clock)
    store.ensure_layout()
    if not args.force and _has_content(store):
        print(
            f"refusing to seed non-empty Library {target}; pass --force to override",
            file=sys.stderr,
        )
        return 2
    summary = seed_demo(store, clock)
    report = library_format.validate_library(target)
    print(json.dumps({"seeded": summary, "valid": report["ok"]}, ensure_ascii=False))
    if not report["ok"]:
        print(json.dumps({"errors": report["errors"]}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
