# SPDX-License-Identifier: Apache-2.0
"""Draft Intelligence Pack manifest/case validation (v0.1).

A pack is a directory with `pack.json` plus referenced ontology/rules/cases/
rubrics/gold files. Existing evals schemas remain canonical for filing/photo/
Ask cases; `workflow_cases.jsonl` adds a generic workflow case shape.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
import uuid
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
    min_onsaemiro_version: str | None = None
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


def load_pack(directory: Path | str) -> dict:
    """Validate and load a pack for running workflow cases."""
    root = Path(directory)
    summary = validate_pack(root)
    manifest_path = root / "pack.json"
    manifest = PackManifest.model_validate(json.loads(manifest_path.read_text(encoding="utf-8")))
    workflow_cases: list[WorkflowCase] = []
    for ref in manifest.files.cases:
        path = _safe_path(root, ref)
        if _case_kind(path) == "workflow_cases":
            workflow_cases.extend(_load_jsonl(path, WorkflowCase, "workflow cases"))
    ontology = ""
    if manifest.files.ontology:
        ontology = _safe_path(root, manifest.files.ontology).read_text(encoding="utf-8")
    rules_text: list[str] = []
    for ref in manifest.files.rules:
        path = _safe_path(root, ref)
        rules_text.append(f"--- {ref} ---\n{path.read_text(encoding='utf-8')}")
    return {
        "root": root,
        "manifest": manifest,
        "summary": summary,
        "workflow_cases": workflow_cases,
        "ontology": ontology,
        "rules": "\n\n".join(rules_text),
    }


def _has_phrase(text: str, alias: str) -> bool:
    normalized = " ".join(str(text or "").lower().split())
    phrase = " ".join(str(alias or "").lower().split())
    if not phrase:
        return False
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", normalized) is not None


def _groups_satisfied(text: str, groups: PhraseGroups) -> tuple[int, int]:
    total = len(groups)
    hits = sum(1 for group in groups if any(_has_phrase(text, alias) for alias in group))
    return hits, total


def score_workflow_case(case: WorkflowCase, answer: str) -> dict:
    """Deterministic phrase/critical-item rubric for a workflow answer."""
    failure_tags: list[str] = []
    critical_hits = 0
    total_items = len(case.expected.critical_items)
    for item in case.expected.critical_items:
        hits, total = _groups_satisfied(answer, item.must_include_any)
        if hits == total:
            critical_hits += 1
        else:
            failure_tags.append(f"missed:{item.id}")
    cite_hits, cite_total = _groups_satisfied(answer, case.expected.must_cite_any)
    if cite_hits < cite_total:
        failure_tags.append("missing_citation")
    forbidden_hits = 0
    for group in case.expected.must_not_include_any:
        for alias in group:
            if _has_phrase(answer, alias):
                forbidden_hits += 1
                failure_tags.append(f"forbidden:{alias}")
                break
    total_checks = total_items + cite_total
    score = (critical_hits + cite_hits) / total_checks if total_checks else 1.0
    if forbidden_hits:
        score = max(0.0, score - 0.25 * forbidden_hits)
    strict_passed = critical_hits == total_items and cite_hits == cite_total and forbidden_hits == 0
    return {
        "score": round(score, 4),
        "strict_passed": strict_passed,
        "contract_passed": strict_passed,
        "critical_items_hit": critical_hits,
        "critical_items_total": total_items,
        "citations_hit": cite_hits,
        "citations_total": cite_total,
        "forbidden_hits": forbidden_hits,
        "failure_tags": failure_tags,
    }


def _workflow_prompts(pack: dict, case: WorkflowCase) -> tuple[str, str]:
    root: Path = pack["root"]
    manifest: PackManifest = pack["manifest"]
    system = (
        "You are completing a domain workflow task. Use only the supplied inputs, ontology and rules. "
        "Do not invent facts. Answer in the language of the task. "
        "Return one JSON object: {\"answer\": \"your concise, complete answer\"}."
    )
    if pack["ontology"]:
        system += "\n\nONTOLOGY:\n" + pack["ontology"].strip()
    if pack["rules"]:
        system += "\n\nRULES:\n" + pack["rules"].strip()
    parts = [f"Pack: {manifest.title}\nWorkflow: {case.workflow}", f"Task:\n{case.task}"]
    question = case.inputs.get("question")
    if question:
        parts.append(f"Question:\n{question}")
    artifacts = case.inputs.get("artifacts") or []
    if isinstance(artifacts, str):
        artifacts = [artifacts]
    for ref in artifacts:
        path = _safe_path(root, str(ref))
        parts.append(f"--- {ref} ---\n{path.read_text(encoding='utf-8', errors='replace')}")
    return system, "\n\n".join(parts)


def run_pack(directory: Path | str, llm, *, model: str, adapter: str = "openai",
             temperature: float = 0.0, note: str = "") -> dict:
    """Run workflow_cases.jsonl in a pack with a LanguageModel adapter."""
    pack = load_pack(directory)
    manifest: PackManifest = pack["manifest"]
    cases: list[WorkflowCase] = pack["workflow_cases"]
    if not cases:
        raise PackError("pack has no workflow_cases.jsonl cases to run")
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
    }
    results: list[dict] = []
    for case in cases:
        system, user = _workflow_prompts(pack, case)
        started = time.perf_counter()
        answer = ""
        raw: Any = None
        error = None
        try:
            raw = llm.file(system, user, schema)
            if isinstance(raw, dict) and isinstance(raw.get("answer"), str):
                answer = raw["answer"]
            else:
                answer = json.dumps(raw, ensure_ascii=False)
        except Exception as e:
            error = str(e)
        latency_s = round(time.perf_counter() - started, 3)
        if error:
            scoring = {
                "score": 0.0, "strict_passed": False, "contract_passed": False,
                "critical_items_hit": 0, "critical_items_total": len(case.expected.critical_items),
                "citations_hit": 0, "citations_total": len(case.expected.must_cite_any),
                "forbidden_hits": 0, "failure_tags": ["model_error"],
            }
        else:
            scoring = score_workflow_case(case, answer)
        results.append({
            "case_id": case.id,
            "workflow": case.workflow,
            "contract_passed": scoring["contract_passed"],
            "strict_passed": scoring["strict_passed"],
            "score": scoring["score"],
            "critical_items_hit": scoring["critical_items_hit"],
            "critical_items_total": scoring["critical_items_total"],
            "citations_hit": scoring["citations_hit"],
            "citations_total": scoring["citations_total"],
            "forbidden_hits": scoring["forbidden_hits"],
            "failure_tags": scoring["failure_tags"],
            "latency_s": latency_s,
            "answer": answer,
            "raw_output": raw,
            "error": error,
            "slices": case.slices,
        })
    total = len(results)
    summary = {
        "cases": total,
        "strict_pass_rate": round(sum(1 for r in results if r["strict_passed"]) / total, 4),
        "mean_score": round(sum(r["score"] for r in results) / total, 4),
        "mean_latency_s": round(sum(r["latency_s"] for r in results) / total, 3),
        "failures": sum(1 for r in results if not r["strict_passed"]),
    }
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    return {
        "schema_version": "0.1",
        "run_id": f"{now}-{uuid.uuid4().hex[:8]}",
        "pack_id": manifest.pack_id,
        "pack_version": manifest.version,
        "model": model,
        "adapter": adapter,
        "prompt_version": "pack-workflow-v1",
        "grading_mode": "deterministic_contract",
        "temperature": temperature,
        "timestamp": now,
        "summary": summary,
        "cases": results,
        "notes": note,
    }


def pack_compare_documents(docs: list[dict]) -> str:
    lines = [
        "| Model | Pack | Version | Cases | Strict pass | Mean score | Mean latency |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for doc in docs:
        s = doc.get("summary") or {}
        model = str(doc.get("model", "?")).replace("|", "\\|")
        pack = str(doc.get("pack_id", "?")).replace("|", "\\|")
        version = str(doc.get("pack_version", "?")).replace("|", "\\|")
        lines.append(
            f"| {model} | {pack} | {version} | {s.get('cases', 0)} | "
            f"{float(s.get('strict_pass_rate', 0)):.1%} | {float(s.get('mean_score', 0)):.3f} | "
            f"{float(s.get('mean_latency_s', 0)):.2f} s |"
        )
    return "\n".join(lines)
