# SPDX-License-Identifier: Apache-2.0
"""Command line for the golden evaluation suite.

Run from the prototype directory:
    python -m evals run --model qwen3.5-9b-4bit --api-url http://127.0.0.1:8080/v1
    python -m evals compare evals/results/*.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

from .datasets import GOLDEN_DIR, load_golden
from .judge import JUDGE_PROMPT_VERSION, RubricJudge
from .runner import SUITES, run_all
from .scoring import summarise, summarise_slices


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", text).strip("-") or "model"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evals", description="Onsaemiro golden model evaluation")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one or more golden suites against a model endpoint")
    run.add_argument("--model", required=True, help="model id served by the endpoint")
    run.add_argument("--api-url", default=os.environ.get("ONSAEMIRO_EVAL_API_URL") or os.environ.get("ONSAEMIRO_API_URL"),
                     help="OpenAI-compatible base URL, e.g. http://127.0.0.1:8080/v1 or https://openrouter.ai/api/v1")
    run.add_argument("--api-key",
                     help="Bearer key for the candidate endpoint (default: OPENROUTER_API_KEY for OpenRouter URLs, else ONSAEMIRO_EVAL_API_KEY); never stored in results")
    run.add_argument("--adapter", choices=("openai", "ollama"), default="openai")
    run.add_argument("--ollama-url", default=os.environ.get("ONSAEMIRO_OLLAMA_URL", "http://127.0.0.1:11434"))
    run.add_argument("--suite", action="append", choices=(*SUITES, "all"), help="suite to run (default: all)")
    run.add_argument("--golden", default=str(GOLDEN_DIR), help="golden dataset directory")
    run.add_argument("--out", help="JSON result path (default: evals/results/<time>-<model>.json)")
    run.add_argument("--note", default="", help="free-form note stored in result metadata, e.g. memory use")
    run.add_argument("--case", action="append", dest="cases", help="run only this case id (repeatable)")
    run.add_argument("--resume", action="store_true",
                     help="continue a partial result at --out, skipping already completed case ids")
    run.add_argument("--temperature", type=float, default=0.1)
    run.add_argument("--file-temperature", type=float, default=0.0,
                     help="temperature for filing calls (default 0.0, matching the Base service)")
    run.add_argument("--num-ctx", type=int, default=16000)
    run.add_argument("--timeout", type=float, default=600.0)
    run.add_argument("--retries", type=int, default=2,
                     help="retries for transient model/judge network errors (default 2)")
    run.add_argument("--retry-delay", type=float, default=1.5,
                     help="base seconds between retries (default 1.5)")
    run.add_argument("--filing-guard", action="store_true",
                     help="apply Onsaemiro's narrow filing guardrails (mixed-language repair + anaphora merge)")
    run.add_argument("--staged", action="store_true",
                     help="use the two-stage filing pipeline (segment -> classify+route) instead of the one-shot prompt")
    run.add_argument("--judge-model", help="separate stronger model for semantic rubric scoring (recommended for benchmarking)")
    run.add_argument("--judge-api-url", default=os.environ.get("ONSAEMIRO_JUDGE_API_URL"),
                     help="OpenAI-compatible URL for the judge (default: candidate --api-url)")
    run.add_argument("--judge-api-key",
                     help="Bearer key for the judge endpoint (default: OPENROUTER_API_KEY for OpenRouter URLs, else ONSAEMIRO_JUDGE_API_KEY; reused when both URLs match)")
    run.add_argument("--judge-threshold", type=float, default=0.75,
                     help="minimum semantic judge score for a hybrid pass (default 0.75)")
    run.add_argument("--allow-self-judge", action="store_true",
                     help="permit --judge-model to equal --model (not valid for real benchmarking)")

    compare = sub.add_parser("compare", help="render a Markdown leaderboard from result JSON files")
    compare.add_argument("results", nargs="+", help="result JSON files produced by run")

    validate = sub.add_parser("validate", help="validate a golden dataset directory and its labels")
    validate.add_argument("--golden", default=str(GOLDEN_DIR), help="golden dataset directory")

    pack = sub.add_parser("pack", help="validate or run an Intelligence Pack directory (draft v0.1)")
    pack_sub = pack.add_subparsers(dest="pack_command", required=True)
    pack_validate = pack_sub.add_parser("validate", help="validate pack.json and its referenced files")
    pack_validate.add_argument("path", help="pack directory containing pack.json")
    pack_run = pack_sub.add_parser("run", help="run workflow_cases.jsonl in a pack against a model endpoint")
    pack_run.add_argument("path", help="pack directory containing pack.json")
    pack_run.add_argument("--model", required=True, help="model id served by the endpoint")
    pack_run.add_argument("--api-url", default=os.environ.get("ONSAEMIRO_EVAL_API_URL") or os.environ.get("ONSAEMIRO_API_URL"),
                          help="OpenAI-compatible base URL, e.g. http://127.0.0.1:8080/v1")
    pack_run.add_argument("--api-key", help="Bearer key for the endpoint (never stored in results)")
    pack_run.add_argument("--adapter", choices=("openai", "ollama"), default="openai")
    pack_run.add_argument("--ollama-url", default=os.environ.get("ONSAEMIRO_OLLAMA_URL", "http://127.0.0.1:11434"))
    pack_run.add_argument("--num-ctx", type=int, default=16000)
    pack_run.add_argument("--temperature", type=float, default=0.0)
    pack_run.add_argument("--timeout", type=float, default=600.0)
    pack_run.add_argument("--out", help="JSON result path (default: evals/results/<time>-<model>-pack.json)")
    pack_run.add_argument("--note", default="")
    pack_compare = pack_sub.add_parser("compare", help="render a Markdown table from pack run JSON files")
    pack_compare.add_argument("results", nargs="+", help="result JSON files produced by pack run")
    return parser


def _expand_suites(raw: list[str] | None) -> list[str]:
    if not raw or "all" in raw:
        return list(SUITES)
    return list(dict.fromkeys(raw))


def format_summary(doc: dict) -> str:
    lines: list[str] = []
    meta = doc.get("meta", {})
    lines.append(f"Model: {meta.get('model', '?')}  |  suite version {meta.get('suite_version', '?')}")
    if meta.get("judge_model"):
        lines.append(f"Judge: {meta['judge_model']}  |  threshold {meta.get('judge_threshold', 0.75):.2f}")
    for suite, body in doc["suites"].items():
        summary = body["summary"]
        judge = summary.get("judge_mean_score")
        judge_text = f"{judge:.3f}" if judge is not None else "—"
        lines.append(
            f"{suite}: {summary['cases']} cases, strict pass {summary['strict_pass_rate']:.1%}, "
            f"mean score {summary['mean_score']:.3f}, contract pass {summary.get('contract_pass_rate', 0.0):.1%}, "
            f"judge {judge_text}, schema failures {summary['schema_failure_rate']:.1%}, "
            f"mean latency {summary['mean_latency_ms'] / 1000:.2f} s"
        )
        for name, sl in body["slices"].items():
            lines.append(
                f"  - {name}: {sl['cases']} cases, pass {sl['strict_pass_rate']:.1%}, score {sl['mean_score']:.3f}"
            )
    return "\n".join(lines)


def compare_documents(docs: list[dict]) -> str:
    lines = [
        "| Model | Suite | Cases | Contract pass | Judge score | Strict pass | Mean score | Mean latency |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for doc in docs:
        meta = doc.get("meta", {})
        model = str(meta.get("model", "?")).replace("|", "\\|")
        for suite, body in doc.get("suites", {}).items():
            summary = body["summary"]
            judge = summary.get("judge_mean_score")
            judge_text = f"{judge:.3f}" if judge is not None else "—"
            lines.append(
                f"| {model} | {suite} | {summary['cases']} | "
                f"{summary.get('contract_pass_rate', summary['strict_pass_rate']):.1%} | {judge_text} | "
                f"{summary['strict_pass_rate']:.1%} | {summary['mean_score']:.3f} | "
                f"{summary['mean_latency_ms'] / 1000:.2f} s |"
            )
    return "\n".join(lines)


def _headers_for(url: str, key: str | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if "openrouter.ai" in (url or ""):
        headers.setdefault("X-Title", "Onsaemiro Golden Eval")
    return headers


def _candidate_key(args) -> str | None:
    if args.api_key:
        return args.api_key
    if "openrouter.ai" in (args.api_url or ""):
        return os.environ.get("OPENROUTER_API_KEY")
    return os.environ.get("ONSAEMIRO_EVAL_API_KEY")


def _judge_key(args, judge_url: str) -> str | None:
    if args.judge_api_key:
        return args.judge_api_key
    if judge_url.rstrip("/") == (args.api_url or "").rstrip("/"):
        return _candidate_key(args)
    if "openrouter.ai" in judge_url:
        return os.environ.get("OPENROUTER_API_KEY")
    return os.environ.get("ONSAEMIRO_JUDGE_API_KEY")


def _make_llm(args):
    if args.adapter == "ollama":
        from onsaemiro.adapters.ollama import OllamaModel

        return OllamaModel(args.ollama_url, args.model, args.num_ctx,
                           temperature=args.temperature, timeout=args.timeout,
                           file_temperature=args.file_temperature)
    if not args.api_url:
        raise SystemExit("--api-url is required for the openai adapter (or set ONSAEMIRO_EVAL_API_URL)")
    from onsaemiro.adapters.openai_compat import OpenAICompatModel

    return OpenAICompatModel(args.api_url, args.model, args.num_ctx,
                             temperature=args.temperature, timeout=args.timeout,
                             headers=_headers_for(args.api_url, _candidate_key(args)),
                             file_temperature=args.file_temperature)


def _merge_docs(existing: dict | None, new_doc: dict, golden, suites: list[str]) -> dict:
    """Merge completed cases from a resumed run into the previous result."""
    if not existing:
        return new_doc
    merged = dict(new_doc)
    merged_suites = dict(existing.get("suites", {}))
    for suite in suites:
        previous = existing.get("suites", {}).get(suite, {}).get("cases", [])
        current = new_doc.get("suites", {}).get(suite, {}).get("cases", [])
        by_id = {c["id"]: c for c in previous}
        by_id.update({c["id"]: c for c in current})
        ordered = [by_id[c.id] for c in golden.cases(suite) if c.id in by_id]
        merged_suites[suite] = {
            "summary": summarise(ordered),
            "slices": summarise_slices(ordered),
            "cases": ordered,
        }
    merged["suites"] = merged_suites
    return merged


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "compare":
        docs = []
        for path in args.results:
            docs.append(json.loads(Path(path).read_text(encoding="utf-8")))
        print(compare_documents(docs))
        return 0

    if args.command == "validate":
        try:
            data = load_golden(args.golden)
        except Exception as e:
            print(f"invalid golden dataset: {e}", file=sys.stderr)
            return 1
        print(
            f"valid golden dataset v{data.version}: {len(data.filing_text)} filing_text, "
            f"{len(data.filing_photo)} filing_photo, {len(data.ask_cases)} ask_grounded"
        )
        return 0

    if args.command == "pack":
        from .pack import PackError, pack_compare_documents, run_pack, validate_pack

        if args.pack_command == "validate":
            try:
                result = validate_pack(args.path)
            except PackError as e:
                print(f"invalid pack: {e}", file=sys.stderr)
                return 1
            counts = ", ".join(f"{k}={v}" for k, v in result["counts"].items() if v)
            print(
                f"valid pack {result['pack_id']} v{result['version']} "
                f"(schema {result['schema_version']}, provenance {result['provenance']}): {counts}"
            )
            return 0
        if args.pack_command == "compare":
            docs = []
            try:
                for path in args.results:
                    docs.append(json.loads(Path(path).read_text(encoding="utf-8")))
            except Exception as e:
                print(f"invalid result file: {e}", file=sys.stderr)
                return 1
            print(pack_compare_documents(docs))
            return 0
        if args.pack_command == "run":
            llm_args = argparse.Namespace(
                adapter=args.adapter, model=args.model, api_url=args.api_url, api_key=args.api_key,
                ollama_url=args.ollama_url, num_ctx=args.num_ctx, timeout=args.timeout,
                temperature=args.temperature, file_temperature=args.temperature,
            )
            try:
                llm = _make_llm(llm_args)
                doc = run_pack(args.path, llm, model=args.model, adapter=args.adapter,
                               temperature=args.temperature, note=args.note)
            except (PackError, SystemExit) as e:
                print(f"pack run failed: {e}", file=sys.stderr)
                return 1
            if args.out:
                out = Path(args.out)
            else:
                stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
                out = Path("evals/results") / f"{stamp}-{_slug(args.model)}-{doc['pack_id']}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            s = doc["summary"]
            print(
                f"Pack {doc['pack_id']} v{doc['pack_version']} — {s['cases']} cases, "
                f"strict pass {s['strict_pass_rate']:.1%}, mean score {s['mean_score']:.3f}, "
                f"mean latency {s['mean_latency_s']:.2f} s"
            )
            for case in doc["cases"]:
                print(
                    f"  {'PASS' if case['strict_passed'] else 'FAIL'} {case['case_id']} "
                    f"score={case['score']:.3f} latency={case['latency_s']:.2f}s"
                    + (f" tags={','.join(case['failure_tags'])}" if case["failure_tags"] else "")
                )
            print(f"Wrote {out}")
            return 0

    golden = load_golden(args.golden)
    suites = _expand_suites(args.suite)
    llm = _make_llm(args)
    judge = None
    judge_url = args.judge_api_url or args.api_url
    if args.judge_model:
        if args.judge_model == args.model and not args.allow_self_judge:
            raise SystemExit("--judge-model must differ from --model (or pass --allow-self-judge for a non-benchmark smoke run)")
        if not judge_url:
            raise SystemExit("--judge-api-url is required when --judge-model is set without --api-url")
        judge_key = _judge_key(args, judge_url)
        headers = _headers_for(judge_url, judge_key)
        judge = RubricJudge(judge_url, args.judge_model, timeout=args.timeout, headers=headers,
                            spaces=golden.spaces)

    if args.out:
        out = Path(args.out)
    else:
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
        out = Path("evals/results") / f"{stamp}-{_slug(args.model)}.json"

    existing = None
    done: set[str] = set()
    if args.resume and out.exists():
        existing = json.loads(out.read_text(encoding="utf-8"))
        if existing.get("meta", {}).get("suite_version") != golden.version:
            raise SystemExit(
                f"cannot resume {out}: result is golden v{existing.get('meta', {}).get('suite_version')}, "
                f"current is v{golden.version}"
            )
        for body in existing.get("suites", {}).values():
            for case in body.get("cases", []):
                done.add(case["id"])

    target_ids = args.cases if args.cases else [c.id for s in suites for c in golden.cases(s)]
    remaining = [cid for cid in target_ids if cid not in done]
    run_ids = remaining if remaining else ["__no_remaining_case__"]

    meta_extra = {
        "model": args.model,
        "adapter": args.adapter,
        "api_url": args.api_url if args.adapter == "openai" else args.ollama_url,
        "temperature": args.temperature,
        "file_temperature": args.file_temperature,
        "retries": args.retries,
        "retry_delay": args.retry_delay,
        "judge_model": args.judge_model,
        "judge_api_url": judge_url if args.judge_model else None,
        "judge_threshold": args.judge_threshold if args.judge_model else None,
        "judge_prompt_version": JUDGE_PROMPT_VERSION if args.judge_model else None,
        "filing_guard": args.filing_guard,
        "staged": args.staged,
    }

    def on_case(suite, result, partial_doc):
        merged = _merge_docs(existing, partial_doc, golden, suites)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(merged, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        judge_score = (result.get("judge") or {}).get("score")
        print(
            f"[{suite}] {result['id']} {'PASS' if result['passed'] else 'FAIL'} "
            f"score={result['score']:.3f} judge={judge_score if judge_score is not None else '—'} "
            f"latency={result.get('latency_ms', 0) / 1000:.2f}s",
            file=sys.stderr, flush=True,
        )

    doc = run_all(llm, golden, suites=suites, note=args.note, case_ids=run_ids,
                  judge=judge, judge_threshold=args.judge_threshold,
                  retries=args.retries, retry_delay=args.retry_delay,
                  on_case=on_case, meta_extra=meta_extra, filing_guard=args.filing_guard,
                  staged=args.staged)
    doc = _merge_docs(existing, doc, golden, suites)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(format_summary(doc))
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
