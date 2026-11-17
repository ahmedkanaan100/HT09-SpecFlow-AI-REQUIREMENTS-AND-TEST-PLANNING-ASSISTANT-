#!/usr/bin/env python3
"""Week 8: build (and later score) the test-case quality rubric sheet.

  # make the sheet from a run
  python scripts/make_rubric_sheet.py --db output/week9/adversarial.db --out results/evidence_week9/adversarial_rubric.csv

  # after filling in the reviewer_* columns, read it back
  python scripts/make_rubric_sheet.py --score results/evidence_week9/adversarial_rubric.csv

The sheet carries the requirement, the finding and the test side by side, the objective signals, a suggested
1-5 per dimension (rule-based prefill, see docs/test_quality_rubric.md) and empty reviewer columns. The
reviewer's score always wins; --score reports both and how far apart they are.
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import csv
import json
from pathlib import Path

from specflow_detect.rubric import DIMENSIONS, SHEET_COLUMNS, signals_for, summarize
from specflow_detect.storage import FindingStore

ROOT = Path(__file__).resolve().parents[1]


def build(db: Path, limit: int | None = None) -> list[dict]:
    store = FindingStore(db)
    reqs = {r["requirement_id"]: r for r in store.get_requirements()}
    findings = {f["finding_id"]: f for f in store.get_findings()}
    per_req = {}
    for f in findings.values():
        if not f.get("related_requirement_id"):
            per_req[f["requirement_id"]] = per_req.get(f["requirement_id"], 0) + 1
    rows = []
    for t in store.get_test_cases():
        req = reqs.get(t["requirement_id"])
        fnd = findings.get(t["finding_id"]) if t["finding_id"] else None
        traceable = req is not None and (t["finding_id"] is None or fnd is not None)
        sig = signals_for(t, (req or {}).get("text", ""), fnd, traceable=traceable,
                          stacked=per_req.get(t["requirement_id"], 0) >= 2)
        row = {**dict.fromkeys(SHEET_COLUMNS, ""), **sig.to_row()}
        row["requirement_text"] = (req or {}).get("text", "")
        row["issue_type"] = (fnd or {}).get("issue_type", "")
        row["test_title"] = t.get("title", "")
        row["expected_result"] = t.get("expected_result", "")
        rows.append(row)
        if limit and len(rows) >= limit:
            break
    store.close()
    return rows


def write(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_scored(path: Path) -> list[dict]:
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    for r in rows:
        for prefix in ("suggested", "reviewer"):
            for d in DIMENSIONS:
                k = f"{prefix}_{d}"
                v = (r.get(k) or "").strip()
                r[k] = int(v) if v.isdigit() else None
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="store written by the run (e.g. output/week9/adversarial.db)")
    ap.add_argument("--out", default="results/evidence_week9/rubric_sheet.csv")
    ap.add_argument("--limit", type=int, help="first N tests only")
    ap.add_argument("--score", metavar="CSV", help="read back a filled sheet and report the distribution")
    ap.add_argument("--summary-json", help="also write the summary as JSON")
    # Week 10 scoring pass
    ap.add_argument("--from-run", nargs=4, action="append", metavar=("NAME", "TESTGEN_JSON", "DETECTION_JSON", "GOLD_JSON"),
                    help="build rows from a run's saved JSON instead of its store (repeatable)")
    ap.add_argument("--blind-dir", help="with --from-run: write a blind sample for two raters into this folder")
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--seed", type=int, default=10)
    ap.add_argument("--compare", nargs=2, metavar=("RATER_A_CSV", "RATER_B_CSV"), help="agreement between two raters")
    ap.add_argument("--key", help="with --compare: the sample key (suggested scores) to compare humans against")
    args = ap.parse_args()

    if args.compare:
        from specflow_detect.rubric_pass import compare_raters
        load = lambda p: list(csv.DictReader(Path(p).open(encoding="utf-8-sig")))
        out = compare_raters(load(args.compare[0]), load(args.compare[1]), load(args.key) if args.key else None)
        print(json.dumps(out, indent=2))
        if args.summary_json:
            Path(args.summary_json).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        return 0

    if args.from_run:
        from specflow_detect.rubric_pass import BLIND_COLUMNS, blind_rows, draw_sample, rows_from_files
        rows = []
        for name, tg, det, gold in args.from_run:
            ld = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
            rows += rows_from_files(ld(tg), ld(det), ld(gold), sheet=name)
        cols = SHEET_COLUMNS + ["sheet", "stacked", "finding_evidence", "preconditions", "steps"]
        if args.blind_dir:
            sample = draw_sample(rows, n=args.sample, seed=args.seed)
            d = Path(args.blind_dir)
            d.mkdir(parents=True, exist_ok=True)
            blind = blind_rows(sample)
            for rater in ("rater_A", "rater_B"):
                with (d / f"{rater}.csv").open("w", newline="", encoding="utf-8-sig") as fh:
                    w = csv.DictWriter(fh, fieldnames=BLIND_COLUMNS, lineterminator="\n")
                    w.writeheader()
                    w.writerows(blind)
            with (d / "sample_key.csv").open("w", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
                w.writeheader()
                w.writerows(sample)
            print(f"{d}: rater_A.csv, rater_B.csv ({len(sample)} tests, no suggested scores), sample_key.csv "
                  f"(seed {args.seed}; {sum(r['stacked'] for r in sample)} stacked, "
                  f"{sum(r['assumption_marked'] for r in sample)} with a marked assumption)")
            return 0
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        with Path(args.out).open("w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        s = summarize(rows, "suggested")
        print(f"{args.out}: {len(rows)} tests; suggested mean " +
              ", ".join(f"{d} {s[d]['mean']}" for d in DIMENSIONS) + f"; total {s['total']['mean']}")
        if args.summary_json:
            Path(args.summary_json).write_text(json.dumps({"sheet": args.out, "tests": len(rows), "suggested": s},
                                                          indent=2) + "\n", encoding="utf-8")
        return 0

    if args.score:
        rows = read_scored(Path(args.score))
        sug, rev = summarize(rows, "suggested"), summarize(rows, "reviewer")
        out = {"sheet": args.score, "tests": len(rows), "suggested": sug, "reviewer": rev}
        both = [r for r in rows if all(r.get(f"reviewer_{d}") is not None for d in DIMENSIONS)]
        if both:
            diffs = [sum(r[f"reviewer_{d}"] for d in DIMENSIONS) - sum(r[f"suggested_{d}"] for d in DIMENSIONS)
                     for r in both if all(r.get(f"suggested_{d}") is not None for d in DIMENSIONS)]
            exact = sum(1 for r in both if all(r.get(f"reviewer_{d}") == r.get(f"suggested_{d}") for d in DIMENSIONS))
            out["agreement"] = {"scored_by_reviewer": len(both), "exact_match_all_three": exact,
                                "mean_total_difference": round(sum(diffs) / len(diffs), 2) if diffs else None,
                                "within_1_point_total": sum(1 for d in diffs if abs(d) <= 1)}
        print(json.dumps(out, indent=2))
        if args.summary_json:
            Path(args.summary_json).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        if rev["scored"] == 0:
            print("\nNo reviewer scores yet: fill reviewer_verifies / reviewer_concrete / reviewer_measurable.")
        return 0

    if not args.db:
        ap.error("--db is required unless --score is used")
    rows = build(Path(args.db), args.limit)
    if not rows:
        print("no test cases in that store")
        return 1
    write(rows, Path(args.out))
    s = summarize(rows, "suggested")
    print(f"{args.out}: {len(rows)} tests, reviewer columns empty")
    for d in DIMENSIONS:
        print(f"  suggested {d:11} mean {s[d]['mean']}  distribution {s[d]['distribution']}")
    print(f"  suggested total      mean {s['total']['mean']} / {s['total']['max_possible']}  "
          f"({s['total']['at_or_above_12']} at 12+, {s['total']['below_9']} below 9)")
    if args.summary_json:
        Path(args.summary_json).write_text(json.dumps({"sheet": args.out, "tests": len(rows), "suggested": s},
                                                      indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
