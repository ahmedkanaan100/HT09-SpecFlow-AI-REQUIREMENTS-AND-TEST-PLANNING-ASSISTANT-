#!/usr/bin/env python3
"""Week 10: one command for every number the milestone asks of detection.

  python scripts/evaluate_week10.py \
      --set adversarial results/evidence_week9/adversarial_detection.json data/week8_adversarial_set.json \
      --set groupsim    results/evidence_week9/groupsim_detection.json    data/group_eval_set_SIMULATED.json \
      --call-log results/evidence_week9/call_log.jsonl \
      --out results/evidence_week10/week10_metrics.json

For each set and for all sets pooled: precision / recall / F1 with a bootstrap 95% interval, Cohen's kappa
between the model's findings and the human labels per issue type, the unsupported-claims rate, a batch-log
audit, and every false positive and false negative for the error analysis. Latency percentiles come from the
call log (mock calls excluded). Nothing here calls a model: it reads files a run already wrote.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specflow_detect import metrics as M  # noqa: E402
from specflow_detect.evaluation import evaluate, load_gold  # noqa: E402


def read_calls(paths: list[str]) -> list[dict]:
    calls = []
    for p in paths:
        for line in Path(p).read_text(encoding="utf-8").splitlines():
            if line.strip():
                calls.append(json.loads(line))
    return calls


def measure(sets: list[tuple[str, dict, dict]], n_boot: int) -> dict:
    out, counts_all, grids = {"sets": {}}, {}, []
    for name, run, gold in sets:
        counts = M.unit_counts(run, gold, tag=name)
        grid = M.label_grid(run, gold, tag=name)
        rows, summary = evaluate(run, gold)
        counts_all.update(counts)
        grids.append(grid)
        out["sets"][name] = {
            "run_id": run["run_id"], "model": run["model"], "is_mock": run.get("is_mock", False),
            "prompt_version": run["prompt_version"], "requirements": len(gold["requirements"]),
            "labels": summary["n_gold_rows"],
            "prf": M.bootstrap_prf(counts, n_boot=n_boot),
            "per_issue_type": summary["per_issue_type"],
            "agreement": M.agreement([grid]),
            "unsupported_claims": M.unsupported_claims(run),
            "clean_requirements_flagged": summary["clean_requirements_flagged"],
            "batch_audit": M.audit_batches(run),
            "errors": [{k: r[k] for k in ("requirement_id", "related_requirement_id", "issue_type", "outcome",
                                          "confidence", "pred_evidence_quote", "gold_evidence_quote", "note")}
                       for r in rows if r["outcome"] != "TP"],
        }
    if len(sets) > 1:
        raw = sum(s["unsupported_claims"]["raw_findings"] for s in out["sets"].values())
        uns = sum(s["unsupported_claims"]["unsupported"] for s in out["sets"].values())
        out["pooled"] = {
            "sets": [n for n, *_ in sets],
            "requirements": sum(s["requirements"] for s in out["sets"].values()),
            "labels": sum(s["labels"] for s in out["sets"].values()),
            "prf": M.bootstrap_prf(counts_all, n_boot=n_boot),
            "agreement": M.agreement(grids),
            "unsupported_claims": {"raw_findings": raw, "unsupported": uns,
                                   "rate_proposed": round(uns / raw, 4) if raw else None, "rate_reaching_reviewer": 0.0},
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", nargs=3, action="append", metavar=("NAME", "RUN_JSON", "GOLD_JSON"), required=True)
    ap.add_argument("--call-log", action="append", default=[], help="call_log.jsonl for latency (repeatable)")
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    sets = [(n, json.loads(Path(r).read_text(encoding="utf-8")), load_gold(g)) for n, r, g in args.set]
    out = measure(sets, args.n_boot)
    calls = read_calls(args.call_log) if args.call_log else [c for _, run, _ in sets for c in run.get("calls", [])]
    out["latency"] = M.latency_distribution(calls)
    out["note"] = ("Intervals are percentile bootstrap over requirements and candidate pairs (seed fixed). "
                   "Kappa is computed on the unit x issue-type grid, so it rewards agreeing that a requirement is clean.")

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    def line(name, s):
        p = s["prf"]
        print(f"{name:12} P {p['precision']} {p['precision_ci95']}  R {p['recall']} {p['recall_ci95']}  "
              f"F1 {p['f1']}  kappa {s['agreement']['overall']['kappa']}  unsupported {s['unsupported_claims']['rate_proposed']}")
    for name, s in out["sets"].items():
        line(name, s)
    if "pooled" in out:
        line("POOLED", out["pooled"])
    lat = out["latency"]["all"]
    print(f"latency      {lat['calls']} live calls: p50 {lat['p50']} s, p90 {lat['p90']} s, p95 {lat['p95']} s, max {lat['max']} s")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
