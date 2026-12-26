# SPDX-License-Identifier: Apache-2.0
"""Local filing templates: built-in and user-editable addenda for Processing."""

from __future__ import annotations

import json
from pathlib import Path

DEFAULT_TEMPLATES: list[dict] = [
    {
        "id": "standard",
        "name": "Standard",
        "description": "The default balanced filing.",
        "addendum": "",
    },
    {
        "id": "meeting",
        "name": "Meeting / call",
        "description": "Decisions, owners, action items and open questions from a meeting.",
        "addendum": (
            "This Capture is from a meeting or call. Keep decisions and plans as Memories in one coherent block per topic; "
            "make each concrete follow-up a To-do with the owner and date when said. Keep open questions as Memory (idea)."
        ),
    },
    {
        "id": "lecture",
        "name": "Lecture / study",
        "description": "What was taught, examples and things to practise.",
        "addendum": (
            "This Capture is a lecture or study note. File the key facts and ideas as coherent Memories; "
            "make concrete review, practice or assignment steps To-dos."
        ),
    },
    {
        "id": "brain-dump",
        "name": "Brain dump",
        "description": "A messy voice note; fewer, cleaner items.",
        "addendum": (
            "This is a brain dump. Prefer one or two coherent Memories over many fragments; "
            "only split out concrete actions or clearly different Spaces."
        ),
    },
    {
        "id": "decision",
        "name": "Decision log",
        "description": "The decision, reasons and next steps.",
        "addendum": (
            "This Capture records a decision. Keep the decision and its rationale in one Memory (decision); "
            "make follow-up actions separate To-dos."
        ),
    },
    {
        "id": "to-dos",
        "name": "Actions only",
        "description": "Mostly concrete next actions.",
        "addendum": (
            "This Capture is mainly actions. Create concrete To-dos for each clear action; keep background facts "
            "only when they are needed to understand an action."
        ),
    },
]


class TemplateError(ValueError):
    pass


def _load_custom(library_dir) -> list[dict]:
    if library_dir is None:
        return []
    path = Path(library_dir) / "templates.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for entry in data:
        if isinstance(entry, dict) and entry.get("id") and entry.get("name") and isinstance(entry.get("addendum"), str):
            out.append({
                "id": str(entry["id"]).strip(),
                "name": str(entry["name"]).strip(),
                "description": str(entry.get("description") or "").strip(),
                "addendum": entry["addendum"],
                "custom": True,
            })
    return out


def list_templates(library_dir=None) -> list[dict]:
    builtin_ids = {t["id"] for t in DEFAULT_TEMPLATES}
    custom = [t for t in _load_custom(library_dir) if t["id"] not in builtin_ids]
    return [*DEFAULT_TEMPLATES, *custom]


def get_template(template_id: str | None, library_dir=None) -> dict:
    wanted = (template_id or "standard").strip() or "standard"
    for template in list_templates(library_dir):
        if template["id"] == wanted:
            return template
    raise TemplateError(f"unknown template {wanted!r}")


def template_addendum(template_id: str | None, library_dir=None) -> str:
    try:
        return get_template(template_id, library_dir).get("addendum", "")
    except TemplateError:
        return ""
