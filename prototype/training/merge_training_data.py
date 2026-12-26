# SPDX-License-Identifier: Apache-2.0
"""Merge multiple synthetic training rounds into one deduplicated MLX split."""

from __future__ import annotations

import argparse
import json
import pathlib
import random
from collections import Counter


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dirs", nargs="+", help="training data directories with train/valid/test.jsonl")
    parser.add_argument("--out", required=True)
    parser.add_argument("--seed", type=int, default=23)
    parser.add_argument("--valid-frac", type=float, default=0.08)
    parser.add_argument("--test-frac", type=float, default=0.08)
    args = parser.parse_args()

    rows = []
    seen = set()
    for directory in args.dirs:
        d = pathlib.Path(directory)
        for split in ("train", "valid", "test"):
            p = d / f"{split}.jsonl"
            if not p.exists():
                continue
            for line in p.read_text().splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                content = row["messages"][1]["content"]
                text = " ".join(content.split("\n\n", 1)[-1].lower().split())
                if text in seen:
                    continue
                seen.add(text)
                rows.append(row)
    rng = random.Random(args.seed)
    rng.shuffle(rows)
    n = len(rows)
    n_valid = max(1, round(n * args.valid_frac))
    n_test = max(1, round(n * args.test_frac))
    splits = {
        "valid": rows[:n_valid],
        "test": rows[n_valid:n_valid + n_test],
        "train": rows[n_valid + n_test:],
    }
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for split, split_rows in splits.items():
        (out / f"{split}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in split_rows),
            encoding="utf-8",
        )
    kinds = Counter()
    types = Counter()
    for row in rows:
        target = json.loads(row["messages"][2]["content"])
        for item in target["items"]:
            kinds[item["kind"]] += 1
            types[item.get("type")] += 1
    summary = {
        "sources": args.dirs,
        "unique_examples": n,
        "splits": {k: len(v) for k, v in splits.items()},
        "kinds": dict(kinds),
        "types": dict(types),
        "seed": args.seed,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
