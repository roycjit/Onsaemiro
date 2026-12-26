# Calibration and baseline protocol

A benchmark only tells you whether a model is "better at Onsaemiro" if three
separate things are true. This document is the checklist for trusting a run.

## 1. Contract checks are necessary, not sufficient

The deterministic suite in `scoring.py` checks schema, Space ids, item
matches, languages, citations and keyword facts. It is cheap, reproducible
and useful for regressions, but it is **not an intelligence score**: a
keyword-stuffed answer can pass it. For example, for `ask-005` the bare text
`"20 January room 4."` with `m-cn-7` cited passes the contract checks even
though it is not a real answer. `tests/test_evals.py` pins this known
weakness so nobody mistakes contract pass for quality.

## 2. Semantic judge layer

Pass `--judge-model` to add a rubric judge:

```sh
.venv/bin/python -m evals run \
  --model Qwen3.5-9B-4bit --api-url http://127.0.0.1:8080/v1 \
  --judge-model <a stronger, different model> --judge-api-url <its /v1 URL> \
  --out evals/results/qwen35-9b-judged.json
```

- The judge is a different model from the candidate (the CLI refuses
  self-judging unless `--allow-self-judge` is passed for a pipeline smoke
  test). A valid run must not use the candidate to grade itself.
- It sees the task, the human-authored rubric, and the candidate's raw JSON;
  it does NOT see the candidate model name or the deterministic score.
- It returns `criteria` scores (0–1) and a short reason. Weights are fixed in
  `evals/judge.py`:
  - filing: fidelity 35%, itemization 25%, filing 25%, language 15%
  - photo: extraction 40%, filing 25%, summary 20%, note handling 15%
  - Ask: groundedness 30%, completeness 30%, usefulness 20%, citations 10%,
    language 10%
- Result per case stores `contract_score`, `contract_passed`, `judge`
  criteria/score/reason, and the hybrid result. With a judge the final score
  is `0.4 × contract + 0.6 × judge`; a strict pass requires the contract to
  pass AND judge score ≥ `--judge-threshold` (default 0.75). Schema failures
  skip the judge and score 0.
- Judge infrastructure errors are visible in `summary.judge_errors` and
  never silently pass a case. A run with judge errors is not valid for
  comparison until fixed.
- Judge prompt version is stored in result metadata (`judge_prompt_version`).
  Change it whenever you change the rubric text or weights.

Implementation note: the judge call deliberately omits `response_format`;
in local testing oMLX + Qwen3.5 returned a stray `[1]` when
`response_format: json_object` was forced, while the plain chat call returned
the requested JSON reliably. The parser accepts fenced JSON too.

## 3. Baseline models and human calibration (required before trusting a ranking)

The judge itself is a model and can have biases. Before using the numbers to
choose an engine or distillation target:

1. **Floor and ceiling controls.** Run at least:
   - a trivial/echo baseline (should be near the floor; if it scores high,
     the cases or judge are broken);
   - the current baseline `Qwen3.5-9B-4bit` on oMLX;
   - a stronger reference model (for example `Qwen4-35B-A3B-oQ4e-mtp` or a
     strong cloud model, if local memory/storage allows);
   - each SLM candidate, one server at a time, same Mac, same temperature.
   Record resident memory and idle-release behavior in `--note`; the runner
   measures latency, not server memory.
2. **Calibration sample.** Blind-sample about 30 candidate outputs across
   models and all three suites (include at least 5 unanswerable Ask cases and
   5 mixed-language/German cases). Have a human score them with the same
   criteria (0/0.5/1). Compare:
   - agreement between judge and human per criterion (within 0.25 or exact
     pass/fail);
   - rank correlation (Spearman) between judge scores and human scores by
     model/suite.
   If the judge disagrees on a criterion, fix the rubric wording or criteria,
   bump `judge_prompt_version`, and re-run. Do not tune on the cases you use
   for final comparison.
3. **Stability.** Run the judged suite at least 3 times on the calibration
   subset. Report the spread per case/model; temperature 0.1 should be
   mostly stable, and large swings mean the case or judge is noisy.
4. **Ranking sanity.** Confirm the expected ordering (strong reference >
   current baseline > weak SLM/trivial) holds on both contract and semantic
   metrics. If contract and judge disagree strongly, inspect the slices
   before deciding; the contract may be catching structured errors the judge
   likes too much, or the judge may be rewarding prose the contract forbids.
5. **Report both.** The comparison table shows Contract pass, Judge score,
   Strict pass (hybrid gate), Mean score and latency. Do not report only one
   aggregate number; show slice breakdown for English/German/mixed,
   unanswerable, space boundaries and photo cases.

## Current status / what has not been done yet

- The judge layer, CLI guardrails, tests and deterministic contract suite
  are implemented and unit-tested with fakes.
- OpenRouter is supported for evaluation of the **synthetic golden dataset
  only** (`--api-url https://openrouter.ai/api/v1 --api-key ...` with the
  same flags for the judge). A DeepSeek V4.1 Flash 1214 + Claude Sonnet 5.5
  judge smoke run passed; keys are sent only as Authorization headers and
  never stored in results. Do not point the eval at real Library content on a
  cloud provider.
- A live judge run with local `Qwen4-35B-A3B-oQ4e-mtp` on oMLX returned HTTP
  507 (insufficient storage/memory). Use a local judge only if it fits, or
  use an OpenRouter judge endpoint.
- No human calibration sample has been labelled yet. Until that is done,
  treat judged meters as **provisional**, not validated intelligence scores —
  and do not start distillation based on them.
- All golden cases are still synthetic v1.0.6; add redacted real cases later
  with `"provenance": "real-redacted"` and bump `manifest.json` version.
- To expand the synthetic set with a bigger model, use
  [DATASET_GENERATION_PROMPT.md](DATASET_GENERATION_PROMPT.md) and validate the
  assembled directory with `python -m evals validate`.
