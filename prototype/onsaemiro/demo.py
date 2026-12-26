# SPDX-License-Identifier: Apache-2.0
"""Synthetic demo Library seed: spaces, memories and to-dos to explore immediately.

The data is synthetic only (no real user data), in English, and written through
the normal store API so the result stays a valid Library.
"""

from __future__ import annotations

from .models import Memory
from .store import LibraryStore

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
