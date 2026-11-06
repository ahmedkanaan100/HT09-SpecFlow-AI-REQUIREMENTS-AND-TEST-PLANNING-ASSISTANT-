#!/usr/bin/env python3
"""Score requirement segmentation against hand-labelled gold sets (docs/gold_set.json format).

  # one document
  python scripts/evaluate.py --doc ../docs/sample_srs.txt --gold ../docs/gold_set.json

  # a dataset: every *.json gold file under DIR (recursively); each names its document in "source_document",
  # resolved next to the gold file, then in --docs-dir
  python scripts/evaluate.py --dataset ../data/eval_set/ [--docs-dir ../data/eval_set/docs] --out results/seg_eval.json

Strict = exact span (or whitespace-normalized text) match. Lenient = span IoU >= 0.5, one-to-one. The headline
number is strict micro F1 over all documents. See docs/segmentation_eval.md.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specflow_extract import ExtractionError, extract_file  # noqa: E402
from specflow_extract.evaluation import evaluate, lenient_matches, summarize  # noqa: E402


def score(doc: Path, gold: dict) -> dict:
    res = extract_file(doc)
    rep = evaluate(res.records, gold)
    rep["lenient"] = lenient_matches(res.records, gold)
    rep["document"] = str(doc)
    return rep


def find_doc(gold_path: Path, gold: dict, docs_dir: Path | None) -> Path | None:
    name = gold.get("source_document")
    if not name:
        return None
    for base in (gold_path.parent, docs_dir):
        if base and (base / name).is_file():
            return base / name
    return None


def print_doc(rep: dict, verbose: bool) -> None:
    print(f"{Path(rep['document']).name}: predicted {rep['predicted']}, gold {rep['gold']}, correct {rep['correct']}, "
          f"wrong boundary {rep['wrong_boundary']}, false positive {rep['false_positive']}, missed {rep['missed']}  "
          f"P {rep['precision']} R {rep['recall']} F1 {rep['f1']}")
    if verbose:
        for d in rep["details"]:
            if d["outcome"] != "correct":
                print(f"    {d['outcome']:15} {d.get('gold_id', ''):5} {d['text']!r}"
                      + (f"  (gold: {d['gold_text']!r})" if "gold_text" in d else ""))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doc")
    ap.add_argument("--gold")
    ap.add_argument("--dataset", help="folder of gold JSON files")
    ap.add_argument("--docs-dir", help="where the documents are, if not next to the gold files")
    ap.add_argument("--out", help="write the full report as JSON")
    ap.add_argument("-q", "--quiet", action="store_true", help="no per-error lines")
    args = ap.parse_args()

    per_doc, problems = [], []
    if args.dataset:
        for gp in sorted(Path(args.dataset).rglob("*.json")):
            try:
                gold = json.loads(gp.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                problems.append(f"{gp}: not JSON ({exc})")
                continue
            if not isinstance(gold, dict) or "requirements" not in gold:
                continue                                    # not a gold file (e.g. a manifest)
            doc = find_doc(gp, gold, Path(args.docs_dir) if args.docs_dir else None)
            if doc is None:
                problems.append(f"{gp}: document {gold.get('source_document')!r} not found")
                continue
            try:
                per_doc.append(score(doc, gold))
            except ExtractionError as exc:
                problems.append(f"{doc}: {exc}")
    elif args.doc and args.gold:
        per_doc.append(score(Path(args.doc), json.loads(Path(args.gold).read_text(encoding="utf-8"))))
    else:
        ap.error("give --doc and --gold, or --dataset")

    for rep in per_doc:
        print_doc(rep, not args.quiet)
    for p in problems:
        print(f"SKIPPED {p}", file=sys.stderr)
    summary = summarize(per_doc)
    s, l = summary["strict"], summary["lenient_iou_0_5"]
    print(f"\n{summary['documents']} document(s), {summary['gold']} gold requirements: "
          f"strict P {s['precision']} R {s['recall']} F1 {s['f1']} | lenient F1 {l['f1']} | macro F1 {summary['macro_f1']}")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps({"summary": summary, "skipped": problems, "documents": per_doc},
                                             indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if problems and not per_doc else 0


if __name__ == "__main__":
    raise SystemExit(main())
