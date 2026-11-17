#!/usr/bin/env python3
"""Week 7: manual spot-check of duplicate/conflict relationships.

  # 1. build the review sheet from the store (or from a run JSON + Student A's requirements file)
  python scripts/spotcheck_pairs.py make --db output/specflow_findings.db --out results/week7_spotcheck.csv
  python scripts/spotcheck_pairs.py make --run results/week6_run.json --requirements path/to/A_output.json

  # 2. open the CSV, fill the `verdict` column (holds / does_not_hold / unsure) and `notes`

  # 3. score it
  python scripts/spotcheck_pairs.py score --sheet results/week7_spotcheck.csv --out results/week7_spotcheck_summary.json
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import json
from pathlib import Path

from specflow_detect.pipeline import load_requirements_file
from specflow_detect.spotcheck import build_sheet, read_sheet, score_sheet, write_sheet
from specflow_detect.storage import FindingStore


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make", help="build the spot-check sheet")
    mk.add_argument("--db", default="output/specflow_findings.db")
    mk.add_argument("--run", help="run JSON instead of the store (needs --requirements)")
    mk.add_argument("--requirements", help="Student A requirements JSON (used with --run)")
    mk.add_argument("--sample", type=int, default=10, help="unflagged pair findings to sample (all flagged ones are included)")
    mk.add_argument("--seed", type=int, default=7)
    mk.add_argument("--out", default="results/week7_spotcheck.csv")
    sc = sub.add_parser("score", help="score a filled sheet")
    sc.add_argument("--sheet", default="results/week7_spotcheck.csv")
    sc.add_argument("--out", default="results/week7_spotcheck_summary.json")
    args = ap.parse_args()

    if args.cmd == "make":
        if args.run:
            if not args.requirements:
                ap.error("--run needs --requirements")
            run = json.loads(Path(args.run).read_text(encoding="utf-8"))
            findings, reqs = run["findings"], load_requirements_file(args.requirements)
            if run.get("is_mock"):
                print("WARNING: this run is a MOCK run (no LLM); spot-check results would not be reportable.")
        else:
            st = FindingStore(args.db)
            findings, reqs = st.get_findings(), st.get_requirements()
            st.close()
        rows = build_sheet(findings, reqs, sample_unflagged=args.sample, seed=args.seed)
        out = write_sheet(rows, args.out)
        n_flagged = sum(1 for r in rows if r["auto_flags"])
        print(f"wrote {out}: {len(rows)} pair findings to review ({n_flagged} flagged by automated checks)")
        print("fill the 'verdict' column with: holds / does_not_hold / unsure, then run the 'score' command")
        return 0

    summary = score_sheet(read_sheet(args.sheet))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"reviewed {summary['reviewed']} of {summary['rows_in_sheet']}: relationship precision {summary['relationship_precision']}")
    print(f"failure rate flagged {summary['flagged_failure_rate']} vs unflagged {summary['unflagged_failure_rate']}")
    if summary["invalid_verdicts"]:
        print("invalid verdicts (use holds / does_not_hold / unsure):", summary["invalid_verdicts"])
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
