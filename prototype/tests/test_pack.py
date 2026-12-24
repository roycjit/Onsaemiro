"""Tests for the draft Intelligence Pack validator."""

from __future__ import annotations

import json

import pytest

from evals.pack import PackError, validate_pack


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _manifest(cases, **extra):
    return {
        "schema_version": "0.1",
        "pack_id": "test-pack",
        "version": "0.1.0",
        "title": "Test pack",
        "license": "Apache-2.0",
        "provenance": "synthetic",
        "files": {"ontology": "ontology.md", "cases": cases, "rubrics": ["rubrics/rubric.json"]},
        "counts": extra.pop("counts", {}),
        **extra,
    }


def _make_pack(tmp_path, cases=None, manifest_extra=None):
    root = tmp_path / "pack"
    _write(root / "ontology.md", "# Ontology\n")
    _write(root / "rubrics" / "rubric.json", json.dumps({"rubrics": {"default": {"criteria": {}}}}))
    if cases is None:
        cases = [
            "cases/filing_text.jsonl",
            "cases/workflow_cases.jsonl",
        ]
        _write(
            root / "cases" / "filing_text.jsonl",
            json.dumps(
                {
                    "id": "ft-001",
                    "provenance": "synthetic",
                    "kind": "text",
                    "captured_at": "2026-12-24T10:00:00+01:00",
                    "text": "Remember to send the signed rate card tomorrow.",
                    "language": "en",
                    "slices": ["en"],
                    "expected_items": [
                        {
                            "kind": "todo",
                            "type_accept": None,
                            "space_accept": ["work"],
                            "language": "en",
                            "must_include_any": [["rate card"]],
                        }
                    ],
                }
            )
            + "\n",
        )
        _write(
            root / "cases" / "workflow_cases.jsonl",
            json.dumps(
                {
                    "id": "wf-001",
                    "provenance": "synthetic-composite",
                    "workflow": "logistics.procurement.contract_handoff",
                    "task": "List the obligations from the contract.",
                    "inputs": {"artifacts": ["inputs/contract.txt"]},
                    "expected": {
                        "critical_items": [
                            {"id": "renewal", "must_include_any": [["renewal", "notice period"]]}
                        ]
                    },
                }
            )
            + "\n",
        )
    (root / "pack.json").write_text(
        json.dumps(_manifest(cases, **(manifest_extra or {}))), encoding="utf-8"
    )
    return root


def test_validate_pack_counts_and_summary(tmp_path):
    root = _make_pack(tmp_path)
    result = validate_pack(root)
    assert result["pack_id"] == "test-pack"
    assert result["counts"] == {
        "filing_text": 1,
        "filing_photo": 0,
        "ask_grounded": 0,
        "workflow_cases": 1,
    }


def test_validate_pack_rejects_missing_file(tmp_path):
    root = _make_pack(tmp_path, cases=["cases/missing.jsonl"])
    with pytest.raises(PackError, match="does not exist"):
        validate_pack(root)


def test_validate_pack_rejects_duplicate_ids(tmp_path):
    root = _make_pack(tmp_path)
    _write(
        root / "cases" / "workflow_cases.jsonl",
        '{"id":"ft-001","workflow":"x","task":"y","expected":{"must_not_include_any":[["bad"]]}}\n',
    )
    with pytest.raises(PackError, match="duplicate case id"):
        validate_pack(root)


def test_validate_pack_rejects_count_mismatch(tmp_path):
    root = _make_pack(tmp_path, manifest_extra={"counts": {"filing_text": 99}})
    with pytest.raises(PackError, match="does not match"):
        validate_pack(root)


def test_validate_pack_rejects_path_escape(tmp_path):
    root = _make_pack(tmp_path, cases=["../outside.jsonl"])
    with pytest.raises(PackError, match="escapes the pack"):
        validate_pack(root)
