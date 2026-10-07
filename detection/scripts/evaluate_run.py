#!/usr/bin/env python3
"""Rough precision/recall of a run against the hand-tagged set (Week 4 starting point, not final accuracy).

  python scripts/evaluate_run.py --run results/week4_run1.json --gold data/week3_hand_tagged_set.json \
      --out results/week4_eval.csv

The CSV has one row per (requirement, issue_type) in gold or prediction with TP / FP / FN, so every
number in the summary can be re-counted by hand.
"""
import _bootstrap  # noqa: F401

import argparse
import json
from pathlib import Path

from specflow_detect.evaluation import evaluate, load_gold, write_eval_csv


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--gold", default="data/week3_hand_tagged_set.json")
    ap.add_argument("--out", default="results/week4_eval.csv")
    ap.add_argument("--summary", help="summary JSON path (default: next to --out, *_summary.json)")
    args = ap.parse_args()

    run = json.loads(Path(args.run).read_text(encoding="utf-8"))
    gold = load_gold(args.gold)
    rows, summary = evaluate(run, gold)
    write_eval_csv(rows, args.out)
    summary_path = Path(args.summary) if args.summary else Path(args.out).with_name(Path(args.out).stem + "_summary.json")
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    if summary["is_mock"]:
        print("MOCK RUN: these numbers are for plumbing checks only, not LLM results.")
    o = summary["overall"]
    print(f"model={summary['model']} prompt={summary['prompt_version']}")
    print(f"overall: precision={o['precision']} recall={o['recall']} f1={o['f1']}  (TP {o['tp']}, FP {o['fp']}, FN {o['fn']}) "
          f"over {summary['n_gold_rows']} gold rows / {summary['n_pred_rows']} predicted rows")
    for it, m in summary["per_issue_type"].items():
        print(f"  {it:20s} P={m['precision']} R={m['recall']}  (TP {m['tp']}, FP {m['fp']}, FN {m['fn']})")
    print(f"clean requirements flagged: {summary['clean_requirements_flagged'] or 'none'}   "
          f"ungrounded-evidence rate: {summary['ungrounded_evidence_rate']}")
    print(f"wrote {args.out} and {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
