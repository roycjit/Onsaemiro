# Onsaemiro golden evaluation suite

> **Intelligence Pack validator (draft v0.1):** packs have a `pack.json`
> manifest plus referenced ontology/rules/cases/rubrics/gold files; validate one
> with `.venv/bin/python -m evals pack validate evals/packs/example-procurement-synthetic`.
> Spec: `docs/product/intelligence-pack-format.md`; code: `evals/pack.py`;
> tests: `tests/test_pack.py`.

A frozen, deterministic benchmark for any language model you might run in
Onsaemiro, so engine and distillation decisions are based on evidence from
Onsaemiro's own jobs instead of vendor benchmarks or three smoke prompts.

**Status: v1.0.7 — synthetic only.** No personal Library content is in the
golden files. Real, redacted scenarios can be added later with the same
format; see [Adding real scenarios](#adding-real-scenarios-later).

## What it covers

| Suite | Cases | Job | What is checked |
| --- | ---: | --- | --- |
| `filing_text` | 24 | Text/voice Capture → Memories/To-dos | schema, item split/precision/recall, kind, type, Space, per-item language, top-level language, people/things/importance when labelled |
| `filing_photo` | 4 | Photo Capture → Memories + summary (vision model) | schema, key-point coverage, Space, language, summary, 3–6 item bound, note not turned into an item/To-do |
| `ask_grounded` | 32 | Grounded Ask over a Space's Memories | schema, answer language, citation recall/precision, required facts, forbidden inventions, conciseness, unanswerable refusal, multi-turn language switch, reply wording |

Slices are recorded on every case (`en`, `de`, `mixed-language`,
`multi-item`, `multi-space`, `space-boundary`, `unsure`, `filler-only`,
`people-things`, `reply-wording`, `unanswerable`, `language-switch`,
`synthesis`, …) and reported separately.

The golden dataset covers the six starter Spaces from
`spaces.example.md` plus `unsure`: `projects`, `client-work`, `travel`,
`admin`, `learning`, `tools`. All people, dates,
bookings and facts are invented.

## Quick start

Run from `prototype/`:

```sh
# List the CLI
.venv/bin/python -m evals run --help

# Benchmark oMLX (OpenAI-compatible) on all suites
.venv/bin/python -m evals run \
  --model Qwen3.5-9B-4bit \
  --api-url http://127.0.0.1:8080/v1 \
  --out evals/results/omlx-qwen35-9b.json \
  --note "oMLX baseline on M3 Pro, memory = ___ GB"

# Add the separate stronger semantic judge for a valid benchmark run
.venv/bin/python -m evals run \
  --model Qwen3.5-9B-4bit --api-url http://127.0.0.1:8080/v1 \
  --judge-model <stronger-model> --judge-api-url http://127.0.0.1:8080/v1 \
  --out evals/results/omlx-qwen35-9b-judged.json

# Evaluate through OpenRouter (synthetic golden data only; no Library data)
export OPENROUTER_API_KEY=...   # or --api-key; never written to results
.venv/bin/python -m evals run \
  --model deepseek/deepseek-v4.1-flash-1214 \
  --api-url https://openrouter.ai/api/v1 \
  --judge-model anthropic/claude-sonnet-5.5 \
  --judge-api-url https://openrouter.ai/api/v1 \
  --out evals/results/openrouter-deepseek-v41-flash-1214-judged.json \
  --note "OpenRouter API; synthetic golden dataset only"

# Validate a golden directory (including a newly generated one)
.venv/bin/python -m evals validate --golden evals/golden

# Ollama
.venv/bin/python -m evals run \
  --adapter ollama --model qwen3.5:9b \
  --out evals/results/ollama-qwen35-9b.json

# Only one suite, or a few cases while wiring a new endpoint
.venv/bin/python -m evals run --model my-model --api-url http://127.0.0.1:8000/v1 \
  --suite filing_text --out evals/results/smoke.json
.venv/bin/python -m evals run --model my-model --api-url http://127.0.0.1:8000/v1 \
  --case ft-004 --case ask-004 --out evals/results/smoke2.json

# Compare runs
.venv/bin/python -m evals compare evals/results/*.json
```

OpenRouter uses the same OpenAI-compatible endpoint plus a Bearer key; the
runner adds `Authorization` and `X-Title: Onsaemiro Golden Eval` headers, and
reuses the candidate key for the judge when both URLs match (override with
`--judge-api-key`). Keys are never written to result JSON.

`run` prints a per-suite and per-slice summary and writes full JSON results
(including raw model output and per-case latency) to `evals/results/`.
`evals/results/` is git-ignored. Use `--note` to record facts the runner
cannot see, such as model server resident memory.

The runner builds prompts with Onsaemiro's own code:
`FILING_SYSTEM`, `PHOTO_ADDENDUM`, `format_spaces`, `filing_schema`,
`ask.build_prefix` and `ANSWER_SCHEMA`. Ask uses Onsaemiro's default
temperature (`--temperature`, 0.1) and filing uses deterministic temperature
(`--file-temperature`, 0.0), matching the Base service; `today` is fixed
(`2026-12-16`) so prompts do not drift between runs. All Calls are made
through the existing `LanguageModel` adapters; no Onsaemiro app code, API or
Library layout is changed.

## Scoring

Scoring has two layers, and a real benchmark needs both:

1. **Contract layer (deterministic)** — schema, Space ids, item matching,
   languages, citations and keyword facts. Cheap, reproducible, not an
   intelligence score (it can be gamed by keyword stuffing).
2. **Semantic judge layer (optional but required for benchmarking)** —
   `--judge-model` calls a separate, stronger model with the case rubric and
   candidate output, returning weighted criteria scores and a reason. The
   CLI rejects self-judging by default. Final score is
   `0.4 × contract + 0.6 × judge`, and a strict pass requires contract pass
   AND judge score ≥ `--judge-threshold` (default 0.75).

**Read [CALIBRATION.md](CALIBRATION.md) before trusting any ranking.** In
short: the judge must be validated against a blind human-labelled sample,
baseline models (trivial floor, Qwen3.5-9B baseline, a stronger reference)
must show the expected ordering, and the run must include no judge errors.
The deterministic aliases and judge prompts are versioned.

Labels use synonym groups: each inner group is a list of alternatives, and
every group in `must_include_any`/`must_cite_any` must be satisfied. Text
matching normalises case/whitespace and uses word-boundary phrase matching.
The exact weights and strict-pass rules live in `evals/scoring.py`; tests in
`tests/test_evals.py` cover them.

- **Filing text/voice** — a schema/unknown-Space failure scores 0. Predicted
  items are soft-matched to expected items by alias-group coverage; the
  resulting precision/recall/F1 penalise missing and extra items (so
  filler-only cases require zero items). Field accuracies (kind, type,
  Space, per-item language) and top-level language complete the weighted
  composite; people/things/importance are included when labelled. Strict
  pass requires valid schema, F1 1.0, all fields and top-level language.
- **Filing photo** — schema gate; key-point coverage over predicted items;
  fraction of items in the acceptable Space; item and top-level language;
  summary keyword coverage; item count within bounds; and no forbidden note
  phrase or note-derived To-do. Strict pass requires all of those at 100%.
- **Ask** — schema gate; language match; content coverage of required
  facts/refusal wording; citation recall (required groups) and precision
  (only allowed Memory ids; unknown or unrelated ids hurt); no forbidden
  inventions; sentence/character cap. Strict pass requires all checks.

Strict pass rate is the headline metric; mean score gives partial credit so
you can see whether a model is close. Read the slice breakdown before
picking a winner: a model that only passes English single-item filings is
not ready for Onsaemiro.

### Known limits

- Contract scoring alone is a regression/contract check, not an intelligence
  score; the semantic judge layer and human calibration described in
  [CALIBRATION.md](CALIBRATION.md) are what make model comparisons meaningful.
- The local strong judge (`Qwen4-35B-A3B-oQ4e-mtp`) returned HTTP 507 on
  oMLX during setup, so use a working stronger judge endpoint before making
  ranking decisions. No human calibration sample has been labelled yet.
- Keyword/synonym scoring is transparent and free, but aliases must be
  maintained when real cases are added. It rewards the labelled facts, not
  general eloquence.
- Vision quality is judged from the page content through key points, not
  OCR WER.
- Latency is wall time per call measured by the runner. Resident memory and
  idle-release behaviour still need to be recorded by hand in `--note` or
  the spike note.
- STT and TTS are out of scope for this suite.

## Dev set vs frozen golden

`prototype/evals/dev/` is a separate synthetic development set (12 filing_text
+ 18 ask_grounded; `manifest.json` version `dev-1.0`) used to iterate on
prompts without looking at the frozen golden test. Run it explicitly:

```sh
.venv/bin/python -m evals run --model Qwen3.5-9B-4bit \
  --api-url http://127.0.0.1:8080/v1 --golden evals/dev \
  --suite filing_text --suite ask_grounded \
  --judge-model anthropic/claude-sonnet-5.5 \
  --judge-api-url https://openrouter.ai/api/v1 \
  --out evals/results/omlx-qwen35-dev.json
```

The golden suites in `evals/golden/` remain test-only and should be run once
after dev improvements, not tuned against case by case.

## Adding real scenarios later

Real scenarios use the same case schemas with
`"provenance": "real-redacted"`. Keep the golden suites **eval-only and
disjoint from any distillation training data**. When adding cases:

1. Redact names, amounts, addresses and anything you would not want in git;
   prefer paraphrasing real situations into new synthetic facts.
2. Add cases to `evals/golden/*.jsonl` (or scenarios to
   `ask_scenarios.json`) with new, stable IDs.
3. Update `manifest.json` counts and bump its `version` (results from
   different dataset versions are not directly comparable).
4. Run `.venv/bin/python -m pytest tests/test_evals.py -q` to check
   integrity, then re-run every candidate model on the new version.

## Layout

```
prototype/evals/
  schema.py        # case schemas (provenance, labels, scenarios)
  datasets.py      # loader, integrity checks, Onsaemiro prompt builders
  scoring.py       # deterministic contract scoring and aggregation
  judge.py         # semantic rubric judge (separate stronger model)
  runner.py        # run suites against a LanguageModel adapter (+ judge)
  cli.py           # python -m evals {run,compare,validate}
  CALIBRATION.md   # baseline + human calibration protocol
  DATASET_GENERATION_PROMPT.md  # copy-paste prompt for a stronger model to author new cases
  golden/
    manifest.json  # version, fixed today, provenance, counts
    spaces.md      # frozen starter Spaces snapshot used by labels
    filing_text.jsonl
    filing_photo.jsonl
    ask_scenarios.json
    ask_grounded.jsonl
    images/        # synthetic page PNGs + render.swift source
```

Regenerate the synthetic images on macOS with:

```sh
cd prototype/evals/golden/images && swift render.swift .
```

## Tests

```sh
cd prototype
.venv/bin/python -m pytest tests/test_evals.py -q
```
