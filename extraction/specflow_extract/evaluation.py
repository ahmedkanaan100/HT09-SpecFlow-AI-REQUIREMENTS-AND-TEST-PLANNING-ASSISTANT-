"""Score extraction output against a hand-labelled gold set (docs/gold_set.json format).

Matching rule (from the gold file): a predicted requirement is correct if its whitespace-normalized verbatim
text equals a gold text, or its offsets match exactly. Gold with no match = missed; a prediction that overlaps
a gold span without matching it = wrong boundary; a prediction that matches a listed non-requirement, or
nothing, = false positive.
"""
from __future__ import annotations

import re


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _overlaps(a: dict, b: dict) -> bool:
    return a["char_start"] < b["char_end"] and b["char_start"] < a["char_end"]


def evaluate(records: list[dict], gold: dict) -> dict:
    gold_reqs = gold["requirements"]
    non_reqs = gold.get("non_requirements", [])
    matched_gold: dict[str, str] = {}
    rows = []
    for r in records:
        span = {"char_start": r["char_start"], "char_end": r["char_end"]}
        verbatim = r.get("source_text", r["text"])
        hit = next((g for g in gold_reqs if g["gold_id"] not in matched_gold and (
            _norm(g["text"]) == _norm(verbatim) or (g["char_start"], g["char_end"]) == (span["char_start"], span["char_end"]))), None)
        if hit:
            matched_gold[hit["gold_id"]] = r["requirement_id"]
            rows.append({"requirement_id": r["requirement_id"], "outcome": "correct", "gold_id": hit["gold_id"], "text": verbatim})
            continue
        over = next((g for g in gold_reqs if _overlaps(g, span)), None)
        if over:
            rows.append({"requirement_id": r["requirement_id"], "outcome": "wrong_boundary", "gold_id": over["gold_id"],
                         "text": verbatim, "gold_text": over["text"]})
        else:
            trap = next((n for n in non_reqs if _overlaps(n, span) or _norm(n["text"]) == _norm(verbatim)), None)
            rows.append({"requirement_id": r["requirement_id"], "outcome": "false_positive", "text": verbatim,
                         "non_requirement": trap["note"] if trap else None})
    missed = [{"gold_id": g["gold_id"], "outcome": "missed", "text": g["text"], "note": g.get("note", "")}
              for g in gold_reqs if g["gold_id"] not in matched_gold]
    tp = len(matched_gold)
    n_pred, n_gold = len(records), len(gold_reqs)
    precision = tp / n_pred if n_pred else 0.0
    recall = tp / n_gold if n_gold else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "gold_file_doc": gold.get("source_document"),
        "predicted": n_pred, "gold": n_gold, "correct": tp,
        "wrong_boundary": sum(r["outcome"] == "wrong_boundary" for r in rows),
        "false_positive": sum(r["outcome"] == "false_positive" for r in rows),
        "missed": len(missed),
        "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
        "details": rows + missed,
    }
