"""Compare candidate relevance (duplicate OR conflict), not final issue classification."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from specflow_detect.candidate_detection import candidate_score, detect_candidates


def evaluate(rows, method, threshold):
    counts = dict(TP=0, FP=0, FN=0, TN=0)
    details = []
    for row in rows:
        relevant = row["relation"] in {"duplicate", "conflict"}
        reqs = [{"requirement_id": "A", "text": row["text_a"]}, {"requirement_id": "B", "text": row["text_b"]}]
        selected = bool(detect_candidates(reqs, threshold, method=method))
        outcome = ("TP" if relevant else "FP") if selected else ("FN" if relevant else "TN")
        counts[outcome] += 1
        details.append({**row, "score": candidate_score(row["text_a"], row["text_b"], method), "outcome": outcome})
    tp, fp, fn = counts["TP"], counts["FP"], counts["FN"]
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    by_relation = {rel: {"total": sum(x["relation"] == rel for x in details),
                         "selected": sum(x["relation"] == rel and x["outcome"] in {"TP", "FP"} for x in details)}
                   for rel in ["duplicate", "conflict", "none"]}
    return {"method": method, "threshold": threshold, **counts, "precision": p, "recall": r,
            "f1": 2*p*r/(p+r) if p+r else 0.0, "by_relation": by_relation, "cases": details}


def load_pairs(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data["pairs"]
    if not rows:
        raise ValueError("dataset must contain pairs")
    seen = set()
    for row in rows:
        if not isinstance(row["case_id"], str) or row["case_id"] in seen:
            raise ValueError("unique string case_id required")
        seen.add(row["case_id"])
        if row["relation"] not in {"duplicate", "conflict", "none"}:
            raise ValueError("unknown relation")
        if not all(isinstance(row[k], str) for k in ["text_a", "text_b", "split", "category"]):
            raise ValueError("pair fields must be strings")
    return data, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path(__file__).resolve().parents[1]/"data/candidate_mcr4_pairs.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data, rows = load_pairs(args.dataset)
    results = []
    for split in ["all"] + sorted({r["split"] for r in rows}):
        subset = rows if split == "all" else [r for r in rows if r["split"] == split]
        for method in ["sequence", "token", "hybrid"]:
            for threshold in [0.60, 0.65, 0.70, 0.80]:
                report = {"split": split, "n": len(subset), **evaluate(subset, method, threshold)}
                results.append(report)
                print(f"{split:20} {method:8} t={threshold:.2f} TP={report['TP']} FP={report['FP']} FN={report['FN']} TN={report['TN']} P={report['precision']:.3f} R={report['recall']:.3f} F1={report['f1']:.3f}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"meta": data["meta"], "results": results}, indent=2)+"\n")


if __name__ == "__main__":
    main()
