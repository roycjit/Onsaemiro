# Example Intelligence Pack — synthetic procurement handoff

Reference example for the draft pack format in
[`docs/product/intelligence-pack-format.md`](../../../../../docs/product/intelligence-pack-format.md).

- **Provenance:** synthetic / synthetic-composite only. No real company or customer data.
- **Purpose:** show the folder layout and machine-validatable schema. Add cases,
  gold outputs, rubrics and model runs before using it as a benchmark.
- **Run validation** from `prototype/`:

```sh
.venv/bin/python -m evals pack validate \
  evals/packs/example-procurement-synthetic
```

- **Contents:** `ontology/`, `rules/`, `inputs/`, `cases/workflow_cases.jsonl`,
  `rubrics/rubric.json`, `pack.json`.
