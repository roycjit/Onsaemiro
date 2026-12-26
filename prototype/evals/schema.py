# SPDX-License-Identifier: Apache-2.0
"""Golden case schemas. All labels are human-authored and synthetic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

MemoryType = Literal["fact", "preference", "decision", "idea"]
PhraseGroups = list[list[str]]


def _check_groups(groups: list[list[str]], field: str) -> None:
    for group in groups:
        if not group or any(not alias.strip() for alias in group):
            raise ValueError(f"{field} must not contain empty groups or aliases")


class ExpectedItem(BaseModel):
    """One item a filing model should produce for a text/voice Capture."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["memory", "todo"]
    type_accept: list[MemoryType] | None = None
    space_accept: list[str]
    language: str
    importance_accept: list[int] | None = None
    people_any: PhraseGroups = Field(default_factory=list)
    things_any: PhraseGroups = Field(default_factory=list)
    must_include_any: PhraseGroups

    @model_validator(mode="after")
    def valid(self):
        if self.kind == "memory" and not self.type_accept:
            raise ValueError("a memory expected item needs type_accept")
        if self.kind == "todo" and self.type_accept is not None:
            raise ValueError("a todo expected item must set type_accept to null")
        if not self.space_accept or any(not s.strip() for s in self.space_accept):
            raise ValueError("space_accept must not be empty")
        if not self.language.strip():
            raise ValueError("language is required")
        if self.importance_accept is not None and (
            not self.importance_accept or any(i not in (1, 2, 3) for i in self.importance_accept)
        ):
            raise ValueError("importance_accept must contain values from 1 to 3")
        if not self.must_include_any:
            raise ValueError("must_include_any must have at least one group")
        _check_groups(self.must_include_any, "must_include_any")
        _check_groups(self.people_any, "people_any")
        _check_groups(self.things_any, "things_any")
        return self


class FilingCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    provenance: Literal["synthetic", "real-redacted"] = "synthetic"
    kind: Literal["text", "voice"] = "text"
    captured_at: str
    text: str
    language: str
    slices: list[str]
    today: str | None = None
    expected_items: list[ExpectedItem]


class PhotoKeyPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    must_include_any: PhraseGroups

    @model_validator(mode="after")
    def valid(self):
        if not self.must_include_any:
            raise ValueError("must_include_any must have at least one group")
        _check_groups(self.must_include_any, "must_include_any")
        return self


class PhotoCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    provenance: Literal["synthetic", "real-redacted"] = "synthetic"
    image: str
    note: str | None = None
    captured_at: str
    language: str
    space_accept: list[str]
    slices: list[str]
    today: str | None = None
    summary_include_any: PhraseGroups
    key_points: list[PhotoKeyPoint]
    min_items: int = 3
    max_items: int = 6
    forbidden_item_any: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid(self):
        if not self.space_accept:
            raise ValueError("space_accept must not be empty")
        if not self.summary_include_any:
            raise ValueError("summary_include_any must have at least one group")
        _check_groups(self.summary_include_any, "summary_include_any")
        if not self.key_points:
            raise ValueError("key_points must not be empty")
        if not (0 <= self.min_items <= self.max_items):
            raise ValueError("invalid min_items/max_items")
        return self


class SpaceDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    kind: Literal["Project", "Area", "Resource"]
    inside: str
    outside: str


class ScenarioMemory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: MemoryType
    text: str
    created: str
    importance: int = Field(default=2, ge=1, le=3)
    people: list[str] = Field(default_factory=list)
    things: list[str] = Field(default_factory=list)
    language: str = "en"
    links: list[str] = Field(default_factory=list)


class AskScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    space: SpaceDef
    memories: list[ScenarioMemory]

    @model_validator(mode="after")
    def valid(self):
        ids = [m.id for m in self.memories]
        if len(ids) != len(set(ids)):
            raise ValueError(f"scenario {self.id!r} has duplicate memory ids")
        return self


class HistoryTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str


class AskExpect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answerable: bool
    language: str
    must_cite_any: PhraseGroups = Field(default_factory=list)
    allowed_cite: list[str] = Field(default_factory=list)
    must_include_any: PhraseGroups = Field(default_factory=list)
    must_not_include_any: PhraseGroups = Field(default_factory=list)
    max_sentences: int = Field(default=3, ge=1)
    max_chars: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def valid(self):
        _check_groups(self.must_cite_any, "must_cite_any")
        _check_groups(self.must_include_any, "must_include_any")
        _check_groups(self.must_not_include_any, "must_not_include_any")
        return self


class AskCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    provenance: Literal["synthetic", "real-redacted"] = "synthetic"
    scenario: str
    question: str
    history: list[HistoryTurn] = Field(default_factory=list)
    slices: list[str]
    expect: AskExpect


T = TypeVar("T", bound=BaseModel)


def load_jsonl(path: Path, model: type[T]) -> list[T]:
    cases: list[T] = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value: Any = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{path.name}:{n}: invalid JSON: {e}") from e
        try:
            cases.append(model.model_validate(value))
        except Exception as e:
            raise ValueError(f"{path.name}:{n}: {e}") from e
    return cases
