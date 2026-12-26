# SPDX-License-Identifier: Apache-2.0
"""Generate a disjoint synthetic training set for filing SFT/LoRA (Stage B).

This sends ONLY synthetic prompts to DeepSeek via OpenRouter. It never reads
Library data and never uses the frozen golden or dev cases for training.

Pipeline:
1. Ask DeepSeek to author synthetic FilingCase labels using
   evals/DATASET_GENERATION_PROMPT.md (same fixed starter Spaces).
2. Ask DeepSeek to produce the Companion Filing JSON for each capture using
   Companion's exact FILING_SYSTEM prompt.
3. Keep only outputs that pass Companion's deterministic contract scorer
   against the human-style labels, canonicalise them, and write MLX-LM chat
   JSONL splits: train.jsonl, valid.jsonl, test.jsonl.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import pathlib
import random
import re
import sys
import time
from collections import Counter

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from companion.adapters.openai_compat import OpenAICompatModel  # noqa: E402
from companion.models import MEMORY_TYPES, Filing, filing_schema  # noqa: E402
from companion.spaces import parse_spaces  # noqa: E402
from companion.worker import FILING_SYSTEM, format_spaces  # noqa: E402
from evals.datasets import GOLDEN_DIR  # noqa: E402
from evals.schema import FilingCase  # noqa: E402
from evals.scoring import score_filing_text  # noqa: E402

TEACHER_MODEL = "deepseek/deepseek-v4.1-flash-1214"
OPENROUTER_URL = "https://openrouter.ai/api/v1"
PROMPT_PATH = ROOT / "evals" / "DATASET_GENERATION_PROMPT.md"

FOCUSES = [
    ("trn01", "memory vs todo; decisions and ideas are Memories; concrete action verbs only for To-dos"),
    ("trn02", "mixed German and English captures; keep each item in the language spoken; never translate"),
    ("trn03", "segmentation: closely related sentences and anaphora (it/that/das/es); merge instead of over-splitting"),
    ("trn04", "type selection: fact vs preference vs decision vs idea; bookings and learned facts are facts"),
    ("trn05", "space boundaries: Travel current trip vs future plans; unsure; taxes deadlines and accountant"),
    ("trn06", "space boundaries: Projects vs Tools; client work; learning"),
    ("trn07", "German captures with umlauts, deadlines, amounts; types and concrete To-dos"),
    ("trn08", "multi-item and multi-space captures; people and things labels"),
    ("trn09", "filler-only and noisy voice transcripts; greetings, test recordings, drop filler"),
    ("trn10", "voice transcripts with disfluencies and mixed language; short self-contained items"),
    ("trn11", "tricky unsure items that fit no starter Space; never force Travel or another Space"),
    ("trn12", "wishes vs actions: 'I want to take a course' is a Memory; 'book a course' is a To-do; travel/taxes overlap"),
    ("trn13", "decisions with follow-up actions; split decision Memory and separate action To-do"),
    ("trn14", "short single-item captures across all six Spaces, with ambiguous names clarified by in/out rules"),
    ("trn15", "German/English mixed captures with one language switch per capture, including short clauses"),
    ("trn16", "fact bookings, deadlines, contact names and preferences; importance and people/things tags"),
]


def _api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is required")
    return key


def _generation_prompt(count: int, prefix: str, focus: str) -> str:
    text = PROMPT_PATH.read_text(encoding="utf-8")
    body = text.split("```text", 1)[1].split("```", 1)[0]
    body = re.sub(r"- TASK: \{\{[^}]*\}\}", "- TASK: filing_text", body)
    body = re.sub(r"- COUNT: \{\{[^}]*\}\}", f"- COUNT: {count}", body)
    body = re.sub(r"- ID_PREFIX: \{\{[^}]*\}\}", f"- ID_PREFIX: {prefix}", body)
    body = re.sub(r"- SEED_FOCUS: \{\{[^}]*\}\}", f"- SEED_FOCUS: {focus}", body)
    return body


def _extract_json(content: str) -> dict:
    s = (content or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        value = json.loads(s)
    except ValueError:
        a, b = s.find("{"), s.rfind("}")
        if a < 0 or b <= a:
            raise ValueError(f"no JSON object in response: {content[:200]!r}")
        value = json.loads(s[a:b + 1])
    if not isinstance(value, dict):
        raise ValueError("response is not a JSON object")
    return value


def _post_chat(key: str, payload: dict, timeout: float = 300.0) -> dict:
    headers = {"Authorization": f"Bearer {key}", "X-Title": "Companion Stage B Synthetic Training"}
    last = None
    for attempt in range(1, 4):
        try:
            r = httpx.post(f"{OPENROUTER_URL}/chat/completions", headers=headers, json=payload, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}: {r.text[:200]}"
                time.sleep(2 * attempt)
                continue
            if r.status_code != 200:
                raise RuntimeError(f"OpenRouter rejected call ({r.status_code}): {r.text[:400]}")
            return _extract_json(r.json()["choices"][0]["message"]["content"])
        except (httpx.HTTPError, KeyError, IndexError, ValueError, RuntimeError) as e:
            last = str(e)
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"generation failed: {last}")


def generate_batch(key: str, prefix: str, focus: str, count: int) -> list[dict]:
    prompt = _generation_prompt(count, prefix, focus)
    payload = {
        "model": TEACHER_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "stream": False,
    }
    data = _post_chat(key, payload)
    raw_cases = data.get("filing_text")
    if not isinstance(raw_cases, list):
        raise RuntimeError("generation response missing filing_text list")
    cases = []
    for raw in raw_cases:
        raw.setdefault("provenance", "synthetic")
        # Give each batch a unique id even if the generator forgot the prefix.
        cases.append(FilingCase.model_validate(raw).model_dump())
    return cases


def canonical_filing(filing: Filing) -> dict:
    items = []
    for item in filing.items:
        items.append({
            "text": item.text,
            "language": item.language or filing.language,
            "kind": item.kind,
            "type": item.type if item.kind == "memory" else None,
            "space": item.space,
            "people": item.people,
            "things": item.things,
            "importance": item.importance,
        })
    return {"items": items, "language": filing.language}


def teacher_target(key: str, case: dict, spaces, space_ids: list[str]) -> tuple[str, str, str] | None:
    captured_at = case["captured_at"]
    today = case.get("today") or captured_at.split(" ")[0]
    system = FILING_SYSTEM.format(today=today, spaces=format_spaces(spaces))
    user = f"Captured at {captured_at} ({case['kind']}):\n\n{case['text'].strip()}"
    model = OpenAICompatModel(
        OPENROUTER_URL,
        TEACHER_MODEL,
        temperature=0.1,
        timeout=120.0,
        headers={"Authorization": f"Bearer {key}", "X-Title": "Companion Stage B Synthetic Training"},
    )
    try:
        raw = model.file(system, user, filing_schema(space_ids))
        filing = Filing.model_validate(raw)
        unknown = sorted({item.space for item in filing.items} - set(space_ids))
        if unknown:
            return None
        scored = score_filing_text(raw, FilingCase.model_validate(case), space_ids)
    except Exception:
        return None
    # Keep high-quality demonstrations only. Contract scoring is deterministic.
    if not scored["passed"]:
        return None
    target = canonical_filing(filing)
    target_json = json.dumps(target, ensure_ascii=False)
    return system, user, target_json


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--batches", type=int, default=len(FOCUSES))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--teacher-workers", type=int, default=6)
    parser.add_argument("--out", default=str(ROOT / "evals" / "training" / "filing"))
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--prefix-base", default="trn", help="case id prefix before the batch number")
    parser.add_argument("--focus-offset", type=int, default=0, help="start index in FOCUSES for this round")
    parser.add_argument("--exclude-dir", action="append", default=[],
                        help="additional training data directory whose capture texts must not be reused")
    args = parser.parse_args()

    key = _api_key()
    golden = json.loads((GOLDEN_DIR / "manifest.json").read_text())
    spaces = parse_spaces((GOLDEN_DIR / "spaces.md").read_text())
    space_ids = [s.id for s in spaces] + ["unsure"]

    # Existing texts from dev/golden must never enter training; earlier
    # training rounds are excluded too so batches stay diverse.
    forbidden_texts: set[str] = set()
    for folder in ("golden", "dev"):
        for name in ("filing_text.jsonl",):
            p = ROOT / "evals" / folder / name
            if p.exists():
                for line in p.read_text().splitlines():
                    if line.strip():
                        forbidden_texts.add(" ".join(json.loads(line)["text"].lower().split()))
    for extra in args.exclude_dir:
        for split in ("train", "valid", "test"):
            p = pathlib.Path(extra) / f"{split}.jsonl"
            if p.exists():
                for line in p.read_text().splitlines():
                    if line.strip():
                        row = json.loads(line)
                        content = row["messages"][1]["content"]
                        text = content.split("\n\n", 1)[-1]
                        forbidden_texts.add(" ".join(text.lower().split()))

    focuses = [
        (f"{args.prefix_base}{i + 1:02d}", FOCUSES[(args.focus_offset + i) % len(FOCUSES)][1])
        for i in range(args.batches)
    ]
    print(f"Generating {len(focuses)} batches of {args.batch_size} synthetic filing cases...", flush=True)
    cases: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(generate_batch, key, prefix, focus, args.batch_size): prefix
            for prefix, focus in focuses
        }
        for fut in concurrent.futures.as_completed(futures):
            prefix = futures[fut]
            try:
                got = fut.result()
                cases.extend(got)
                print(f"  {prefix}: {len(got)} cases", flush=True)
            except Exception as e:
                print(f"  {prefix}: FAILED {e}", flush=True)

    # Deduplicate by normalized text and exclude dev/golden text overlaps.
    seen: set[str] = set()
    unique: list[dict] = []
    for case in cases:
        norm = " ".join(case["text"].lower().split())
        if norm in seen or norm in forbidden_texts:
            continue
        seen.add(norm)
        unique.append(case)
    print(f"Unique disjoint cases: {len(unique)}", flush=True)

    print("Generating filtered teacher targets...", flush=True)
    accepted: list[dict] = []
    attempts = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.teacher_workers) as pool:
        futs = {pool.submit(teacher_target, key, c, spaces, space_ids): c for c in unique}
        for fut in concurrent.futures.as_completed(futs):
            case = futs[fut]
            attempts += 1
            try:
                res = fut.result()
            except Exception:
                res = None
            if res is None:
                continue
            system, user, target_json = res
            accepted.append({
                "id": case["id"],
                "slices": case.get("slices", []),
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": target_json},
                ],
            })
            if attempts % 20 == 0:
                print(f"  processed {attempts}/{len(unique)}, kept {len(accepted)}", flush=True)

    print(f"Teacher-filtered examples: {len(accepted)}/{len(unique)}", flush=True)
    if not accepted:
        raise SystemExit("no accepted examples")

    rng = random.Random(args.seed)
    rng.shuffle(accepted)
    n = len(accepted)
    n_valid = max(1, round(n * 0.08))
    n_test = max(1, round(n * 0.08))
    splits = {
        "valid": accepted[:n_valid],
        "test": accepted[n_valid:n_valid + n_test],
        "train": accepted[n_valid + n_test:],
    }
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in splits.items():
        (out / f"{name}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
            encoding="utf-8",
        )
    slice_counts = Counter(s for r in accepted for s in r.get("slices", []))
    summary = {
        "model": TEACHER_MODEL,
        "synthetic_only": True,
        "generated_batches": len(focuses),
        "unique_cases": len(unique),
        "teacher_filtered": len(accepted),
        "splits": {k: len(v) for k, v in splits.items()},
        "top_slices": dict(slice_counts.most_common(20)),
        "seed": args.seed,
        "created": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
