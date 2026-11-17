#!/usr/bin/env python3
"""Run the detection chain on a set of requirements.

Examples
  # offline plumbing test (NO LLM - mock heuristic):
  python scripts/run_detection.py --gold data/week3_hand_tagged_set.json --client mock

  # real Week 4 run on the Week 3 hand-tagged set:
  export ANTHROPIC_API_KEY=...
  python scripts/run_detection.py --gold data/week3_hand_tagged_set.json --client anthropic \
      --out results/week4_run1.json

  # Week 5: Ali Aljasim's real extraction output + Khalid Kanaan's real candidate pairs, with a trace:
  python scripts/run_detection.py --requirements path/to/extraction_output.json \
      --pairs path/to/candidate_pairs.json --client anthropic --trace T05 --trace-out results/week5_e2e_run.md
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import sys
from pathlib import Path

from specflow_detect import constants as C
from specflow_detect.evaluation import load_gold, requirement_records
from specflow_detect.llm_client import make_client
from specflow_detect.pipeline import DetectConfig, Detector, load_pairs_file, load_requirements_file
from specflow_detect.report import write_e2e_trace
from specflow_detect.storage import FindingStore


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--gold", help="hand-tagged set JSON (requirements + stub candidate pairs are taken from it)")
    src.add_argument("--requirements", help="Ali Aljasim extraction output JSON (array of requirement records)")
    ap.add_argument("--pairs", help="Khalid Kanaan candidate pairs JSON (overrides the gold file's stub pairs)")
    ap.add_argument("--no-pairs", action="store_true", help="skip pair confirmation entirely")
    ap.add_argument("--client", choices=["mock", "anthropic"], default="mock")
    ap.add_argument("--model", help="model id (default: $SPECFLOW_MODEL or the built-in default)")
    ap.add_argument("--batch-size", type=int, default=8, help="requirements per call (planned range 5-10)")
    ap.add_argument("--pair-batch-size", type=int, default=6)
    ap.add_argument("--prompt", default=C.DEFAULT_DETECT_PROMPT)
    ap.add_argument("--out", default="results/run.json", help="run JSON (raw outputs, findings, stats)")
    ap.add_argument("--db", default="output/specflow_findings.db", help="SQLite store for Ahmed Kanaan's UI")
    ap.add_argument("--findings-json", default="output/findings.json", help="flat-file export for the UI")
    ap.add_argument("--call-log", default="results/call_log.jsonl")
    ap.add_argument("--trace", help="requirement id to trace end-to-end into a markdown file")
    ap.add_argument("--trace-out", default="results/week5_e2e_run.md")
    args = ap.parse_args()
    if args.prompt in C.ARCHIVED_DETECT_PROMPTS:
        print(f"note: {args.prompt} is archived (default is {C.DEFAULT_DETECT_PROMPT}); "
              "use it only to reproduce earlier results", file=sys.stderr)

    if args.gold:
        gold = load_gold(args.gold)
        requirements = requirement_records(gold)
        pairs = gold.get("candidate_pairs", [])
        label = args.gold
    else:
        requirements = load_requirements_file(args.requirements)
        pairs = []
        label = args.requirements
    if args.pairs:
        pairs = load_pairs_file(args.pairs)
    if args.no_pairs:
        pairs = []

    if not 5 <= args.batch_size <= 10:
        print(f"note: --batch-size {args.batch_size} is outside the planned 5-10 range", file=sys.stderr)
    client = make_client(args.client, args.model)
    if client.is_mock:
        print("=" * 78 + "\n MOCK RUN: keyword heuristics, NO LLM. Do not report these numbers as LLM results.\n" + "=" * 78)

    store = FindingStore(args.db)
    cfg = DetectConfig(batch_size=args.batch_size, pair_batch_size=args.pair_batch_size, prompt_file=args.prompt)
    detector = Detector(client, cfg, store=store, call_log_path=args.call_log)
    store.replace_requirements(requirements)          # so the API / UI can show requirement text next to findings
    result = detector.run(requirements, pairs, input_label=label)
    store.record_run("detection", result.to_dict())
    out = result.write_json(args.out)
    store.export_json(args.findings_json)

    s = result.stats
    print(f"run {result.run_id}  model={result.model}  prompt={result.prompt_version}")
    print(f"requirements: {s['requirements_checked']}/{s['requirements_total']} checked "
          f"(skipped empty {s['requirements_skipped_empty']}, heading {s['requirements_skipped_heading']}, "
          f"invalid {s['requirements_invalid']}, error {s['requirements_error']})")
    print(f"pairs:        {s['pairs_checked']}/{s['pairs_total']} checked (skipped {s['pairs_skipped']}, error {s['pairs_error']})")
    print(f"LLM calls: {s['llm_calls']} (retries {s['retries']})  latency mean {s['latency_s_mean']} s  tokens in/out {s['input_tokens']}/{s['output_tokens']}")
    print(f"findings: {s['accepted_findings']} accepted, {s['rejected_findings']} rejected by validator "
          f"(ungrounded-evidence rate {s['ungrounded_evidence_rate']})")
    if s["rejections_by_reason"]:
        print("rejections by reason:", s["rejections_by_reason"])
    print(f"wrote {out}, {args.findings_json}, {args.db}, {args.call_log}")

    if args.trace:
        p = write_e2e_trace(result.to_dict(), args.trace, requirements, args.trace_out, db_path=args.db, json_path=args.findings_json)
        print(f"wrote trace {p}")
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
