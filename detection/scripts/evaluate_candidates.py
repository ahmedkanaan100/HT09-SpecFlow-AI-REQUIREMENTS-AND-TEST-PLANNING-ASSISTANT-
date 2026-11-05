"""Candidate screening only: synthetic examples, not team LLM evaluation."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from specflow_detect.candidate_detection import detect_candidates, similarity_score


def evaluate(rows, threshold):
    counts = dict(TP=0, FP=0, FN=0, TN=0)
    details = []
    for row in rows:
        reqs = [{"requirement_id": "A", "text": row["text_a"]}, {"requirement_id": "B", "text": row["text_b"]}]
        selected = bool(detect_candidates(reqs, threshold))
        outcome = ("TP" if row["duplicate"] else "FP") if selected else ("FN" if row["duplicate"] else "TN")
        counts[outcome] += 1
        details.append({**row, "similarity": similarity_score(row["text_a"], row["text_b"]), "outcome": outcome})
    tp, fp, fn = counts["TP"], counts["FP"], counts["FN"]
    return {"threshold": threshold, **counts, "precision": tp/(tp+fp) if tp+fp else None, "recall": tp/(tp+fn) if tp+fn else None, "cases": details}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = Path(__file__).resolve().parents[1] / "data/candidate_week9_pairs.json"
    rows = json.loads(data.read_text())
    results = [evaluate(rows, t) for t in [0.60, 0.65, 0.70, 0.80]]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"scope": "12 synthetic duplicate-screening pairs; not a representative benchmark or LLM evaluation", "results": results}, indent=2)+"\n")
    print("Student B — candidate threshold evaluation (12 synthetic pairs)")
    print("Threshold  TP  FP  FN  TN  Precision  Recall")
    for r in results:
        print(f"{r['threshold']:.2f}       {r['TP']:2}  {r['FP']:2}  {r['FN']:2}  {r['TN']:2}  {r['precision']:.3f}      {r['recall']:.3f}")
    for r in results:
        if r["threshold"] == 0.65:
            print("At 0.65:")
            for case in r["cases"]:
                if case["outcome"] in ["FP", "FN"]:
                    print(f"  {case['outcome']}: {case['case']} (score {case['similarity']})")
