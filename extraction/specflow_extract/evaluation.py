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


# ------------------------------------------------------------------------------------------- dataset (Week 8/9)
def span_iou(a: dict, b: dict) -> float:
    inter = max(0, min(a["char_end"], b["char_end"]) - max(a["char_start"], b["char_start"]))
    union = max(a["char_end"], b["char_end"]) - min(a["char_start"], b["char_start"])
    return inter / union if union else 0.0


def lenient_matches(records: list[dict], gold: dict, threshold: float = 0.5) -> int:
    """Gold requirements matched by a prediction with span IoU >= threshold (one-to-one, greedy by IoU).
    Separates "found it, boundary slightly off" from "missed it"."""
    pairs = sorted(((span_iou(r, g), i, j) for i, r in enumerate(records) for j, g in enumerate(gold["requirements"])),
                   reverse=True)
    used_r, used_g = set(), set()
    for iou, i, j in pairs:
        if iou < threshold:
            break
        if i not in used_r and j not in used_g:
            used_r.add(i)
            used_g.add(j)
    return len(used_g)


def _prf(tp: int, n_pred: int, n_gold: int) -> dict:
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def summarize(per_doc: list[dict]) -> dict:
    """Micro-averaged totals over documents (each per_doc item is an evaluate() report plus 'lenient')."""
    tot = {k: sum(d[k] for d in per_doc) for k in ("predicted", "gold", "correct", "wrong_boundary",
                                                    "false_positive", "missed", "lenient")}
    strict = _prf(tot["correct"], tot["predicted"], tot["gold"])
    lenient = _prf(tot["lenient"], tot["predicted"], tot["gold"])
    macro_f1 = round(sum(d["f1"] for d in per_doc) / len(per_doc), 3) if per_doc else 0.0
    return {"documents": len(per_doc), **tot, "strict": strict, "lenient_iou_0_5": lenient, "macro_f1": macro_f1}
