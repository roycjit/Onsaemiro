# SPDX-License-Identifier: Apache-2.0
"""Deterministic scoring for the golden suites.

No judge model is used. Labels contain synonym groups: each group is a list of
alternatives and every group must match (AND of ORs). Matching normalises case
and whitespace and uses word-boundary phrase matching.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import ValidationError

from companion.ask import split_sentences
from companion.models import Answer, Filing

from .schema import AskCase, AskScenario, FilingCase, PhotoCase


def norm(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    return re.sub(r"\s+", " ", value).strip()


def phrase_in(phrase: str, text_norm: str) -> bool:
    needle = norm(phrase)
    if not needle or not text_norm:
        return False
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", text_norm) is not None


def group_ratio(groups: list[list[str]], text: str) -> float:
    if not groups:
        return 1.0
    text_norm = norm(text)
    hits = sum(1 for group in groups if any(phrase_in(alias, text_norm) for alias in group))
    return hits / len(groups)


def group_hits(groups: list[list[str]], text: str) -> int:
    if not groups:
        return 0
    text_norm = norm(text)
    return sum(1 for group in groups if any(phrase_in(alias, text_norm) for alias in group))


def group_ratio_in_tags(groups: list[list[str]], items: list[str]) -> float:
    if not groups:
        return 1.0
    text = norm(" ".join(items))
    hits = sum(1 for group in groups if any(phrase_in(alias, text) for alias in group))
    return hits / len(groups)


def _weighted(parts: dict[str, tuple[float, float]]) -> float:
    """parts maps name -> (score, weight). Weights are normalised over present parts."""
    total_weight = sum(weight for _, weight in parts.values())
    if total_weight <= 0:
        return 0.0
    return sum(score * weight for score, weight in parts.values()) / total_weight


def _schema_failure(errors: list[str]) -> dict:
    return {
        "score": 0.0,
        "passed": False,
        "schema_ok": False,
        "metrics": {"schema_ok": False},
        "errors": errors,
    }


def _validate_filing(raw: Any, space_ids: list[str], error: str | None) -> tuple[Filing | None, list[str]]:
    if error:
        return None, [error]
    if raw is None:
        return None, ["model returned no filing"]
    try:
        filing = Filing.model_validate(raw)
    except ValidationError as e:
        first = e.errors()[0]
        loc = ".".join(str(p) for p in first.get("loc", ()))
        return None, [f"filing output does not match the schema at {loc}: {first.get('msg')}"]
    unknown = sorted({item.space for item in filing.items} - set(space_ids))
    if unknown:
        return None, [f"filing output names unknown Spaces: {', '.join(unknown)}"]
    return filing, []


def score_filing_text(raw: Any, case: FilingCase, space_ids: list[str], *, error: str | None = None) -> dict:
    filing, errors = _validate_filing(raw, space_ids, error)
    if filing is None:
        return _schema_failure(errors)

    predicted = filing.items
    expected = case.expected_items
    top_language_ok = norm(filing.language) == norm(case.language)

    if not expected:
        extras = len(predicted)
        recall = 1.0
        precision = 1.0 if extras == 0 else 0.0
        f1 = 1.0 if extras == 0 else 0.0
        score = _weighted({
            "item_f1": (f1, 0.80),
            "top_language": (1.0 if top_language_ok else 0.0, 0.20),
        })
        passed = top_language_ok and extras == 0
        metrics = {
            "schema_ok": True,
            "items_expected": 0,
            "items_predicted": len(predicted),
            "item_precision": precision,
            "item_recall": recall,
            "item_f1": f1,
            "top_language_ok": top_language_ok,
            "top_language_predicted": filing.language,
            "extras": extras,
            "field_applicable": False,
            "tags_applicable": False,
        }
        return {"score": round(score, 6), "passed": passed, "schema_ok": True, "metrics": metrics, "errors": []}

    # Soft assignment: highest alias-group coverage first, each predicted item used once.
    pairs: list[tuple[float, int, int]] = []
    for i, exp in enumerate(expected):
        for j, pred in enumerate(predicted):
            ratio = group_ratio(exp.must_include_any, pred.text)
            if ratio > 0:
                pairs.append((ratio, i, j))
    pairs.sort(key=lambda p: (-p[0], p[1], p[2]))
    assigned: dict[int, int] = {}
    used_pred: set[int] = set()
    ratios: dict[int, float] = {}
    for ratio, i, j in pairs:
        if i in assigned or j in used_pred:
            continue
        assigned[i] = j
        used_pred.add(j)
        ratios[i] = ratio

    matched_ratio = sum(ratios.values())
    if not predicted:
        precision = 0.0
    else:
        precision = matched_ratio / len(predicted)
    recall = matched_ratio / len(expected)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    extras = len(predicted) - len(assigned)

    kind_scores: list[float] = []
    type_scores: list[float] = []
    space_scores: list[float] = []
    language_scores: list[float] = []
    tag_scores: list[float] = []
    tag_applicable = False

    for i, exp in enumerate(expected):
        j = assigned.get(i)
        if j is None:
            kind_scores.append(0.0)
            type_scores.append(0.0)
            space_scores.append(0.0)
            language_scores.append(0.0)
            if exp.importance_accept or exp.people_any or exp.things_any:
                tag_applicable = True
                tag_scores.append(0.0)
            continue
        pred = predicted[j]
        kind_ok = pred.kind == exp.kind
        if exp.kind == "todo":
            type_ok = pred.type is None
        else:
            type_ok = pred.type in (exp.type_accept or [])
        space_ok = pred.space in exp.space_accept
        effective_language = pred.language or filing.language
        language_ok = norm(effective_language) == norm(exp.language)
        kind_scores.append(1.0 if kind_ok else 0.0)
        type_scores.append(1.0 if type_ok else 0.0)
        space_scores.append(1.0 if space_ok else 0.0)
        language_scores.append(1.0 if language_ok else 0.0)

        checks: list[float] = []
        if exp.importance_accept:
            checks.append(1.0 if pred.importance in exp.importance_accept else 0.0)
        if exp.people_any:
            checks.append(group_ratio_in_tags(exp.people_any, pred.people))
        if exp.things_any:
            checks.append(group_ratio_in_tags(exp.things_any, pred.things))
        if checks:
            tag_applicable = True
            tag_scores.append(sum(checks) / len(checks))

    kind_accuracy = sum(kind_scores) / len(kind_scores)
    type_accuracy = sum(type_scores) / len(type_scores)
    space_accuracy = sum(space_scores) / len(space_scores)
    language_accuracy = sum(language_scores) / len(language_scores)
    tags_score = sum(tag_scores) / len(tag_scores) if tag_scores else None

    parts: dict[str, tuple[float, float]] = {
        "item_f1": (f1, 0.40),
        "space": (space_accuracy, 0.20),
        "kind": (kind_accuracy, 0.10),
        "type": (type_accuracy, 0.10),
        "language": (language_accuracy, 0.10),
        "top_language": (1.0 if top_language_ok else 0.0, 0.05),
    }
    if tag_applicable and tags_score is not None:
        parts["tags"] = (tags_score, 0.05)
    score = _weighted(parts)

    passed = (
        top_language_ok
        and abs(f1 - 1.0) < 1e-9
        and abs(kind_accuracy - 1.0) < 1e-9
        and abs(type_accuracy - 1.0) < 1e-9
        and abs(space_accuracy - 1.0) < 1e-9
        and abs(language_accuracy - 1.0) < 1e-9
    )
    metrics = {
        "schema_ok": True,
        "items_expected": len(expected),
        "items_predicted": len(predicted),
        "matched_items": len(assigned),
        "extras": extras,
        "item_precision": round(precision, 6),
        "item_recall": round(recall, 6),
        "item_f1": round(f1, 6),
        "kind_accuracy": round(kind_accuracy, 6),
        "type_accuracy": round(type_accuracy, 6),
        "space_accuracy": round(space_accuracy, 6),
        "language_accuracy": round(language_accuracy, 6),
        "top_language_ok": top_language_ok,
        "top_language_predicted": filing.language,
        "field_applicable": True,
        "tags_applicable": tag_applicable,
        "tags_score": round(tags_score, 6) if tags_score is not None else None,
    }
    return {"score": round(score, 6), "passed": passed, "schema_ok": True, "metrics": metrics, "errors": []}


def score_filing_photo(raw: Any, case: PhotoCase, space_ids: list[str], *, error: str | None = None) -> dict:
    filing, errors = _validate_filing(raw, space_ids, error)
    if filing is None:
        return _schema_failure(errors)

    items = filing.items
    count = len(items)

    # Key-point coverage: each point is best matched by a single predicted item.
    point_ratios: list[float] = []
    for point in case.key_points:
        best = max((group_ratio(point.must_include_any, item.text) for item in items), default=0.0)
        point_ratios.append(best)
    key_point_coverage = sum(point_ratios) / len(point_ratios) if point_ratios else 1.0

    if count:
        space_ratio = sum(1 for item in items if item.space in case.space_accept) / count
        item_language_ratio = sum(
            1 for item in items if norm(item.language or filing.language) == norm(case.language)
        ) / count
    else:
        space_ratio = 0.0
        item_language_ratio = 0.0
    top_language_ok = norm(filing.language) == norm(case.language)
    language_ratio = (item_language_ratio + (1.0 if top_language_ok else 0.0)) / 2
    language_ok = item_language_ratio == 1.0 and top_language_ok and count > 0

    summary_coverage = group_ratio(case.summary_include_any, filing.summary or "")
    count_ok = case.min_items <= count <= case.max_items

    note_ok = True
    note_hits: list[str] = []
    if case.forbidden_item_any:
        item_text = norm(" ".join(item.text for item in items))
        for phrase in case.forbidden_item_any:
            if phrase_in(phrase, item_text):
                note_ok = False
                note_hits.append(phrase)
    forbidden_todo = False
    if case.note:
        note_text = norm(case.note)
        if note_text:
            for item in items:
                if item.kind == "todo" and phrase_in(note_text, norm(item.text)):
                    forbidden_todo = True
    note_ok = note_ok and not forbidden_todo

    space_ok = space_ratio == 1.0 and count > 0
    summary_ok = summary_coverage == 1.0
    score = _weighted({
        "key_points": (key_point_coverage, 0.45),
        "space": (space_ratio, 0.15),
        "language": (language_ratio, 0.10),
        "summary": (summary_coverage, 0.15),
        "item_count": (1.0 if count_ok else 0.0, 0.05),
        "note": (1.0 if note_ok else 0.0, 0.10),
    })
    passed = space_ok and language_ok and summary_ok and count_ok and note_ok and abs(key_point_coverage - 1.0) < 1e-9
    metrics = {
        "schema_ok": True,
        "items_predicted": count,
        "item_count_ok": count_ok,
        "key_point_coverage": round(key_point_coverage, 6),
        "key_point_ratios": [round(r, 6) for r in point_ratios],
        "space_ratio": round(space_ratio, 6),
        "space_ok": space_ok,
        "item_language_ratio": round(item_language_ratio, 6),
        "top_language_ok": top_language_ok,
        "language_ok": language_ok,
        "summary_coverage": round(summary_coverage, 6),
        "summary_ok": summary_ok,
        "summary_predicted": filing.summary,
        "note_ok": note_ok,
        "note_hits": note_hits,
        "forbidden_todo": forbidden_todo,
    }
    return {"score": round(score, 6), "passed": passed, "schema_ok": True, "metrics": metrics, "errors": []}


def score_ask(raw: Any, case: AskCase, scenario: AskScenario, *, error: str | None = None) -> dict:
    if error:
        return _schema_failure([error])
    if raw is None:
        return _schema_failure(["model returned no answer"])
    try:
        answer = Answer.model_validate(raw)
    except ValidationError as e:
        first = e.errors()[0]
        loc = ".".join(str(p) for p in first.get("loc", ()))
        return _schema_failure([f"answer does not match the schema at {loc}: {first.get('msg')}"])
    return score_answer(answer, case, scenario)


def score_answer(answer: Answer, case: AskCase, scenario: AskScenario) -> dict:
    exp = case.expect
    text = answer.answer
    language_ok = norm(answer.language) == norm(exp.language)
    content_coverage = group_ratio(exp.must_include_any, text)

    forbidden_hits = [group for group in exp.must_not_include_any if group_hits([group], text) > 0]
    no_forbidden = 1.0 if not forbidden_hits else 0.0

    cited = list(dict.fromkeys(answer.memory_ids))
    allowed = set(exp.allowed_cite)
    allowed_cited = [cid for cid in cited if cid in allowed]
    unknown_cited = [cid for cid in cited if cid not in allowed]

    must_groups = exp.must_cite_any
    if cited:
        citation_precision = len(allowed_cited) / len(cited)
    else:
        citation_precision = 1.0 if not must_groups else 0.0
    if must_groups:
        citation_hits = sum(1 for group in must_groups if any(mid in cited for mid in group))
        citation_recall = citation_hits / len(must_groups)
    else:
        citation_recall = 1.0

    sentence_count = len(split_sentences(text))
    conciseness_ok = sentence_count <= exp.max_sentences
    if exp.max_chars is not None and len(text) > exp.max_chars:
        conciseness_ok = False

    score = _weighted({
        "content": (content_coverage, 0.35),
        "citation_recall": (citation_recall, 0.20),
        "citation_precision": (citation_precision, 0.15),
        "language": (1.0 if language_ok else 0.0, 0.10),
        "conciseness": (1.0 if conciseness_ok else 0.0, 0.10),
        "no_forbidden": (no_forbidden, 0.10),
    })
    passed = (
        language_ok
        and abs(content_coverage - 1.0) < 1e-9
        and abs(citation_recall - 1.0) < 1e-9
        and abs(citation_precision - 1.0) < 1e-9
        and not unknown_cited
        and conciseness_ok
        and not forbidden_hits
    )
    metrics = {
        "schema_ok": True,
        "language_ok": language_ok,
        "language_predicted": answer.language,
        "content_coverage": round(content_coverage, 6),
        "citation_recall": round(citation_recall, 6),
        "citation_precision": round(citation_precision, 6),
        "cited_allowed": allowed_cited,
        "cited_disallowed": unknown_cited,
        "forbidden_violations": len(forbidden_hits),
        "sentence_count": sentence_count,
        "conciseness_ok": conciseness_ok,
        "answerable": exp.answerable,
    }
    return {"score": round(score, 6), "passed": passed, "schema_ok": True, "metrics": metrics, "errors": []}


def summarise(results: list[dict]) -> dict:
    n = len(results)
    if n == 0:
        return {
            "cases": 0,
            "strict_pass_rate": 0.0,
            "mean_score": 0.0,
            "contract_pass_rate": 0.0,
            "contract_mean_score": 0.0,
            "judge_mean_score": None,
            "judge_errors": 0,
            "mean_latency_ms": 0.0,
            "schema_failure_rate": 0.0,
            "errors": 0,
        }
    judged = [r["judge"] for r in results if isinstance(r.get("judge"), dict)]
    judge_scores = [
        float(j["score"]) for j in judged
        if "score" in j and "error" not in j and not j.get("skipped")
    ]
    return {
        "cases": n,
        "strict_pass_rate": round(sum(1 for r in results if r["passed"]) / n, 6),
        "mean_score": round(sum(r["score"] for r in results) / n, 6),
        "contract_pass_rate": round(
            sum(1 for r in results if r.get("contract_passed", r["passed"])) / n, 6
        ),
        "contract_mean_score": round(
            sum(r.get("contract_score", r["score"]) for r in results) / n, 6
        ),
        "judge_mean_score": round(sum(judge_scores) / len(judge_scores), 6) if judge_scores else None,
        "judge_errors": sum(1 for j in judged if "error" in j),
        "mean_latency_ms": round(sum(r.get("latency_ms", 0.0) for r in results) / n, 1),
        "schema_failure_rate": round(
            sum(1 for r in results if not r.get("metrics", {}).get("schema_ok", False)) / n, 6
        ),
        "errors": sum(1 for r in results if r.get("error")),
    }


def summarise_slices(results: list[dict]) -> dict:
    slices: dict[str, list[dict]] = {}
    for result in results:
        for slice_name in result.get("slices", []):
            slices.setdefault(slice_name, []).append(result)
    return {
        name: {
            "cases": len(items),
            "strict_pass_rate": round(sum(1 for r in items if r["passed"]) / len(items), 6),
            "mean_score": round(sum(r["score"] for r in items) / len(items), 6),
        }
        for name, items in sorted(slices.items())
    }
