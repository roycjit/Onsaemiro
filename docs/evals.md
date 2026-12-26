# Evals and Intelligence Packs

Onsaemiro ships a synthetic, reproducible evaluation suite so model and prompt
choices are based on its own jobs, not vendor demos.

## Golden suite (built in)

- `prototype/evals/golden/` — frozen synthetic suites: `filing_text` (24),
  `filing_photo` (4), `ask_grounded` (32), v1.0.7.
- `prototype/evals/dev/` — separate synthetic development set used for prompt
  iteration without tuning on frozen test cases.
- CLI from `prototype/`:
  - `python -m evals validate --golden evals/golden`
  - `python -m evals run --model ... --api-url ... [--judge-model ...]`
  - `python -m evals compare evals/results/*.json`
- Deterministic contract checks + optional separate semantic judge; read
  `prototype/evals/CALIBRATION.md` before trusting rankings. Judge numbers are
  provisional until human-calibrated.

## Intelligence Pack format (open draft v0.1)

A pack is a versioned portable directory with `pack.json` (manifest, provenance,
license/rights, workflow list, referenced files) plus some combination of:

- ontology/glossary and rules,
- cases: `filing_text.jsonl`, `filing_photo.jsonl`, `ask_grounded.jsonl`, or
  `workflow_cases.jsonl`,
- scenarios, rubrics, gold outputs,
- curation/grader metadata and run scorecards.

Full spec: [product/intelligence-pack-format.md](product/intelligence-pack-format.md).
Reference pack: `prototype/evals/packs/example-procurement-synthetic/` (2
synthetic workflow cases).

### Pack CLI

From `prototype/`:

```sh
# Validate manifest and referenced files/cases
.venv/bin/python -m evals pack validate evals/packs/example-procurement-synthetic

# Run workflow cases against an OpenAI-compatible or Ollama model
.venv/bin/python -m evals pack run evals/packs/example-procurement-synthetic \
  --model my-model --api-url http://127.0.0.1:8080/v1 \
  --out evals/results/my-model-pack.json

# Compare pack run results
.venv/bin/python -m evals pack compare evals/results/*-pack.json
```

`pack run` currently scores `workflow_cases.jsonl` deterministically against
critical-item phrase groups, required citation groups and forbidden claims, and
writes a JSON scorecard with pack/model/prompt metadata and per-case failure
tags. Semantic judging, human grading import, and pack marketplace/certification
are the next layer for the commercial owned-intelligence product; the format is
the open bridge.
