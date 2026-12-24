"""Draft Intelligence Pack manifest/case validation (v0.1).

A pack is a directory with `pack.json` plus referenced ontology/rules/cases/
rubrics/gold files. Existing evals schemas remain canonical for filing/photo/
Ask cases; `workflow_cases.jsonl` adds a generic workflow case shape.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schema import (
    AskCase,
    AskScenario,
    FilingCase,
    PhotoCase,
    PhraseGroups,
    load_jsonl,
)

Provenance = Literal[
    "synthetic", "synthetic-composite", "public", "real-redacted", "mixed", "roleplay"
]


class PackError(ValueError):
    """A pack that fails validation."""


class PackAuthor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = ""
    contact: str = ""


class PackRights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    training_allowed: bool = False
    commercial_use: bool = False
    redistribution: bool = False


class PackFiles(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ontology: str | None = None
    rules: list[str] = Field(default_factory=list)
    cases: list[str] = Field(default_factory=list)
    scenarios: list[str] = Field(default_factory=list)
    rubrics: list[str] = Field(default_factory=list)
    gold: list[str] = Field(default_factory=list)


class PackManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str
    pack_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,99}$")
    version: str
    title: str = Field(min_length=1)
    description: str = ""
    vertical: str = ""
    workflows: list[str] = Field(default_factory=list)
    author: PackAuthor = Field(default_factory=PackAuthor)
    license: str = Field(min_length=1)
    created_at: str | None = None
    provenance: Provenance = "synthetic"
    min_companion_version: str | None = None
    files: PackFiles
    counts: dict[str, int] = Field(default_factory=dict)
    curators: list[Any] = Field(default_factory=list)
    rights: PackRights | None = None


def _check_phrase_groups(groups: PhraseGroups, field: str) -> None:
    if not groups:
        raise ValueError(f"{field} must not be empty")
    for group in groups:
        if not group or any(not alias.strip() for alias in group):
            raise ValueError(f"{field} must not contain empty groups or aliases")


class WorkflowCriticalItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    must_include_any: PhraseGroups

    @model_validator(mode="after")
    def valid(self):
        _check_phrase_groups(self.must_include_any, "must_include_any")
        return self


class WorkflowExpected(BaseModel):
    model_config = ConfigDict(extra="forbid")
    critical_items: list[WorkflowCriticalItem] = Field(default_factory=list)
    must_cite_any: PhraseGroups = Field(default_factory=list)
    must_not_include_any: PhraseGroups = Field(default_factory=list)

    @model_validator(mode="after")
    def valid(self):
        ids = [item.id for item in self.critical_items]
        if len(ids) != len(set(ids)):
            raise ValueError("critical_items ids must be unique")
        if self.must_cite_any:
            _check_phrase_groups(self.must_cite_any, "must_cite_any")
        if self.must_not_include_any:
            _check_phrase_groups(self.must_not_include_any, "must_not_include_any")
        if not (self.critical_items or self.must_cite_any or self.must_not_include_any):
            raise ValueError("expected must have at least one critical item or phrase check")
        return self


class WorkflowCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    provenance: Provenance = "synthetic"
    workflow: str = Field(min_length=1)
    task: str = Field(min_length=1)
    inputs: dict[str, Any] = Field(default_factory=dict)
    expected: WorkflowExpected
    rubric_ref: str | None = None
    slices: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


def _safe_path(root: Path, ref: str) -> Path:
    if not ref or Path(ref).is_absolute():
        raise PackError(f"file path must be relative to the pack: {ref!r}")
    path = (root / ref).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError as e:
        raise PackError(f"file path escapes the pack: {ref!r}") from e
    if not path.is_file():
        raise PackError(f"referenced file does not exist: {ref!r}")
    return path


def _load_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise PackError(f"invalid JSON in {label} ({path.name}): {e}") from e


def _load_jsonl(path: Path, model: type, label: str) -> list:
    try:
        return load_jsonl(path, model)
    except Exception as e:
        raise PackError(f"invalid {label} ({path.name}): {e}") from e


def _case_kind(path: Path) -> str:
    name = path.name
    if name == "filing_text.jsonl":
        return "filing_text"
    if name == "filing_photo.jsonl":
        return "filing_photo"
    if name == "ask_grounded.jsonl":
        return "ask_grounded"
    if name == "workflow_cases.jsonl":
        return "workflow_cases"
    raise PackError(
        f"unknown case file {name!r}; expected filing_text.jsonl, filing_photo.jsonl, "
        "ask_grounded.jsonl or workflow_cases.jsonl"
    )


def validate_pack(directory: Path | str) -> dict:
    """Validate a pack directory and return a small summary dict."""
    root = Path(directory)
    manifest_path = root / "pack.json"
    if not manifest_path.is_file():
        raise PackError(f"missing pack.json in {root}")
    try:
        manifest = PackManifest.model_validate(_load_json(manifest_path, "pack.json"))
    except PackError:
        raise
    except Exception as e:
        raise PackError(f"invalid pack.json: {e}") from e

    files = manifest.files
    if files.ontology:
        _safe_path(root, files.ontology)
    for group in (files.rules, files.rubrics, files.gold):
        for ref in group:
            path = _safe_path(root, ref)
            if path.suffix.lower() == ".json":
                _load_json(path, ref)

    scenarios: dict[str, AskScenario] = {}
    for ref in files.scenarios:
        path = _safe_path(root, ref)
        raw = _load_json(path, ref)
        if not isinstance(raw, dict):
            raise PackError(f"scenarios file must be a JSON object: {ref!r}")
        for key, value in raw.items():
            if not isinstance(value, dict):
                raise PackError(f"scenario {key!r} in {ref!r} must be an object")
            try:
                scenarios[key] = AskScenario.model_validate({**value, "id": value.get("id", key)})
            except Exception as e:
                raise PackError(f"invalid scenario {key!r} in {ref!r}: {e}") from e

    seen_ids: set[str] = set()
    counts = {"filing_text": 0, "filing_photo": 0, "ask_grounded": 0, "workflow_cases": 0}

    for ref in files.cases:
        path = _safe_path(root, ref)
        kind = _case_kind(path)
        if kind == "filing_text":
            cases = _load_jsonl(path, FilingCase, "filing_text cases")
        elif kind == "filing_photo":
            cases = _load_jsonl(path, PhotoCase, "filing_photo cases")
            for case in cases:
                if case.image:
                    _safe_path(root, case.image)
        elif kind == "ask_grounded":
            cases = _load_jsonl(path, AskCase, "ask_grounded cases")
            for case in cases:
                scenario = scenarios.get(case.scenario)
                if scenario is None:
                    raise PackError(f"{case.id}: unknown scenario {case.scenario!r}")
                memory_ids = {m.id for m in scenario.memories}
                unknown = set(case.expect.allowed_cite) - memory_ids
                if unknown:
                    raise PackError(f"{case.id}: allowed_cite names unknown memories {sorted(unknown)}")
                for group in case.expect.must_cite_any:
                    for memory_id in group:
                        if memory_id not in memory_ids or memory_id not in case.expect.allowed_cite:
                            raise PackError(f"{case.id}: must_cite_any names invalid memory {memory_id!r}")
        else:
            cases = _load_jsonl(path, WorkflowCase, "workflow cases")

        for case in cases:
            if case.id in seen_ids:
                raise PackError(f"duplicate case id {case.id!r}")
            seen_ids.add(case.id)
        counts[kind] += len(cases)

    if files.cases and not any(counts.values()):
        raise PackError("pack has no cases")
    for key, expected in manifest.counts.items():
        if key not in counts:
            raise PackError(f"unknown counts key {key!r}")
        if expected != counts[key]:
            raise PackError(f"manifest counts {key!r}={expected} does not match {counts[key]}")

    return {
        "pack_id": manifest.pack_id,
        "version": manifest.version,
        "schema_version": manifest.schema_version,
        "provenance": manifest.provenance,
        "counts": counts,
    }
