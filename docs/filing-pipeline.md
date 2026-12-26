# Filing pipeline v2 — design

Status: design for the first build slice. Companion to
`docs/superpowers/plans/2026-12-26-filing-staged-batch.md`.

## Problem

Capture → filing is one large `llm.file()` call (a ~55-line prompt with 11
few-shot examples covering split rules, memory-type rules, mixed-language
rules, date resolution and Space routing), followed by `filing_guard.py`
(491 lines) that papers over specific Qwen3.5-9B failures with deterministic
heuristics — including a second model call to repair silently-translated
items. The model is asked to do too much in one pass, and the guard chain is
brittle and model-specific.

## Decisions (with rationale)

### 1. Separate `filing_model`

Add `filing_model: str = ""` to `Config`. Empty means "reuse `model`". When
set, build a second `LanguageModel` for the Worker only.

- *Why:* filing is a background batch job (latency-insensitive); Ask is
  interactive. A bigger/slower model is fine for filing, too slow for Ask.
- *Trade-off:* a second model = more VRAM/disk. Default keeps current
  behavior, so no cost unless opted in.

### 2. Two-stage filing: `segment` → `classify+route`

Stage 1 (`segment`) splits the capture text into atomic items, each with
text + language only. Stage 2 (`classify+route`) takes those segments plus
the Spaces and emits the full `Filing` (kind/type/space/people/things/
importance).

- *Why:* each call is smaller and more reliable; errors are isolated per
  stage; stages are independently testable; a cheap model can segment while
  a stronger one classifies.
- *Trade-off:* two model calls per capture (roughly 2× latency). Acceptable
  for a background job.

### 3. Keep `filing_guard` as a thin safety net

Keep the existing guard chain as a post-pass on the staged output; do not
add new heuristics.

- *Why:* the guards are tested and catch a real tail; the staged pipeline
  should reduce how often they fire. Removing them is a separate cleanup
  with its own risk.

### 4. `run_batch(limit)` for bulk processing

Add a batch method that files up to `limit` due captures in sequence,
respecting the `model_lock` and retry gaps, emitting per-capture events
(already done by `process`).

- *Why:* bulk import needs to move many Captures through processing without
  a human clicking. Sequential first because a single local model server
  doesn't parallelize well.
- *Trade-off:* true parallel/batched inference is deferred (needs a batch
  API or a second model server).

### 5. Ingest parsers are a later slice

Bulk import = (a) get items into the Library as Captures, (b) batch-file
them. Slice 1 delivers (b) and the generic (a) path via `intake.hand_off`;
per-provider export parsers (Google Takeout, Notion, Readwise, Pocket,
bookmarks) are a separate slice.

- *Why:* parsing is orthogonal and provider-specific; the filing pipeline
  shouldn't depend on it.

### 6. Defer RAG / embeddings / self-consistency

Add them only after the staged pipeline is measured against the golden
evals.

- *Why:* they add real complexity (embedding model, retrieval, extra
  inference); without per-stage metrics, tuning is blind.

### 7. Measure against the golden evals now

Wire the staged pipeline into the existing synthetic golden suite so
precision/recall per stage is measurable from day one.

- *Why:* "better" is a measured claim, not a feeling.

## Non-goals (this slice)

- Per-provider ingest parsers.
- Embedding-based dedup/clustering.
- Grammar-constrained decoding (GBNF).
- Removing or rewriting `filing_guard.py`.
- Changing the `Filing`/`Proposal`/`Memory` data model or the Library format.
