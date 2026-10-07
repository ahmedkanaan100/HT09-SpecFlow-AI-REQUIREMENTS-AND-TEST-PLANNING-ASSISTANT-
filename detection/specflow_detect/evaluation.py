"""Gold-set loading and rough precision/recall.

Matching rule (deliberately simple so it can be checked by hand against the CSV):
  * single findings match on (requirement_id, issue_type)
  * pair findings match on (unordered pair, issue_type)
Evidence quotes are NOT part of the match; groundedness is measured separately by the validator
(ungrounded-evidence rate in the run stats).
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

from . import constants as C
from .validator import pair_label


def load_gold(path: str | Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def requirement_records(gold: dict) -> list[dict]:
    """Gold requirements in Ali Aljasim's extraction-output shape, with real offsets into the
    synthetic source document (requirements joined by a single newline)."""
    meta = gold["meta"]
    records, offset = [], 0
    for r in gold["requirements"]:
        text = r["text"]
        records.append(
            {
                "requirement_id": r["requirement_id"],
                "text": text,
                "source_doc": meta["source_doc"],
                "version": meta["version"],
                "page_section": "n/a",
                "char_start": offset,
                "char_end": offset + len(text),
            }
        )
        offset += len(text) + 1
    return records


def source_text(gold: dict) -> str:
    return "\n".join(r["text"] for r in gold["requirements"])


def _key(requirement_id: str, issue_type: str, related: str | None):
    if related:
        return ("pair", pair_label(requirement_id, related), issue_type)
    return ("single", requirement_id, issue_type)


def gold_keys(gold: dict) -> dict:
    out = {}
    for r in gold["requirements"]:
        for lab in r["labels"]:
            out[_key(r["requirement_id"], lab["issue_type"], lab.get("related_requirement_id"))] = {
                "quote": lab.get("evidence_quote", ""),
                "requirement_id": r["requirement_id"],
                "related": lab.get("related_requirement_id"),
            }
    return out


def pred_keys(findings: list[dict]) -> dict:
    out = {}
    for f in findings:
        out[_key(f["requirement_id"], f["issue_type"], f.get("related_requirement_id"))] = f
    return out


def _prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if (tp + fp) else None
    r = tp / (tp + fn) if (tp + fn) else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if (p is not None and r is not None) else None)
    rnd = lambda x: None if x is None else round(x, 4)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": rnd(p), "recall": rnd(r), "f1": rnd(f1)}


def evaluate(run: dict, gold: dict) -> tuple[list[dict], dict]:
    notes_by_req = {r["requirement_id"]: r.get("notes", "") for r in gold["requirements"]}
    gk, pk = gold_keys(gold), pred_keys(run["findings"])
    all_keys = sorted(set(gk) | set(pk))

    # for "possible type confusion" hints: wrong-type findings on the same requirement/pair
    gold_types, pred_types = defaultdict(set), defaultdict(set)
    for kind, unit, it in gk:
        gold_types[(kind, unit)].add(it)
    for kind, unit, it in pk:
        pred_types[(kind, unit)].add(it)

    rows = []
    for key in all_keys:
        kind, unit, it = key
        in_gold, in_pred = key in gk, key in pk
        outcome = "TP" if in_gold and in_pred else ("FN" if in_gold else "FP")
        note = ""
        if outcome == "FN" and pred_types[(kind, unit)] - gold_types[(kind, unit)]:
            note = f"possible type confusion: model said {sorted(pred_types[(kind, unit)] - gold_types[(kind, unit)])}"
        if outcome == "FP" and gold_types[(kind, unit)] - pred_types[(kind, unit)]:
            note = f"possible type confusion: gold says {sorted(gold_types[(kind, unit)] - pred_types[(kind, unit)])}"
        f = pk.get(key)
        g = gk.get(key)
        rid = (g or {}).get("requirement_id") or f["requirement_id"]
        related = (g or {}).get("related") or (f or {}).get("related_requirement_id")
        gold_note = notes_by_req.get(rid, "")
        if "BORDERLINE" in gold_note:
            note = (note + " | " if note else "") + "gold note: borderline call"
        rows.append(
            {
                "model": run["model"],
                "prompt_version": run["prompt_version"],
                "requirement_id": rid,
                "related_requirement_id": related or "",
                "issue_type": it,
                "outcome": outcome,
                "in_gold": int(in_gold),
                "in_pred": int(in_pred),
                "confidence": "" if not f else f["confidence"],
                "pred_evidence_quote": "" if not f else f["evidence_quote"],
                "gold_evidence_quote": "" if not g else g["quote"],
                "note": note,
            }
        )

    tp = sum(r["outcome"] == "TP" for r in rows)
    fp = sum(r["outcome"] == "FP" for r in rows)
    fn = sum(r["outcome"] == "FN" for r in rows)
    per_type = {}
    for it in C.ISSUE_TYPES:
        sub = [r for r in rows if r["issue_type"] == it]
        per_type[it] = _prf(
            sum(r["outcome"] == "TP" for r in sub), sum(r["outcome"] == "FP" for r in sub), sum(r["outcome"] == "FN" for r in sub)
        )
    labelled = {r["requirement_id"] for r in gold["requirements"] if r["labels"]}
    in_pair = {x for (k, u, _t) in gk if k == "pair" for x in u.split("~")}
    clean_ids = [r["requirement_id"] for r in gold["requirements"] if r["requirement_id"] not in labelled and r["requirement_id"] not in in_pair]
    flagged_clean = sorted({f["requirement_id"] for f in run["findings"] if f["requirement_id"] in clean_ids})

    summary = {
        "model": run["model"],
        "is_mock": run.get("is_mock", False),
        "prompt_version": run["prompt_version"],
        "run_id": run["run_id"],
        "n_requirements": len(gold["requirements"]),
        "n_gold_rows": len(gk),
        "n_pred_rows": len(pk),
        "overall": _prf(tp, fp, fn),
        "per_issue_type": per_type,
        "clean_requirements": clean_ids,
        "clean_requirements_flagged": flagged_clean,
        "ungrounded_evidence_rate": run["stats"].get("ungrounded_evidence_rate"),
        "rejected_findings": run["stats"].get("rejected_findings"),
        "caveat": "Rough baseline on a small personal set (noisy: 3-5 rows per issue type). Re-measure on the group dataset in Week 6.",
    }
    return rows, summary


CSV_COLUMNS = [
    "model", "prompt_version", "requirement_id", "related_requirement_id", "issue_type", "outcome",
    "in_gold", "in_pred", "confidence", "pred_evidence_quote", "gold_evidence_quote", "note",
]


def write_eval_csv(rows: list[dict], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return out


def write_gold_csv(gold: dict, path: str | Path) -> Path:
    """Human-friendly copy of the hand-tagged set (opens in Excel/Sheets)."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["requirement_id", "category", "text", "labels", "evidence_quotes", "related", "notes"])
        for r in gold["requirements"]:
            labs = r["labels"]
            w.writerow(
                [
                    r["requirement_id"], r["category"], r["text"],
                    "; ".join(l["issue_type"] for l in labs) or "clean",
                    " | ".join(l["evidence_quote"] for l in labs),
                    "; ".join(l["related_requirement_id"] for l in labs if l.get("related_requirement_id")),
                    r.get("notes", ""),
                ]
            )
    return out
