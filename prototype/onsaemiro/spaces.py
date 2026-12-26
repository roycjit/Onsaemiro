# SPDX-License-Identifier: Apache-2.0
"""The hand-edited Spaces file.

Format, one block per Space::

    ## Kitchen Renovation
    - kind: Project
    - in: plans, costs and trades for the kitchen
    - out: other rooms

A Space's id is the slug of its name. "Unsure" is added by the service and is
not a Space kind; a Space in the file named Unsure is ignored.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

UNSURE_ID = "unsure"
KINDS = ("Project", "Area", "Resource")

TEMPLATE = """# Spaces

Edit this file by hand. One block per Space: a heading with its name, then its
kind (Project, Area or Resource), what goes in and what stays out.
New Spaces show up without restarting the service.

## Example Project
- kind: Project
- in: what belongs here
- out: what does not
"""


@dataclass(frozen=True)
class Space:
    id: str
    name: str
    kind: str
    inside: str
    outside: str

    @property
    def description(self) -> str:
        if self.id == UNSURE_ID:
            return "Items that fit no Space yet. Review them to notice a missing Space."
        return f"In: {self.inside}. Out: {self.outside}."

    def as_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "kind": self.kind, "description": self.description}


UNSURE = Space(UNSURE_ID, "Unsure", "", "", "")

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "ae", "Ö": "oe", "Ü": "ue"})


def slugify(name: str) -> str:
    s = name.translate(_UMLAUTS).lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def parse_spaces(text: str) -> list[Space]:
    spaces: list[Space] = []
    seen: set[str] = set()
    current: dict | None = None

    def flush():
        if current is None:
            return
        sid = slugify(current["name"])
        if sid and sid != UNSURE_ID and sid not in seen:
            seen.add(sid)
            spaces.append(Space(sid, current["name"], current["kind"], current["in"], current["out"]))

    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("## "):
            flush()
            current = {"name": line[3:].strip(), "kind": "", "in": "", "out": ""}
            continue
        if current is None:
            continue
        m = re.match(r"^[-*]?\s*(kind|in|out)\s*:\s*(.*)$", line, re.IGNORECASE)
        if m:
            key, value = m.group(1).lower(), m.group(2).strip()
            if key == "kind":
                value = next((k for k in KINDS if k.lower() == value.lower()), value)
            current[key] = value
    flush()
    return spaces
