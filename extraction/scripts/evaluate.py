#!/usr/bin/env python3
"""Extract a document and score it against a gold set.

  python scripts/evaluate.py --doc ../docs/sample_srs.txt --gold ../docs/gold_set.json [--out results/eval.json]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specflow_extract import extract_file  # noqa: E402
from specflow_extract.evaluation import evaluate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc", required=True)
    ap.add_argument("--gold", required=True)
    ap.add_argument("--out", help="write the full report as JSON")
    args = ap.parse_args()

    res = extract_file(args.doc)
    gold = json.loads(Path(args.gold).read_text(encoding="utf-8"))
    rep = evaluate(res.records, gold)
    print(f"{res.source_doc}: predicted {rep['predicted']}, gold {rep['gold']}, correct {rep['correct']}, "
          f"wrong boundary {rep['wrong_boundary']}, false positive {rep['false_positive']}, missed {rep['missed']}")
    print(f"precision {rep['precision']}  recall {rep['recall']}  F1 {rep['f1']}")
    for d in rep["details"]:
        if d["outcome"] != "correct":
            print(f"  {d['outcome']:15} {d.get('gold_id', ''):4} {d['text']!r}" + (f"  (gold: {d['gold_text']!r})" if "gold_text" in d else ""))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
