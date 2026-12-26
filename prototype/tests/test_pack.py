# SPDX-License-Identifier: Apache-2.0
"""Tests for the draft Intelligence Pack validator."""

from __future__ import annotations

import json
from pathlib import Path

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


# --- Pack run / compare -----------------------------------------------------------------

from companion.adapters.fakes import FakeLanguageModel  # noqa: E402
from evals.cli import main as evals_main  # noqa: E402
from evals.pack import load_pack, pack_compare_documents, run_pack, score_workflow_case  # noqa: E402

EXAMPLE_PACK = Path(__file__).resolve().parents[1] / "evals" / "packs" / "example-procurement-synthetic"

GOOD_ANSWERS = [
    "The contract renews automatically unless written notice is given 90 days before renewal (section 2). "
    "Detention/waiting time after 2 hours is EUR 55 per hour (section 4). On-time delivery target is 95% (section 4). "
    "Carrier must keep at least EUR 2 million general liability insurance (section 5).",
    "Bid A is EUR 40 per pallet plus monthly fuel surcharge and detention after 3 hours; Bid B is EUR 44 per shipment "
    "with fuel included and 1-2 working days lead time. Bid A has the lower unit rate but Bid B has better transit time; "
    "clarify pallet vs shipment unit and accessorials (Bid A, Bid B).",
]


def test_pack_run_grades_workflow_cases_and_writes_scorecard(tmp_path):
    pack = load_pack(EXAMPLE_PACK)
    assert pack["manifest"].pack_id == "example-procurement-synthetic"
    assert len(pack["workflow_cases"]) == 2
    llm = FakeLanguageModel()
    llm.filing_results = [{"answer": GOOD_ANSWERS[0]}, {"answer": GOOD_ANSWERS[1]}]
    doc = run_pack(EXAMPLE_PACK, llm, model="fake-model", adapter="openai")
    assert doc["schema_version"] == "0.1"
    assert doc["pack_id"] == "example-procurement-synthetic"
    assert doc["pack_version"] == "0.1.0"
    assert doc["model"] == "fake-model"
    assert doc["summary"]["cases"] == 2
    assert doc["summary"]["strict_pass_rate"] == 1.0
    assert doc["cases"][0]["case_id"] == "wf-001" and doc["cases"][0]["strict_passed"] is True
    assert doc["cases"][1]["case_id"] == "wf-002" and doc["cases"][1]["strict_passed"] is True
    assert "ONTOLOGY" in llm.file_calls[0].system and "RULES" in llm.file_calls[0].system
    assert "renewal" in llm.file_calls[0].user.lower() and "90 days" in llm.file_calls[0].user.lower()
    table = pack_compare_documents([doc])
    assert "| fake-model | example-procurement-synthetic | 0.1.0 |" in table
    result_path = tmp_path / "run.json"
    result_path.write_text(json.dumps(doc), encoding="utf-8")
    code = evals_main(["pack", "compare", str(result_path)])
    assert code == 0


def test_pack_run_records_failures_and_forbidden_claims():
    case = load_pack(EXAMPLE_PACK)["workflow_cases"][0]
    scoring = score_workflow_case(case, "It has a 90 day renewal notice (section 2) and guaranteed delivery.")
    assert scoring["strict_passed"] is False
    assert "missed:accessorial" in scoring["failure_tags"]
    assert "forbidden:guaranteed delivery" in scoring["failure_tags"]
    llm = FakeLanguageModel()
    llm.filing_results = [{"answer": "incomplete"}, RuntimeError("endpoint down")]
    doc = run_pack(EXAMPLE_PACK, llm, model="broken-model")
    assert doc["summary"]["strict_pass_rate"] == 0.0
    assert doc["cases"][0]["strict_passed"] is False
    assert doc["cases"][1]["failure_tags"] == ["model_error"]
    assert "endpoint down" in doc["cases"][1]["error"]


def test_validate_pack_rejects_bad_workflow_and_missing_manifest(tmp_path):
    root = _make_pack(tmp_path)
    (root / "cases" / "workflow_cases.jsonl").write_text(json.dumps({
        "id": "wf-bad", "workflow": "x", "task": "y", "expected": {"critical_items": []},
    }) + "\n")
    with pytest.raises(PackError, match="expected must have at least"):
        validate_pack(root)
