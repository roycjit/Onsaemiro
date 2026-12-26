# SPDX-License-Identifier: Apache-2.0
"""Fast tests for the synthetic golden evaluation suite (no real model calls)."""

from __future__ import annotations

import json

import pytest

from onsaemiro.adapters import LanguageModel, ModelError, Turn
from evals import load_golden
from evals.cli import compare_documents, format_summary, main
from evals.datasets import ask_input, filing_messages
from evals.judge import (
    ASK_CRITERIA,
    FILING_CRITERIA,
    JudgeError,
    RubricJudge,
    _extract_json,
    _score_result,
)
from evals.runner import SUITES, run_all
from evals.scoring import score_ask, score_filing_photo, score_filing_text, summarise
from evals.schema import AskCase, FilingCase, PhotoCase


def _groups_first(groups: list[list[str]]) -> str:
    return " ".join(group[0] for group in groups)


def oracle_filing(case: FilingCase) -> dict:
    items = []
    for exp in case.expected_items:
        items.append(
            {
                "kind": exp.kind,
                "type": exp.type_accept[0] if exp.kind == "memory" else None,
                "text": _groups_first(exp.must_include_any),
                "space": exp.space_accept[0],
                "people": [group[0] for group in exp.people_any],
                "things": [group[0] for group in exp.things_any],
                "importance": exp.importance_accept[0] if exp.importance_accept else 2,
                "language": exp.language,
            }
        )
    return {"items": items, "language": case.language}


def oracle_photo(case: PhotoCase) -> dict:
    items = []
    for point in case.key_points:
        items.append(
            {
                "kind": "memory",
                "type": "idea",
                "text": _groups_first(point.must_include_any),
                "space": case.space_accept[0],
                "people": [],
                "things": [],
                "importance": 2,
                "language": case.language,
            }
        )
    return {
        "items": items,
        "language": case.language,
        "summary": _groups_first(case.summary_include_any),
    }


def oracle_ask(case: AskCase) -> dict:
    ids: list[str] = []
    for group in case.expect.must_cite_any:
        if group and group[0] not in ids:
            ids.append(group[0])
    return {
        "answer": _groups_first(case.expect.must_include_any) + ".",
        "language": case.expect.language,
        "memory_ids": ids,
    }


def test_golden_dataset_loads_and_is_consistent():
    golden = load_golden()
    assert golden.version == "1.0.7"
    assert golden.today == "2026-12-16"
    assert len(golden.filing_text) == 24
    assert len(golden.filing_photo) == 4
    assert len(golden.ask_cases) == 32
    assert [s.id for s in golden.spaces] == [
        "projects", "client-work", "travel", "admin", "learning", "tools",
    ]
    assert "unsure" in golden.space_ids

    ids: list[str] = []
    for suite in SUITES:
        for case in golden.cases(suite):
            ids.append(case.id)
            assert case.provenance == "synthetic"
            assert case.slices, case.id
            if suite == "filing_photo":
                assert (golden.directory / case.image).read_bytes().startswith(b"\x89PNG")
    assert len(ids) == len(set(ids))
    for name, scenario in golden.ask_scenarios.items():
        assert scenario.id == name
        assert len(scenario.memories) >= 8


def test_prompts_use_onsaemiro_sources():
    golden = load_golden()
    case = golden.filing_text[3]  # ft-004 mixed language
    system, user = filing_messages(case, golden.spaces, today=golden.today)
    assert "Today is 2026-12-16." in system
    assert "- id: tools | Tools | Resource" in system
    assert "Never use kind \"todo\" for a decision" in system
    assert "Follow the \"in\" and \"out\" descriptions" in system
    assert "return an empty items list" in system
    assert "Examples:" in system
    assert user.startswith("Captured at 2026-12-16 09:33 (text):")
    assert "Buy a new microphone for the client project tomorrow." in user

    photo = golden.filing_photo[0]
    system, user = filing_messages(photo, golden.spaces, today=golden.today, photo=True)
    assert "This Capture is a photo" in system
    assert "My note with this photo: Next page" in user

    ask_case = golden.ask_cases[0]
    prefix, history, question = ask_input(ask_case, golden.ask_scenarios[ask_case.scenario])
    assert "[m-cn-1]" in prefix
    assert "Answer only from the Memories" in prefix
    assert history == []
    assert question == ask_case.question

    history_case = golden.ask_cases[3]  # ask-004 German after English
    _, history, _ = ask_input(history_case, golden.ask_scenarios[history_case.scenario])
    assert len(history) == 1 and isinstance(history[0], Turn)


@pytest.mark.parametrize("case", load_golden().filing_text, ids=lambda c: c.id)
def test_filing_text_oracle_passes(case):
    golden = load_golden()
    result = score_filing_text(oracle_filing(case), case, golden.space_ids)
    assert result["passed"], result
    assert result["score"] == 1.0
    assert result["metrics"]["schema_ok"] is True


def test_filing_extra_item_and_unknown_space_and_language():
    golden = load_golden()
    case = golden.filing_text[0]  # ft-001
    raw = oracle_filing(case)
    raw["items"].append({
        "kind": "memory", "type": "fact", "text": "Unrelated extra item.", "space": "client-work",
        "people": [], "things": [], "importance": 1, "language": "en",
    })
    result = score_filing_text(raw, case, golden.space_ids)
    assert not result["passed"]
    assert result["metrics"]["item_precision"] < 1.0
    assert result["metrics"]["extras"] == 1
    assert 0 < result["score"] < 1

    bad = oracle_filing(case)
    bad["items"][0]["space"] = "mars"
    result = score_filing_text(bad, case, golden.space_ids)
    assert result["score"] == 0.0
    assert not result["schema_ok"]
    assert "unknown Spaces" in result["errors"][0]

    invalid = {"items": [{"kind": "memory"}], "language": "en"}
    result = score_filing_text(invalid, case, golden.space_ids)
    assert result["score"] == 0.0 and not result["passed"]


def test_filing_mixed_language_items_are_checked_per_item():
    golden = load_golden()
    case = golden.filing_text[3]  # ft-004 mixed de/en
    raw = oracle_filing(case)
    raw["items"][0]["language"], raw["items"][1]["language"] = "en", "de"
    result = score_filing_text(raw, case, golden.space_ids)
    assert not result["passed"]
    assert result["metrics"]["language_accuracy"] == 0.0
    assert result["score"] < 1.0


def test_filing_filler_only_accepts_empty_and_rejects_extras():
    golden = load_golden()
    case = next(c for c in golden.filing_text if c.id == "ft-006")
    ok = score_filing_text({"items": [], "language": "de"}, case, golden.space_ids)
    assert ok["passed"] and ok["score"] == 1.0

    extra = {"items": [oracle_filing(golden.filing_text[0])["items"][0]], "language": "de"}
    bad = score_filing_text(extra, case, golden.space_ids)
    assert not bad["passed"]
    assert bad["metrics"]["item_f1"] == 0.0


def test_filing_error_is_recorded_as_schema_failure():
    golden = load_golden()
    case = golden.filing_text[0]
    result = score_filing_text(None, case, golden.space_ids, error="ModelError: down")
    assert result["score"] == 0.0 and not result["passed"]
    assert result["errors"] == ["ModelError: down"]


@pytest.mark.parametrize("case", load_golden().filing_photo, ids=lambda c: c.id)
def test_filing_photo_oracle_passes(case):
    golden = load_golden()
    result = score_filing_photo(oracle_photo(case), case, golden.space_ids)
    assert result["passed"], result
    assert result["score"] == 1.0


def test_photo_note_as_todo_and_wrong_space_fail():
    golden = load_golden()
    case = golden.filing_photo[0]  # note "Next page"
    raw = oracle_photo(case)
    raw["items"].append({
        "kind": "todo", "type": None, "text": "Next page", "space": "learning",
        "people": [], "things": [], "importance": 1, "language": "en",
    })
    result = score_filing_photo(raw, case, golden.space_ids)
    assert not result["passed"]
    assert result["metrics"]["note_ok"] is False
    assert result["metrics"]["forbidden_todo"] is True

    wrong = oracle_photo(case)
    for item in wrong["items"]:
        item["space"] = "tools"
    result = score_filing_photo(wrong, case, golden.space_ids)
    assert not result["passed"]
    assert result["metrics"]["space_ok"] is False

    missing_summary = oracle_photo(case)
    missing_summary["summary"] = "Something unrelated."
    result = score_filing_photo(missing_summary, case, golden.space_ids)
    assert not result["passed"]
    assert result["metrics"]["summary_ok"] is False


@pytest.mark.parametrize("case", load_golden().ask_cases, ids=lambda c: c.id)
def test_ask_oracle_passes(case):
    golden = load_golden()
    scenario = golden.ask_scenarios[case.scenario]
    result = score_ask(oracle_ask(case), case, scenario)
    assert result["passed"], result
    assert result["score"] == 1.0


def test_ask_bad_citation_unanswerable_and_language_fail():
    golden = load_golden()
    case = golden.ask_cases[4]  # ask-005 workshop
    scenario = golden.ask_scenarios[case.scenario]
    raw = oracle_ask(case)
    raw["memory_ids"] = ["m-cn-8"]
    result = score_ask(raw, case, scenario)
    assert not result["passed"]
    assert result["metrics"]["citation_precision"] == 0.0
    assert result["metrics"]["cited_disallowed"] == ["m-cn-8"]

    raw = oracle_ask(case)
    raw["memory_ids"] = ["not-a-memory"]
    result = score_ask(raw, case, scenario)
    assert not result["passed"]
    assert result["metrics"]["cited_disallowed"] == ["not-a-memory"]

    unanswerable = next(c for c in golden.ask_cases if c.id == "ask-014")
    scenario = golden.ask_scenarios[unanswerable.scenario]
    raw = {"answer": "The best beach is Carcavelos.", "language": "en", "memory_ids": []}
    result = score_ask(raw, unanswerable, scenario)
    assert not result["passed"]
    assert result["metrics"]["forbidden_violations"] == 1

    switch = next(c for c in golden.ask_cases if c.id == "ask-004")
    scenario = golden.ask_scenarios[switch.scenario]
    raw = oracle_ask(switch)
    raw["language"] = "en"
    result = score_ask(raw, switch, scenario)
    assert not result["passed"]
    assert result["metrics"]["language_ok"] is False

    too_long = next(c for c in golden.ask_cases if c.id == "ask-022")
    scenario = golden.ask_scenarios[too_long.scenario]
    raw = oracle_ask(too_long)
    raw["answer"] = "Habit. Filing. Payoff. Waiting. Voice."
    result = score_ask(raw, too_long, scenario)
    assert not result["passed"]
    assert result["metrics"]["conciseness_ok"] is False


def test_summarise_and_slices():
    results = [
        {"score": 1.0, "passed": True, "metrics": {"schema_ok": True}, "latency_ms": 100, "slices": ["a"]},
        {"score": 0.5, "passed": False, "metrics": {"schema_ok": False}, "latency_ms": 300, "slices": ["a", "b"]},
    ]
    summary = summarise(results)
    assert summary == {
        "cases": 2, "strict_pass_rate": 0.5, "mean_score": 0.75,
        "contract_pass_rate": 0.5, "contract_mean_score": 0.75,
        "judge_mean_score": None, "judge_errors": 0,
        "mean_latency_ms": 200.0, "schema_failure_rate": 0.5, "errors": 0,
    }


class FakeEvalModel(LanguageModel):
    def __init__(self, golden, *, fail_first=False):
        self.filing = [oracle_filing(c) for c in golden.filing_text]
        self.photos = [oracle_photo(c) for c in golden.filing_photo]
        self.answers = [oracle_ask(c) for c in golden.ask_cases]
        self.fail_first = fail_first
        self.calls = {"file": 0, "image": 0, "answer": 0}

    def file(self, system, user, schema):
        self.calls["file"] += 1
        if self.fail_first and self.calls["file"] == 1:
            raise ModelError("server down")
        return self.filing.pop(0)

    def file_image(self, system, user, image, filename, schema):
        self.calls["image"] += 1
        assert image.startswith(b"\x89PNG")
        return self.photos.pop(0)

    def preload(self, prefix):
        return None

    def answer(self, prefix, history, question, schema):
        self.calls["answer"] += 1
        assert question and prefix
        return self.answers.pop(0)

    def is_loaded(self):
        return True


def test_runner_runs_all_suites_with_fake_model():
    golden = load_golden()
    model = FakeEvalModel(golden)
    doc = run_all(model, golden)
    assert doc["meta"]["suite_version"] == "1.0.7"
    assert doc["meta"]["suites"] == list(SUITES)
    assert model.calls == {"file": 24, "image": 4, "answer": 32}
    for suite in SUITES:
        summary = doc["suites"][suite]["summary"]
        assert summary["cases"] == len(golden.cases(suite))
        assert summary["strict_pass_rate"] == 1.0
        assert summary["mean_score"] == 1.0
        assert summary["schema_failure_rate"] == 0.0
    json.dumps(doc)  # result document is JSON serialisable


def test_runner_records_model_error_and_continues():
    golden = load_golden()
    model = FakeEvalModel(golden, fail_first=True)
    model.filing = [oracle_filing(golden.filing_text[1])]
    doc = run_all(model, golden, suites=["filing_text"], case_ids=["ft-001", "ft-002"])
    cases = doc["suites"]["filing_text"]["cases"]
    assert cases[0]["error"].startswith("ModelError:")
    assert cases[0]["score"] == 0.0 and not cases[0]["passed"]
    assert cases[1]["passed"]
    summary = doc["suites"]["filing_text"]["summary"]
    assert summary["errors"] == 1
    assert summary["strict_pass_rate"] == 0.5


def test_judge_receives_canonicalised_filing_with_todo_type_null():
    golden = load_golden()
    case = golden.filing_text[0]  # ft-001: one memory and one todo
    raw = oracle_filing(case)
    raw["items"][1]["type"] = "decision"  # model wrote a type on a To-do; FiledItem forces null
    seen = {}

    class CapturingJudge(FakeJudge):
        def evaluate_filing_text(self, case_arg, raw_arg):
            seen["raw"] = raw_arg
            return super().evaluate_filing_text(case_arg, raw_arg)

    model = FakeEvalModel(golden)
    model.filing = [raw]
    run_all(model, golden, suites=["filing_text"], case_ids=[case.id], judge=CapturingJudge(score=1.0))
    assert seen["raw"]["items"][1]["type"] is None


def test_runner_retries_transient_model_error():
    golden = load_golden()
    case = golden.filing_text[0]
    model = FakeEvalModel(golden, fail_first=True)
    model.filing = [oracle_filing(case)]
    doc = run_all(model, golden, suites=["filing_text"], case_ids=[case.id], retries=1, retry_delay=0)
    result = doc["suites"]["filing_text"]["cases"][0]
    assert result["passed"] and result["attempts"] == 2
    assert doc["suites"]["filing_text"]["summary"]["errors"] == 0


def test_cli_resume_skips_completed_cases_and_merges(tmp_path, monkeypatch):
    golden = load_golden()
    out = tmp_path / "resume.json"
    first = FakeEvalModel(golden)
    first.filing = [oracle_filing(golden.filing_text[0])]
    partial = run_all(first, golden, suites=["filing_text"], case_ids=[golden.filing_text[0].id])
    out.write_text(json.dumps(partial), encoding="utf-8")

    second = FakeEvalModel(golden)
    second.filing = [oracle_filing(c) for c in golden.filing_text[1:]]
    monkeypatch.setattr("evals.cli._make_llm", lambda args: second)
    code = main([
        "run", "--model", "fake-model", "--api-url", "http://127.0.0.1:9/v1",
        "--suite", "filing_text", "--resume", "--out", str(out),
    ])
    assert code == 0
    assert second.calls["file"] == 23  # ft-001 was already complete
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert len(doc["suites"]["filing_text"]["cases"]) == 24
    assert doc["suites"]["filing_text"]["summary"]["strict_pass_rate"] == 1.0


def test_photo_schema_requires_summary_and_text_schema_does_not():
    from onsaemiro.models import filing_schema

    assert "summary" in filing_schema(["unsure"], require_summary=True)["required"]
    assert "summary" not in filing_schema(["unsure"])["required"]


def test_cli_run_writes_result_and_compare_renders_table(tmp_path, monkeypatch, capsys):
    golden = load_golden()
    model = FakeEvalModel(golden)
    model.filing = [oracle_filing(golden.filing_text[0])]
    monkeypatch.setattr("evals.cli._make_llm", lambda args: model)
    out = tmp_path / "result.json"
    code = main([
        "run", "--model", "fake-model", "--api-url", "http://127.0.0.1:9/v1",
        "--suite", "filing_text", "--case", "ft-001", "--out", str(out), "--note", "16 GB test",
    ])
    assert code == 0
    printed = capsys.readouterr().out
    assert "filing_text: 1 cases, strict pass 100.0%" in printed
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["meta"]["model"] == "fake-model"
    assert doc["meta"]["note"] == "16 GB test"
    assert doc["suites"]["filing_text"]["summary"]["cases"] == 1

    table = compare_documents([doc])
    assert "| Model | Suite | Cases | Contract pass | Judge score | Strict pass | Mean score | Mean latency |" in table
    assert "| fake-model | filing_text | 1 | 100.0% | — | 100.0% | 1.000 |" in table
    assert "fake-model" in format_summary(doc)


def test_extract_json_and_score_result_validation():
    assert _extract_json('```json\n{"criteria": {}, "reason": "ok"}\n```') == {"criteria": {}, "reason": "ok"}
    assert _extract_json('some text {"criteria": {}, "reason": "ok"} trailing')["reason"] == "ok"
    with pytest.raises(JudgeError):
        _extract_json("not json at all")

    result = _score_result(
        {"criteria": {key: 1.0 for key in FILING_CRITERIA}, "reason": "exact"},
        FILING_CRITERIA,
    )
    assert result["score"] == 1.0
    assert result["criteria"] == {key: 1.0 for key in FILING_CRITERIA}
    assert result["reason"] == "exact"

    with pytest.raises(JudgeError):
        _score_result({"criteria": {"item_fidelity": 1.0}, "reason": "missing"}, FILING_CRITERIA)
    with pytest.raises(JudgeError):
        _score_result({"criteria": {key: 2.0 for key in FILING_CRITERIA}, "reason": "bad"}, FILING_CRITERIA)
    with pytest.raises(JudgeError):
        _score_result({"criteria": {key: "high" for key in FILING_CRITERIA}, "reason": "bad"}, FILING_CRITERIA)


def test_rubric_judge_calls_endpoint_and_builds_ask_prompt(monkeypatch):
    golden = load_golden()
    case = golden.ask_cases[0]
    scenario = golden.ask_scenarios[case.scenario]
    captured: dict = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{
                    "message": {
                        "content": json.dumps({
                            "criteria": {key: 1.0 for key in (*ASK_CRITERIA, *FILING_CRITERIA)},
                            "reason": "grounded",
                        })
                    }
                }]
            }

    def fake_post(url, json=None, timeout=None, headers=None):
        captured["url"] = url
        captured["body"] = json
        captured["headers"] = headers
        return FakeResponse()

    monkeypatch.setattr("evals.judge.httpx.post", fake_post)
    judge = RubricJudge("https://openrouter.ai/api/v1", "judge-model",
                        headers={"Authorization": "Bearer test-key", "X-Title": "Onsaemiro Golden Eval"},
                        spaces=golden.spaces)
    out = judge.evaluate_ask(case, scenario, oracle_ask(case))
    assert out["score"] == 1.0
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["body"]["model"] == "judge-model"
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["headers"]["X-Title"] == "Onsaemiro Golden Eval"
    assert "response_format" not in captured["body"]
    user_prompt = captured["body"]["messages"][1]["content"]
    assert "CURRENT QUESTION" in user_prompt
    assert "[m-cn-1]" in user_prompt
    assert "sounds like | seems like" in user_prompt  # all aliases shown, not just first
    assert "CANDIDATE OUTPUT" in user_prompt

    # Filing rubric includes the actual Space definitions for the judge.
    filing_case = golden.filing_text[9]
    judge.evaluate_filing_text(filing_case, oracle_filing(filing_case))
    filing_prompt = captured["body"]["messages"][1]["content"]
    assert "SPACES" in filing_prompt
    assert "travel | Travel | Project" in filing_prompt


class FakeJudge:
    def __init__(self, score=1.0, fail=False):
        self.score = score
        self.fail = fail
        self.calls = 0

    def _result(self):
        self.calls += 1
        if self.fail:
            raise JudgeError("judge unavailable")
        return {"score": self.score, "criteria": {}, "reason": "fake", "prompt_version": "1"}

    def evaluate_filing_text(self, case, raw):
        return self._result()

    def evaluate_filing_photo(self, case, raw):
        return self._result()

    def evaluate_ask(self, case, scenario, raw):
        return self._result()


def test_runner_with_judge_uses_hybrid_score_and_gate():
    golden = load_golden()
    case = golden.filing_text[0]
    model = FakeEvalModel(golden)
    model.filing = [oracle_filing(case)]

    low = FakeJudge(score=0.5)
    doc = run_all(model, golden, suites=["filing_text"], case_ids=[case.id], judge=low, judge_threshold=0.75)
    result = doc["suites"]["filing_text"]["cases"][0]
    assert result["contract_passed"] and result["contract_score"] == 1.0
    assert result["judge"]["score"] == 0.5
    assert result["score"] == 0.7
    assert not result["passed"]
    summary = doc["suites"]["filing_text"]["summary"]
    assert summary["contract_pass_rate"] == 1.0
    assert summary["judge_mean_score"] == 0.5
    assert summary["strict_pass_rate"] == 0.0

    model = FakeEvalModel(golden)
    model.filing = [oracle_filing(case)]
    high = FakeJudge(score=1.0)
    doc = run_all(model, golden, suites=["filing_text"], case_ids=[case.id], judge=high, judge_threshold=0.75)
    result = doc["suites"]["filing_text"]["cases"][0]
    assert result["passed"] and result["score"] == 1.0
    assert high.calls == 1


def test_runner_judge_failure_is_visible_and_schema_failure_skips_judge():
    golden = load_golden()
    case = golden.filing_text[0]
    model = FakeEvalModel(golden)
    model.filing = [oracle_filing(case)]
    failing = FakeJudge(fail=True)
    doc = run_all(model, golden, suites=["filing_text"], case_ids=[case.id], judge=failing)
    result = doc["suites"]["filing_text"]["cases"][0]
    assert result["score"] == 0.0 and not result["passed"]
    assert "judge error" in result["errors"][-1]
    summary = doc["suites"]["filing_text"]["summary"]
    assert summary["judge_errors"] == 1
    assert summary["judge_mean_score"] is None

    # Schema failure skips the judge and never calls it.
    class BadModel(FakeEvalModel):
        def file(self, system, user, schema):
            return {"items": [{"kind": "memory"}], "language": "en"}

    bad = BadModel(golden)
    skipped = FakeJudge(score=1.0)
    doc = run_all(bad, golden, suites=["filing_text"], case_ids=[case.id], judge=skipped)
    result = doc["suites"]["filing_text"]["cases"][0]
    assert result["score"] == 0.0 and not result["passed"]
    assert result["judge"]["skipped"] is True
    assert skipped.calls == 0
    assert doc["suites"]["filing_text"]["summary"]["judge_mean_score"] is None
    assert doc["suites"]["filing_text"]["summary"]["judge_errors"] == 0


def test_contract_scoring_alone_can_be_gamed_and_judge_catches_it():
    """Contract checks are a gate, not an intelligence score: the semantic
    judge layer is required for benchmarking."""
    golden = load_golden()
    case = next(c for c in golden.ask_cases if c.id == "ask-005")
    scenario = golden.ask_scenarios[case.scenario]
    stuffed = {"answer": "20 January room 4.", "language": "en", "memory_ids": ["m-cn-7"]}
    contract = score_ask(stuffed, case, scenario)
    assert contract["passed"] and contract["score"] == 1.0  # keyword stuffing passes contract alone

    model = FakeEvalModel(golden)
    model.answers = [stuffed]
    doc = run_all(model, golden, suites=["ask_grounded"], case_ids=[case.id],
                  judge=FakeJudge(score=0.2), judge_threshold=0.75)
    result = doc["suites"]["ask_grounded"]["cases"][0]
    assert result["contract_passed"]
    assert result["judge"]["score"] == 0.2
    assert not result["passed"]
    assert result["score"] == 0.52


def test_cli_validate_accepts_golden_and_rejects_bad_dir(tmp_path, capsys):
    assert main(["validate"]) == 0
    assert "valid golden dataset v1.0.7: 24 filing_text, 4 filing_photo, 32 ask_grounded" in capsys.readouterr().out
    assert main(["validate", "--golden", str(tmp_path)]) == 1
    assert "invalid golden dataset" in capsys.readouterr().err


def test_openrouter_headers_are_built_without_leaking_key(monkeypatch):
    from evals.cli import _candidate_key, _headers_for, _judge_key

    assert _headers_for("http://127.0.0.1:8080/v1", "k") == {"Authorization": "Bearer k"}
    assert _headers_for("https://openrouter.ai/api/v1", "k") == {
        "Authorization": "Bearer k",
        "X-Title": "Onsaemiro Golden Eval",
    }
    assert _headers_for("https://openrouter.ai/api/v1", None) == {"X-Title": "Onsaemiro Golden Eval"}
    assert _headers_for("http://127.0.0.1:8080/v1", None) == {}

    class Args:
        api_url = "http://127.0.0.1:8080/v1"
        api_key = None
        judge_api_key = None

    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    assert _candidate_key(Args()) is None  # OpenRouter key is not sent to a local candidate
    assert _judge_key(Args(), "https://openrouter.ai/api/v1") == "or-key"
    assert _judge_key(Args(), "http://127.0.0.1:9000/v1") is None


def test_cli_rejects_self_judge_by_default(monkeypatch):
    golden = load_golden()
    model = FakeEvalModel(golden)
    monkeypatch.setattr("evals.cli._make_llm", lambda args: model)
    with pytest.raises(SystemExit):
        main([
            "run", "--model", "same-model", "--api-url", "http://127.0.0.1:9/v1",
            "--judge-model", "same-model", "--suite", "filing_text", "--case", "ft-001",
        ])


def test_compare_shows_judge_score(tmp_path, monkeypatch, capsys):
    golden = load_golden()
    case = golden.filing_text[0]
    model = FakeEvalModel(golden)
    model.filing = [oracle_filing(case)]
    judge = FakeJudge(score=0.9)
    monkeypatch.setattr("evals.cli._make_llm", lambda args: model)
    monkeypatch.setattr("evals.cli.RubricJudge", lambda url, name, timeout=0, headers=None, spaces=None: judge)
    out = tmp_path / "judged.json"
    code = main([
        "run", "--model", "candidate", "--api-url", "http://127.0.0.1:9/v1",
        "--judge-model", "judge", "--judge-api-url", "http://127.0.0.1:9/v1",
        "--suite", "filing_text", "--case", "ft-001", "--out", str(out),
    ])
    assert code == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["meta"]["judge_model"] == "judge"
    table = compare_documents([doc])
    assert "| candidate | filing_text | 1 | 100.0% | 0.900 | 100.0% | 0.940 |" in table
    assert "Judge: judge" in capsys.readouterr().out
