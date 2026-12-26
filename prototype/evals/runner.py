# SPDX-License-Identifier: Apache-2.0
"""Run the golden suites against any Onsaemiro LanguageModel adapter."""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

from onsaemiro.adapters import LanguageModel
from onsaemiro.ask import polish_answer
from onsaemiro.filing import classify_route, segment
from onsaemiro.filing_guard import guard_filing
from onsaemiro.models import ANSWER_SCHEMA, Answer, Filing, filing_schema, segmentation_schema

from .datasets import GoldenDataset, ask_input, filing_messages, scenario_memories
from .judge import RubricJudge
from .scoring import (
    score_ask,
    score_filing_photo,
    score_filing_text,
    summarise,
    summarise_slices,
)

SUITES = ("filing_text", "filing_photo", "ask_grounded")


def _timed(fn, retries: int = 0, retry_delay: float = 0.0):
    """Call fn, retrying transient model/network failures. One bad case must
    not stop the run; the final error is returned for the result record."""
    start = time.perf_counter()
    attempts = max(0, int(retries)) + 1
    value = None
    error = None
    for attempt in range(1, attempts + 1):
        try:
            value = fn()
            error = None
            break
        except Exception as e:  # noqa: BLE001 - recorded per case
            value = None
            error = f"{type(e).__name__}: {e}"
            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay * attempt)
    return value, error, round((time.perf_counter() - start) * 1000, 1), attempt


def _run_filing_text(llm: LanguageModel, case, golden: GoldenDataset, today: str,
                     retries: int = 0, retry_delay: float = 0.0, filing_guard: bool = False,
                     staged: bool = False) -> dict:
    if staged:
        user = f"Captured at {case.captured_at} ({case.kind}):\n\n{case.text.strip()}"

        def _staged() -> dict:
            segments = segment(llm, user, segmentation_schema())
            filing = classify_route(llm, segments, golden.spaces, filing_schema(golden.space_ids),
                                    case.today or today)
            if filing_guard:
                filing = guard_filing(llm, filing, case.text, golden.space_ids)
            return filing.model_dump()

        raw, error, latency, attempts = _timed(_staged, retries, retry_delay)
    else:
        system, user = filing_messages(case, golden.spaces, today=case.today or today)
        schema = filing_schema(golden.space_ids)
        raw, error, latency, attempts = _timed(lambda: llm.file(system, user, schema), retries, retry_delay)
        if filing_guard and error is None and raw is not None:
            guard_start = time.perf_counter()
            try:
                first = Filing.model_validate(raw)
                unknown = {item.space for item in first.items} - set(golden.space_ids)
                if not unknown:
                    raw = guard_filing(llm, first, case.text, golden.space_ids).model_dump()
            except Exception:
                pass
            latency = round(latency + (time.perf_counter() - guard_start) * 1000, 1)
    scored = score_filing_text(raw, case, golden.space_ids, error=error)
    return {
        "id": case.id,
        "suite": "filing_text",
        "slices": case.slices,
        "score": scored["score"],
        "passed": scored["passed"],
        "metrics": scored["metrics"],
        "errors": scored["errors"],
        "raw": raw,
        "error": error,
        "latency_ms": latency,
        "attempts": attempts,
    }


def _run_filing_photo(llm: LanguageModel, case, golden: GoldenDataset, today: str,
                      retries: int = 0, retry_delay: float = 0.0) -> dict:
    system, user = filing_messages(case, golden.spaces, today=case.today or today, photo=True)
    schema = filing_schema(golden.space_ids, require_summary=True)
    image_path = golden.directory / case.image
    image = image_path.read_bytes()
    filename = image_path.name
    raw, error, latency, attempts = _timed(
        lambda: llm.file_image(system, user, image, filename, schema), retries, retry_delay
    )
    scored = score_filing_photo(raw, case, golden.space_ids, error=error)
    return {
        "id": case.id,
        "suite": "filing_photo",
        "slices": case.slices,
        "score": scored["score"],
        "passed": scored["passed"],
        "metrics": scored["metrics"],
        "errors": scored["errors"],
        "raw": raw,
        "error": error,
        "latency_ms": latency,
        "attempts": attempts,
    }


def _run_ask(llm: LanguageModel, case, golden: GoldenDataset, today: str,
             retries: int = 0, retry_delay: float = 0.0) -> dict:
    scenario = golden.ask_scenarios[case.scenario]
    prefix, history, question = ask_input(case, scenario)
    raw, error, latency, attempts = _timed(
        lambda: llm.answer(prefix, history, question, ANSWER_SCHEMA), retries, retry_delay
    )
    if error is None and raw is not None:
        try:
            polished = polish_answer(Answer.model_validate(raw), question, scenario_memories(scenario))
            raw = polished.model_dump()
        except Exception:
            pass
    scored = score_ask(raw, case, scenario, error=error)
    return {
        "id": case.id,
        "suite": "ask_grounded",
        "slices": case.slices,
        "score": scored["score"],
        "passed": scored["passed"],
        "metrics": scored["metrics"],
        "errors": scored["errors"],
        "raw": raw,
        "error": error,
        "latency_ms": latency,
        "attempts": attempts,
    }


def _canonical_raw(result: dict):
    """Give the judge the same normalised object Onsaemiro stores/validates:
    e.g. a To-do's type is forced to null by FiledItem, even if the model wrote
    a non-null type in its raw JSON."""
    raw = result.get("raw")
    try:
        if result.get("suite") in ("filing_text", "filing_photo"):
            return Filing.model_validate(raw).model_dump()
        if result.get("suite") == "ask_grounded":
            return Answer.model_validate(raw).model_dump()
    except Exception:  # schema-invalid output is handled by the contract gate
        pass
    return raw


def _apply_judge(result: dict, evaluate, threshold: float, retries: int = 0, retry_delay: float = 0.0) -> None:
    """Add the semantic judge layer; contract checks still gate the result."""
    result["contract_score"] = result["score"]
    result["contract_passed"] = result["passed"]
    if not result.get("metrics", {}).get("schema_ok", False):
        result["judge"] = {
            "score": 0.0,
            "criteria": {},
            "reason": "skipped: schema failure",
            "skipped": True,
        }
        result["score"] = 0.0
        result["passed"] = False
        return
    judged = None
    judge_error = None
    attempts = max(0, int(retries)) + 1
    judge_payload = _canonical_raw(result)
    for attempt in range(1, attempts + 1):
        try:
            judged = evaluate(judge_payload)
            judge_error = None
            break
        except Exception as e:  # judge infrastructure failure must be visible, never silently pass
            judged = None
            judge_error = f"{type(e).__name__}: {e}"
            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay * attempt)
    if judged is None:
        result["judge"] = {"error": judge_error, "attempts": attempts}
        result["score"] = 0.0
        result["passed"] = False
        result["errors"].append(f"judge error: {judge_error}")
        return
    judged["attempts"] = attempt
    result["judge"] = judged
    judge_score = float(judged["score"])
    result["score"] = round(0.4 * result["contract_score"] + 0.6 * judge_score, 6)
    result["passed"] = bool(result["contract_passed"] and judge_score >= threshold)
    result["metrics"]["judge_score"] = judge_score
    result["metrics"]["contract_score"] = result["contract_score"]


def run_all(
    llm: LanguageModel,
    golden: GoldenDataset,
    *,
    suites: list[str] | tuple[str, ...] | None = None,
    today: str | None = None,
    note: str = "",
    case_ids: list[str] | None = None,
    judge: RubricJudge | None = None,
    judge_threshold: float = 0.75,
    retries: int = 0,
    retry_delay: float = 0.0,
    on_case=None,
    meta_extra: dict[str, Any] | None = None,
    filing_guard: bool = False,
    staged: bool = False,
) -> dict[str, Any]:
    chosen = list(suites or SUITES)
    unknown = sorted(set(chosen) - set(SUITES))
    if unknown:
        raise ValueError(f"unknown suite(s): {', '.join(unknown)}")
    day = today or golden.today
    wanted = set(case_ids) if case_ids else None
    started_at = dt.datetime.now(dt.timezone.utc)
    started = time.perf_counter()
    rendered: dict[str, Any] = {}

    def build_doc() -> dict[str, Any]:
        meta = {
            "suite_version": golden.version,
            "today": day,
            "suites": chosen,
            "started_at": started_at.isoformat(),
            "duration_s": round(time.perf_counter() - started, 3),
            "note": note,
        }
        if meta_extra:
            meta.update(meta_extra)
        return {"meta": meta, "suites": rendered}

    for suite in chosen:
        cases = [c for c in golden.cases(suite) if wanted is None or c.id in wanted]
        results: list[dict] = []
        rendered[suite] = {"summary": summarise(results), "slices": {}, "cases": results}
        for case in cases:
            if suite == "filing_text":
                result = _run_filing_text(llm, case, golden, day, retries, retry_delay, filing_guard, staged)
                evaluate = (lambda raw, c=case: judge.evaluate_filing_text(c, raw)) if judge else None
            elif suite == "filing_photo":
                result = _run_filing_photo(llm, case, golden, day, retries, retry_delay)
                evaluate = (lambda raw, c=case: judge.evaluate_filing_photo(c, raw)) if judge else None
            else:
                result = _run_ask(llm, case, golden, day, retries, retry_delay)
                scenario = golden.ask_scenarios[case.scenario]
                evaluate = (
                    (lambda raw, c=case, s=scenario: judge.evaluate_ask(c, s, raw)) if judge else None
                )
            result["contract_score"] = result["score"]
            result["contract_passed"] = result["passed"]
            if judge is not None and evaluate is not None:
                _apply_judge(result, evaluate, judge_threshold, retries, retry_delay)
            results.append(result)
            rendered[suite] = {
                "summary": summarise(results),
                "slices": summarise_slices(results),
                "cases": results,
            }
            if on_case is not None:
                on_case(suite, result, build_doc())

    return build_doc()
