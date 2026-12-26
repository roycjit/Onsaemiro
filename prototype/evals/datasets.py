# SPDX-License-Identifier: Apache-2.0
"""Load the frozen golden suite and build the exact Companion prompts."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path

from companion.adapters import Turn
from companion.ask import build_prefix
from companion.models import Memory
from companion.spaces import UNSURE_ID, Space, parse_spaces
from companion.worker import FILING_SYSTEM, PHOTO_ADDENDUM, format_spaces

from .schema import AskCase, AskScenario, FilingCase, PhotoCase, load_jsonl

GOLDEN_DIR = Path(__file__).parent / "golden"


@dataclass
class GoldenDataset:
    directory: Path
    version: str
    today: str
    spaces: list[Space]
    filing_text: list[FilingCase]
    filing_photo: list[PhotoCase]
    ask_scenarios: dict[str, AskScenario]
    ask_cases: list[AskCase]

    @property
    def space_ids(self) -> list[str]:
        return [*[s.id for s in self.spaces], UNSURE_ID]

    def cases(self, suite: str) -> list[FilingCase | PhotoCase | AskCase]:
        if suite == "filing_text":
            return list(self.filing_text)
        if suite == "filing_photo":
            return list(self.filing_photo)
        if suite == "ask_grounded":
            return list(self.ask_cases)
        raise ValueError(f"unknown suite {suite!r}")


def _scenario_space(space_def) -> Space:
    return Space(space_def.id, space_def.name, space_def.kind, space_def.inside, space_def.outside)


def scenario_memories(scenario: AskScenario) -> list[Memory]:
    return [
        Memory(
            id=m.id,
            type=m.type,
            space=scenario.space.id,
            links=list(m.links),
            people=list(m.people),
            things=list(m.things),
            importance=m.importance,
            language=m.language,
            created=dt.date.fromisoformat(m.created),
            source=None,
            text=m.text,
        )
        for m in scenario.memories
    ]


def _validate_dataset(data: GoldenDataset) -> None:
    space_ids = set(data.space_ids)
    seen_ids: set[str] = set()

    def remember(case_id: str, where: str) -> None:
        if case_id in seen_ids:
            raise ValueError(f"duplicate golden id {case_id!r} in {where}")
        seen_ids.add(case_id)

    for case in data.filing_text:
        remember(case.id, "filing_text")
        for item in case.expected_items:
            unknown = set(item.space_accept) - space_ids
            if unknown:
                raise ValueError(f"{case.id}: unknown Space {sorted(unknown)}")

    for case in data.filing_photo:
        remember(case.id, "filing_photo")
        unknown = set(case.space_accept) - space_ids
        if unknown:
            raise ValueError(f"{case.id}: unknown Space {sorted(unknown)}")
        if not (data.directory / case.image).is_file():
            raise ValueError(f"{case.id}: image {case.image!r} does not exist")

    for scenario in data.ask_scenarios.values():
        if scenario.space.id not in space_ids:
            raise ValueError(f"scenario {scenario.id!r}: unknown Space {scenario.space.id!r}")

    for case in data.ask_cases:
        remember(case.id, "ask_grounded")
        scenario = data.ask_scenarios.get(case.scenario)
        if scenario is None:
            raise ValueError(f"{case.id}: unknown scenario {case.scenario!r}")
        memory_ids = {m.id for m in scenario.memories}
        allowed = set(case.expect.allowed_cite)
        unknown = allowed - memory_ids
        if unknown:
            raise ValueError(f"{case.id}: allowed_cite names unknown memories {sorted(unknown)}")
        for group in case.expect.must_cite_any:
            for memory_id in group:
                if memory_id not in memory_ids:
                    raise ValueError(f"{case.id}: must_cite_any names unknown memory {memory_id!r}")
                if memory_id not in allowed:
                    raise ValueError(f"{case.id}: must_cite_any memory {memory_id!r} is not in allowed_cite")
        if case.expect.answerable and not case.expect.must_cite_any:
            raise ValueError(f"{case.id}: answerable case needs must_cite_any")
        if not case.expect.answerable and case.expect.allowed_cite:
            raise ValueError(f"{case.id}: unanswerable case must have empty allowed_cite")
        if case.expect.language not in ("en", "de"):
            raise ValueError(f"{case.id}: unexpected language {case.expect.language!r}")


def load_golden(directory: Path | str | None = None) -> GoldenDataset:
    directory = Path(directory) if directory is not None else GOLDEN_DIR
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    spaces = parse_spaces((directory / "spaces.md").read_text(encoding="utf-8"))
    scenarios_raw = json.loads((directory / "ask_scenarios.json").read_text(encoding="utf-8"))
    scenarios = {
        key: AskScenario.model_validate({**value, "id": value.get("id", key)})
        for key, value in scenarios_raw.items()
    }
    data = GoldenDataset(
        directory=directory,
        version=str(manifest["version"]),
        today=str(manifest["today"]),
        spaces=spaces,
        filing_text=load_jsonl(directory / "filing_text.jsonl", FilingCase),
        filing_photo=load_jsonl(directory / "filing_photo.jsonl", PhotoCase),
        ask_scenarios=scenarios,
        ask_cases=load_jsonl(directory / "ask_grounded.jsonl", AskCase),
    )
    _validate_dataset(data)
    counts = {
        "filing_text": len(data.filing_text),
        "filing_photo": len(data.filing_photo),
        "ask_grounded": len(data.ask_cases),
    }
    expected = manifest.get("counts")
    if expected is not None and expected != counts:
        raise ValueError(f"manifest counts {expected} do not match loaded counts {counts}")
    return data


def filing_messages(
    case: FilingCase | PhotoCase, spaces: list[Space], *, today: str | None = None, photo: bool = False
) -> tuple[str, str]:
    day = case.today or today or ""
    system = FILING_SYSTEM.format(today=day, spaces=format_spaces(spaces))
    if photo:
        system += PHOTO_ADDENDUM
        note = (getattr(case, "note", None) or "").strip()
        note_line = f"My note with this photo: {note}" if note else "No note with this photo."
        user = f"Captured at {case.captured_at} (photo):\n\n{note_line}"
        return system, user
    user = f"Captured at {case.captured_at} ({case.kind}):\n\n{case.text.strip()}"
    return system, user


def ask_input(case: AskCase, scenario: AskScenario, num_ctx: int = 16000) -> tuple[str, list[Turn], str]:
    space = _scenario_space(scenario.space)
    memories = scenario_memories(scenario)
    prefix, _, _ = build_prefix(space, memories, num_ctx)
    history = [Turn(t.question, t.answer) for t in case.history]
    return prefix, history, case.question
