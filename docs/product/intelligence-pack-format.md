# Intelligence Pack and eval format (draft v0.1)

Status: open draft v0.1, 2026-12-24. Implemented in `prototype/evals/pack.py`
with runnable CLI `python -m evals pack validate|run|compare`. This spec
extends the existing eval schema in `prototype/evals/schema.py` and the
golden/dev layout so Onsaemiro (open base) and a commercial owned-intelligence
layer can exchange workflows, evals, rubrics, curated examples, and results. A
small reference pack lives at `prototype/evals/packs/example-procurement-synthetic/`.

## CLI

```sh
# validate manifest, referenced files, case schemas and counts
python -m evals pack validate <pack-dir>

# run workflow_cases.jsonl against an OpenAI-compatible or Ollama endpoint
python -m evals pack run <pack-dir> --model <model> --api-url <base-url> --out <result.json>

# compare pack run scorecards
python -m evals pack compare evals/results/*-pack.json
```

`pack run` currently supports `workflow_cases.jsonl` with deterministic
critical-item phrase groups, required citation groups and forbidden-claim
checks; it writes a JSON run document (schema_version, run_id, pack_id/version,
model, adapter, prompt_version, grading_mode, temperature, timestamp, summary,
cases, failure_tags, latency). Semantic judging, human-grading import and
packaging/export are next steps; the manifest/case/run shapes here are the
shared contract.

## Purpose

An **Intelligence Pack** is a versioned, portable bundle that captures how a
domain or workflow should be understood and measured:

- ontology/glossary and local vocabulary;
- rules/mappings/obligations (optional, for domain packs);
- workflow definitions/tasks;
- eval cases and expected outputs/critical items;
- rubrics and failure taxonomy;
- curated examples/corrections;
- model configs and benchmark results;
- provenance/license/curation metadata.

It is the open contract behind "own your intelligence": a company or expert can
author/curate a pack, run it on local models, compare models, and export/import
it. Curated commercial packs and a marketplace can sit on top later; the format
and runner stay open.

## Principles

1. **Honest provenance.** Every case is labeled `synthetic`,
   `synthetic-composite`, `public`, `real-redacted`, or `roleplay`; never relabel.
2. **Eval-only vs tuning separation.** Frozen `golden`/test cases stay separate
   from `dev`/tuning data and from any distillation/training data.
3. **Human calibration.** LLM-judge numbers are provisional until validated
   against a blind human-labelled sample (see `prototype/evals/CALIBRATION.md`).
4. **No secrets/PII.** No personal Library content, credentials, or
   unconsented confidential data in a pack. Redaction/consent recorded.
5. **Portable and readable.** JSON/JSONL/Markdown; deterministic schemas;
   versioned; no hidden lock-in.
6. **Never needed for local use.** Onsaemiro works without any pack; packs are
   additive.

## Pack layout (proposed)

```
my-pack/
  pack.json                 # manifest
  README.md                 # what/who/how to run
  ontology/glossary.md      # optional: entities, local terms, space definitions
  rules/rules.json          # optional: rules/mappings with provenance/version
  cases/
    filing_text.jsonl       # existing Onsaemiro schema
    filing_photo.jsonl      # existing Onsaemiro schema
    ask_grounded.jsonl      # existing Onsaemiro schema
    workflow_cases.jsonl    # proposed generic workflow cases
  scenarios/ask_scenarios.json
  rubrics/
    rubric.json             # criteria, weights, critical items, failure taxonomy
  gold/
    <case_id>.json          # optional full expected outputs
  runs/
    <run_id>.json           # scorecard/results (not required for a fresh pack)
  LICENSE                   # pack license or reference to manifest
```

## Manifest (`pack.json`) v0.1 draft

```json
{
  "schema_version": "0.1",
  "pack_id": "logistics-procurement-synthetic",
  "version": "0.1.0",
  "title": "Logistics procurement/contract handoff (synthetic benchmark)",
  "description": "Synthetic-only framework proof for contract/RFP handoff, obligations, and bid comparison.",
  "vertical": "logistics",
  "workflows": ["procurement.contract_handoff"],
  "author": {"name": "Onsaemiro project", "contact": ""},
  "license": "Apache-2.0",
  "created_at": "2026-12-24",
  "provenance": "synthetic",
  "min_onsaemiro_version": "0.1.0",
  "files": {
    "ontology": "ontology/glossary.md",
    "cases": [
      "cases/filing_text.jsonl",
      "cases/ask_grounded.jsonl",
      "cases/workflow_cases.jsonl"
    ],
    "rubrics": ["rubrics/rubric.json"]
  },
  "counts": {"workflow_cases": 0, "filing_text": 0, "ask_grounded": 0},
  "curators": [],
  "rights": {
    "training_allowed": false,
    "commercial_use": true,
    "redistribution": true
  }
}
```

Required fields: `schema_version`, `pack_id`, `version`, `title`, `license`,
`provenance`, `files`. Version follows SemVer; bump on any case/rubric change.
`rights` records what pack owners allow (eval, training, commercial use,
redistribution); legal terms remain with the pack LICENSE.

## Existing case schemas (implemented)

`prototype/evals/schema.py` defines:

- `FilingCase` + `ExpectedItem` (`filing_text.jsonl`): text/voice Capture →
  expected Memories/To-dos, kind/type/space/language/importance/people/things/
  must-include groups; `id`, `provenance` (`synthetic`/`real-redacted`),
  `captured_at`, `slices`, `today`.
- `PhotoCase` + `PhotoKeyPoint` (`filing_photo.jsonl`): image, note,
  key points, summary phrases, space accept, item bounds, forbidden item.
- `AskScenario` + `AskCase` + `AskExpect` (`ask_scenarios.json`,
  `ask_grounded.jsonl`): Space memories, question/history, answerable,
  language, required/allowed citations, required/forbidden phrases, max
  sentences/chars.

These remain the canonical schemas for Onsaemiro filing/Ask evals. New packs
should reuse them where applicable rather than fork labels.

## Generic `WorkflowCase` (`workflow_cases.jsonl`, implemented schema)

For Track A/B and team workflows, add `workflow_cases.jsonl`:

```json
{
  "id": "log-001",
  "provenance": "synthetic-composite",
  "workflow": "logistics.exception_trace",
  "task": "Explain why the shipment is blocked, cite the rule/events, and propose the next action.",
  "inputs": {
    "artifacts": ["inputs/log-001/order.json", "inputs/log-001/events.jsonl"],
    "rules": ["rules/cutoff-v1.json"],
    "question": "Why is order O-104 blocked?"
  },
  "expected": {
    "critical_items": [
      {"id": "rule", "must_include_any": [["cutoff", "cut-off", "latest ship time"]]},
      {"id": "cause", "must_include_any": [["missing", "document"]]},
      {"id": "action", "must_include_any": [["contact", "carrier"]]}
    ],
    "must_cite_any": [["rule:cutoff", "event:2026-01-02T10:00Z"]],
    "must_not_include_any": [["refund", "cancel order"]]
  },
  "rubric_ref": "rubrics/rubric.json#workflow_default",
  "slices": ["exception", "rule-trace"],
  "metadata": {"difficulty": "medium", "vertical": "logistics"}
}
```

Keep fields explicit and inspectable; avoid product-specific magic. A future
schema may add optional `expected.reference_answer`, `owner`, `version`.

## Rubrics and failure taxonomy (`rubrics/rubric.json` draft)

```json
{
  "schema_version": "0.1",
  "rubrics": {
    "workflow_default": {
      "criteria": {
        "groundedness": {"weight": 0.3, "description": "Every claim cites inputs/rules."},
        "critical_items": {"weight": 0.35, "description": "All required causes/actions present."},
        "correctness": {"weight": 0.2, "description": "No invented facts/rules."},
        "actionability": {"weight": 0.15, "description": "Clear next action/owner."}
      },
      "strict_pass": {"contract": true, "judge_threshold": 0.75},
      "failure_taxonomy": [
        "missed_rule", "wrong_rule", "missed_exception", "wrong_entity",
        "wrong_version", "unsupported_claim", "invented_action"
      ]
    }
  }
}
```

Existing filing/photo/Ask weights stay in code/config per
`prototype/evals/judge.py`; do not silently change them in a pack.

## Run/result record v0.1 draft

```json
{
  "run_id": "2026-12-24T12:00:00Z-qwen35",
  "pack_id": "logistics-procurement-synthetic",
  "pack_version": "0.1.0",
  "model": "Qwen3.5-9B-4bit",
  "model_version": "sha256/...",
  "adapter": "omlx",
  "prompt_version": "filing-stage-a2",
  "judge_prompt_version": "ask-1",
  "temperature": 0.0,
  "seed": null,
  "hardware": "Apple M3 Pro, 36GB, oMLX",
  "timestamp": "2026-12-24T12:03:00Z",
  "summary": {
    "cases": 0, "strict_pass_rate": 0.0, "mean_score": 0.0,
    "contract_pass_rate": 0.0, "judge_errors": 0, "latency_mean_s": 0.0
  },
  "cases": [
    {
      "case_id": "ft-001",
      "contract_passed": true,
      "contract_score": 1.0,
      "judge": {"score": 0.9, "criteria": {}, "reason": ""},
      "hybrid_score": 0.94,
      "strict_passed": true,
      "latency_s": 7.2,
      "failure_tags": [],
      "raw_output": {}
    }
  ],
  "notes": ""
}
```

Never include API keys or personal data. Cloud runs on real/permissioned data
are disallowed unless explicitly allowed by pack/data policy.

## Human grading / curation record (draft)

Add optional `grading.jsonl` per case/run:

```json
{"grade_id":"g-001","case_id":"ft-001","run_id":"...","grader_id":"expert-1","domain":"logistics procurement","independent":true,"scores":{"groundedness":1.0,"critical_items":0.5},"overall":0.75,"critical_item_recall":0.5,"critical_item_precision":1.0,"corrections":["Missed renewal notice period"],"failure_tags":["missed_obligation"],"adjudicated_score":0.75,"adjudicator_id":null}
```

Protocol: at least two independent graders on a sample; adjudicate
disagreements; report agreement; use corrections to author new curated
examples/cases (unless withheld as blind test). Never tune on the frozen golden
set; keep a separate dev set.

## Versioning and compatibility

- SemVer `version`; `schema_version` for format changes; pack manifest hash
  optional (`content_sha256`) for reproducibility.
- Results are tied to pack version + model + prompt version; comparisons across
  pack versions are not valid unless stated.
- A pack may declare `min_onsaemiro_version`; unknown fields should be ignored
  or cause a clear validation error (decide in implementation; follow JSON
  schema evolution rules).

## Implementation status and next steps

Implemented (2026-12-24):
- `prototype/evals/pack.py`: Pydantic models for `PackManifest`, `PackFiles`,
  `WorkflowCase`, `WorkflowExpected`, `WorkflowCriticalItem`, provenance/rights;
  `validate_pack(directory)` checks manifest, referenced files, existing
  filing/photo/Ask schemas, scenario references, duplicate ids, path escapes and
  optional counts.
- CLI: `python -m evals pack validate|run|compare`; `run_pack()` calls an
  OpenAI-compatible/Ollama adapter through the same `LanguageModel` contract,
  scores `workflow_cases.jsonl` deterministically and writes a JSON scorecard.
- Reference pack: `prototype/evals/packs/example-procurement-synthetic/` (2
  synthetic workflow cases).
- Tests: `prototype/tests/test_pack.py` (validation, run scoring, failures,
  compare).

Next:
- Add `pack export/import` (zip) and semantic-judge/human-grading import;
  connect standard filing/photo/Ask suites to pack run as well.
- Add Pydantic models/validation for rubrics, run/result records and human
  grading records (currently documented JSON shapes only).
- Decide JSON Schema generation/versioning policy and hash/content digest.
- Marketplace/royalty fields are informational only here; commercial terms stay
  in the commercial product/contracts.
- Build Track A `logistics-procurement-synthetic` with 10–20 cases; customer/
  vertical curated packs stay private/commercial.
