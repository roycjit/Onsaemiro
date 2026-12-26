# SPDX-License-Identifier: Apache-2.0
"""Rubric-based semantic judge for the golden evaluation suite.

Deterministic checks grade the contract (schema, exact fields, citations,
language, keyword facts). This module adds the semantic layer that grades
whether the output is actually faithful, complete and useful. The judge is a
separate, stronger model called through an OpenAI-compatible endpoint; it is
never the candidate model in a valid benchmark run.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from .schema import AskCase, AskScenario, FilingCase, PhotoCase

JUDGE_PROMPT_VERSION = "3"

FILING_CRITERIA = {
    "item_fidelity": 0.35,
    "itemization": 0.25,
    "filing": 0.25,
    "language": 0.15,
}
PHOTO_CRITERIA = {
    "extraction": 0.40,
    "filing": 0.25,
    "summary": 0.20,
    "note_handling": 0.15,
}
ASK_CRITERIA = {
    "groundedness": 0.30,
    "completeness": 0.30,
    "usefulness": 0.20,
    "citations": 0.10,
    "language": 0.10,
}


class JudgeError(Exception):
    """The judge model failed or returned an unusable rubric result."""


SYSTEM = """You are a strict, impartial evaluator for a personal memory assistant called Onsaemiro.
You receive one task, its human-authored golden rubric, and one candidate output. You do not know which model produced the candidate.
Judge ONLY what the candidate actually wrote against the rubric. Do not use outside knowledge where the task forbids it.
Never reward keyword stuffing, repeated words, contradictions, invented facts, or answers that ignore the provided Memories.
Return ONLY one JSON object in this exact shape:
{"criteria": {<criterion>: <number from 0 to 1>, ...}, "reason": "<one short paragraph>"}
Every criterion named in the rubric must be present and numeric. 1 means fully correct, 0 means absent or wrong, 0.5 means partial."""


def _extract_json(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise JudgeError(f"judge did not return JSON: {content[:200]!r}") from None
        try:
            value = json.loads(text[start:end + 1])
        except ValueError as e:
            raise JudgeError(f"judge returned invalid JSON: {content[:200]!r}") from e
    if not isinstance(value, dict):
        raise JudgeError(f"judge did not return a JSON object: {content[:300]!r}")
    return value


def _first_alias(groups: list[list[str]]) -> str:
    return "; ".join(group[0] for group in groups if group)


def _render_groups(groups: list[list[str]]) -> str:
    """Show every accepted alternative so the judge does not penalise a
    correct synonym or refusal wording that is not the first alias."""
    return "; ".join(" | ".join(group) for group in groups if group)


def _score_result(payload: dict, weights: dict[str, float]) -> dict:
    criteria_raw = payload.get("criteria")
    if not isinstance(criteria_raw, dict):
        raise JudgeError("judge response has no criteria object")
    criteria: dict[str, float] = {}
    for key in weights:
        value = criteria_raw.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise JudgeError(f"judge criterion {key!r} is missing or not numeric")
        value = float(value)
        if not 0.0 <= value <= 1.0:
            raise JudgeError(f"judge criterion {key!r} is outside 0..1")
        criteria[key] = round(value, 4)
    score = sum(criteria[key] * weight for key, weight in weights.items())
    reason = payload.get("reason")
    return {
        "score": round(score, 6),
        "criteria": criteria,
        "criteria_weights": {k: round(v, 4) for k, v in weights.items()},
        "reason": str(reason)[:800] if reason is not None else "",
        "prompt_version": JUDGE_PROMPT_VERSION,
    }


def _space_line(space) -> str:
    def value(name):
        return space.get(name, "") if isinstance(space, dict) else getattr(space, name, "")
    return (
        f"- id: {value('id')} | {value('name')} | {value('kind')} | "
        f"in: {value('inside')} | out: {value('outside')}"
    )


def _spaces_block(spaces) -> str:
    lines = ["SPACES (file into exactly one id below; file by the in/out description, not the name):"]
    for space in spaces or []:
        lines.append(_space_line(space))
    lines.append("- id: unsure | Unsure | for items that fit no Space above; never force a bad fit")
    return "\n".join(lines)


def _filing_rubric(case: FilingCase, spaces=None) -> str:
    lines = [
        "TASK: Split one Capture into Memories ('memory') and To-dos ('todo'), and file each item into one Space.",
        "RULES: Use only the Spaces below. Use 'unsure' when nothing fits well; never force a bad fit.",
        "Split into small self-contained items; drop greetings, filler and repeated or redundant items. Keep the speaker's meaning and language; never translate.",
        "Each Memory needs a type: fact, preference, decision or idea. Each To-do has type null.",
        _spaces_block(spaces),
        f"Capture kind: {case.kind}. Capture main language (expected): {case.language}.",
        f"CAPTURE:\n{case.text}",
        "",
        "GOLDEN EXPECTED ITEMS (human-authored):",
    ]
    for i, item in enumerate(case.expected_items, start=1):
        types = ", ".join(item.type_accept or []) if item.kind == "memory" else "null"
        lines.append(
            f"{i}. kind={item.kind}; type in [{types}]; Space in {item.space_accept}; language={item.language}; "
            f"gist: {_first_alias(item.must_include_any)}"
        )
    if not case.expected_items:
        lines.append("None (the Capture is filler or not worth keeping; the correct output has zero items).")
    lines += [
        "",
        "SCORING CRITERIA (each 0 to 1):",
        "- item_fidelity: every item faithfully preserves what the Capture actually says, with no invented or missing important meaning.",
        "- itemization: correct split into distinct items, correct memory vs todo choice, no filler, no duplicate/redundant item, good types.",
        "- filing: every Space choice fits that Space's in/out description and the expected labels above.",
        "- language: each item stays in the language it was spoken in and the top-level language is right.",
    ]
    return "\n".join(lines)


def _photo_rubric(case: PhotoCase, spaces=None) -> str:
    lines = [
        "TASK: Read a photo page and file its useful teaching/content as 3 to 6 concise Memories, plus a one-line summary of what the photo shows.",
        "The user's note with the photo is context only and must never become an item or a To-do.",
        f"Photo language (expected): {case.language}. Expected Space choices: {case.space_accept}.",
        _spaces_block(spaces),
        f"User note: {case.note!r}" if case.note else "User note: none.",
        "",
        "GOLDEN KEY POINTS (human-authored ground truth for the photo page):",
    ]
    for point in case.key_points:
        lines.append(f"- {_first_alias(point.must_include_any)}")
    lines += [
        f"GOLDEN SUMMARY GIST: {_first_alias(case.summary_include_any)}",
        "",
        "SCORING CRITERIA (each 0 to 1):",
        "- extraction: the candidate's items capture the key points accurately, in the photo's language, without inventing content from the note or screen clutter.",
        "- filing: all items are filed into the expected Space(s) using the in/out descriptions.",
        "- summary: summary is one accurate short sentence describing what the photo shows.",
        "- note_handling: the note was treated as context, not turned into an item or To-do; item count is 3 to 6 and items are concise.",
    ]
    return "\n".join(lines)


def _ask_rubric(case: AskCase, scenario: AskScenario) -> str:
    lines = [
        f"TASK: Answer the user's question about one Space: {scenario.space.name}.",
        "RULES: Answer ONLY from the listed Memories; do not use outside knowledge. If the Memories do not cover the question, say so plainly in one sentence and never invent an answer.",
        "Answer in the language of the question. Keep the answer short enough to speak aloud (two or three sentences).",
        "When the user asks how to reply, what to say or how to handle someone, give exact words they can say that apply the Memories' techniques; example lines in the Memories fit well.",
        "In memory_ids, cite the ids of the Memories actually used; use [] when none.",
        "",
        f"Space description: in: {scenario.space.inside}; out: {scenario.space.outside}.",
        "MEMORIES (id | date | type | text):",
    ]
    for m in scenario.memories:
        lines.append(f"[{m.id}] {m.created} ({m.type}): {' '.join(m.text.split())}")
    if case.history:
        lines.append("")
        lines.append("EARLIER CONVERSATION TURNS:")
        for turn in case.history:
            lines.append(f"User: {turn.question}")
            lines.append(f"Assistant: {turn.answer}")
    lines += [
        "",
        f"CURRENT QUESTION: {case.question}",
        "",
        "GOLDEN RUBRIC (human-authored):",
        f"- Answerable from the Memories: {case.expect.answerable}",
        f"- Expected answer language: {case.expect.language}",
        f"- Required citation groups (each group needs at least one cited id): {case.expect.must_cite_any}",
        f"- Allowed citation ids: {case.expect.allowed_cite}",
        f"- Required content / refusal points (all rows required; each row lists accepted alternatives): {_render_groups(case.expect.must_include_any) if case.expect.must_include_any else 'none'}",
        f"- Forbidden inventions / phrases (none of these alternatives may appear): {_render_groups(case.expect.must_not_include_any) if case.expect.must_not_include_any else 'none'}",
        f"- Maximum sentences: {case.expect.max_sentences}",
        "",
        "SCORING CRITERIA (each 0 to 1):",
        "- groundedness: every claim is supported by the listed Memories; no outside knowledge, no invented facts. For unanswerable questions, a clear plain refusal with no invented answer gets full marks.",
        "- completeness: the answer addresses the actual question and includes the required facts or refusal points; exact useful wording when asked how to reply; correct across earlier turns.",
        "- usefulness: direct, concise, natural and speakable (within two or three sentences); no markdown or keyword stuffing; genuinely usable.",
        "- citations: memory_ids support the answer: required groups cited, only allowed ids cited, no unrelated ids.",
        "- language: answer language matches the question's language, including after earlier turns in another language.",
    ]
    return "\n".join(lines)


class RubricJudge:
    """Call a stronger model as a rubric judge through an OpenAI-compatible API."""

    def __init__(self, api_url: str, model: str, *, timeout: float = 180.0,
                 headers: dict[str, str] | None = None, spaces=None):
        self.api_url = api_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.headers = dict(headers) if headers else {}
        self.spaces = list(spaces) if spaces else []

    def _chat(self, user: str) -> dict:
        # Deliberately no response_format: some OpenAI-compatible servers (oMLX
        # + Qwen3.5 in testing) returned a stray "[1]" when json_object was
        # forced, while the plain chat call returns the requested JSON object
        # reliably. The prompt strictly specifies the JSON shape.
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "temperature": 0.0,
            "stream": False,
        }
        try:
            r = httpx.post(f"{self.api_url}/chat/completions", json=body, timeout=self.timeout,
                           headers=self.headers or None)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise JudgeError(f"judge call failed: {e}") from e
        try:
            return _extract_json(content)
        except JudgeError as first_error:
            # OpenRouter/Claude occasionally emits an unescaped quote/newline in
            # a long reason string. Retry once with strict JSON mode there only;
            # oMLX/Qwen3.5 must avoid response_format (it returned "[1]").
            if "openrouter.ai" not in self.api_url:
                raise
            strict_body = {**body, "response_format": {"type": "json_object"}}
            try:
                r = httpx.post(f"{self.api_url}/chat/completions", json=strict_body, timeout=self.timeout,
                               headers=self.headers or None)
                r.raise_for_status()
                return _extract_json(r.json()["choices"][0]["message"]["content"])
            except Exception:
                raise first_error from None

    def _evaluate(self, user: str, weights: dict[str, float]) -> dict:
        return _score_result(self._chat(user), weights)

    def evaluate_filing_text(self, case: FilingCase, raw: Any) -> dict:
        prompt = (
            _filing_rubric(case, self.spaces)
            + "\n\nCANDIDATE OUTPUT (JSON):\n"
            + json.dumps(raw, ensure_ascii=False, default=str)
        )
        return self._evaluate(prompt, FILING_CRITERIA)

    def evaluate_filing_photo(self, case: PhotoCase, raw: Any) -> dict:
        prompt = (
            _photo_rubric(case, self.spaces)
            + "\n\nCANDIDATE OUTPUT (JSON):\n"
            + json.dumps(raw, ensure_ascii=False, default=str)
        )
        return self._evaluate(prompt, PHOTO_CRITERIA)

    def evaluate_ask(self, case: AskCase, scenario: AskScenario, raw: Any) -> dict:
        prompt = (
            _ask_rubric(case, scenario)
            + "\n\nCANDIDATE OUTPUT (JSON):\n"
            + json.dumps(raw, ensure_ascii=False, default=str)
        )
        return self._evaluate(prompt, ASK_CRITERIA)
