"""Week 10 rubric scoring pass: blind sheets for two raters, and the comparison afterwards.

  rows_from_files   rebuild rubric rows from the JSON a run already saved (testgen + detection + gold), so the
                    pass does not need the run's SQLite store; carries preconditions and steps, which a rater
                    needs to judge "concrete"
  draw_sample       a reproducible sample: fixed seed, worked examples left out, minimum quotas for the cases
                    the rubric is known to get wrong (stacked requirements) and for marked assumptions
  blind_rows        what a rater sees: the requirement, the finding and the test, nothing computed
  compare_raters    quadratic-weighted kappa per dimension, exact / within-one shares, the items to adjudicate,
                    and how the agreed human score differs from the rule-based suggestion
"""
from __future__ import annotations

import random
from collections import Counter

from .metrics import weighted_kappa
from .rubric import DIMENSIONS, SHEET_COLUMNS, signals_for

BLIND_COLUMNS = ["item", "test_case_id", "requirement_text", "issue_type", "finding_evidence", "test_title",
                 "preconditions", "steps", "expected_result",
                 "rater_verifies", "rater_concrete", "rater_measurable", "rater_comment"]
WORKED_EXAMPLES = ("TC-AD13-1", "TC-AD13-2", "TC-AD01-1", "TC-AD14-2")   # printed with answers in the guide


def rows_from_files(testgen: dict, detection: dict, gold: dict, sheet: str = "", stacked_fix: bool = True) -> list[dict]:
    reqs = {r["requirement_id"]: r["text"] for r in gold["requirements"]}
    findings = {f["finding_id"]: f for f in detection["findings"]}
    per_req = Counter(f["requirement_id"] for f in detection["findings"] if not f.get("related_requirement_id"))
    rows = []
    for t in testgen["test_cases"]:
        fnd = findings.get(t["finding_id"]) if t.get("finding_id") else None
        text = reqs.get(t["requirement_id"], "")
        traceable = t["requirement_id"] in reqs and (not t.get("finding_id") or fnd is not None)
        stacked = per_req[t["requirement_id"]] >= 2
        sig = signals_for(t, text, fnd, traceable=traceable, stacked=stacked and stacked_fix)
        row = {**dict.fromkeys(SHEET_COLUMNS, ""), **sig.to_row()}
        row.update({"requirement_text": text, "issue_type": (fnd or {}).get("issue_type", ""),
                    "test_title": t.get("title", ""), "expected_result": t.get("expected_result", ""),
                    "finding_evidence": (fnd or {}).get("evidence_quote", ""),
                    "preconditions": " | ".join(t.get("preconditions") or []),
                    "steps": " | ".join(f"{i}. {s}" for i, s in enumerate(t.get("steps") or [], 1)),
                    "sheet": sheet, "stacked": int(stacked)})
        rows.append(row)
    return rows


def draw_sample(rows: list[dict], n: int = 30, seed: int = 10, exclude=WORKED_EXAMPLES,
                min_stacked: int = 4, min_assumed: int = 4) -> list[dict]:
    """Stacked and assumption quotas first, then the rest proportional to each sheet's share."""
    rng = random.Random(seed)
    pool = sorted((r for r in rows if r["test_case_id"] not in set(exclude)), key=lambda r: r["test_case_id"])
    picked: list[dict] = []

    def take(cands, k):
        cands = [c for c in cands if c not in picked]
        rng.shuffle(cands)
        picked.extend(cands[:max(0, k)])

    take([r for r in pool if r["stacked"]], min_stacked)
    take([r for r in pool if r["assumption_marked"]], min_assumed - sum(1 for r in picked if r["assumption_marked"]))
    sheets = Counter(r["sheet"] for r in pool)
    remaining = n - len(picked)
    for i, (sheet, cnt) in enumerate(sorted(sheets.items())):
        quota = round(n * cnt / len(pool)) - sum(1 for r in picked if r["sheet"] == sheet)
        if i == len(sheets) - 1:
            quota = n - len(picked)
        take([r for r in pool if r["sheet"] == sheet], min(quota, remaining))
        remaining = n - len(picked)
    rng.shuffle(picked)
    return picked


def blind_rows(sample: list[dict]) -> list[dict]:
    return [{**{c: r.get(c, "") for c in BLIND_COLUMNS}, "item": i} for i, r in enumerate(sample, 1)]


def _scores(rows, prefix):
    out = {}
    for r in rows:
        vals = [str(r.get(f"{prefix}_{d}", "")).strip() for d in DIMENSIONS]
        if all(v.isdigit() and 1 <= int(v) <= 5 for v in vals):
            out[r["test_case_id"]] = [int(v) for v in vals]
    return out


def compare_raters(a_rows: list[dict], b_rows: list[dict], key_rows: list[dict] | None = None) -> dict:
    """Two blind sheets (rater_* columns) -> agreement; with the key (suggested_* columns), human vs rule."""
    a, b = _scores(a_rows, "rater"), _scores(b_rows, "rater")
    both = sorted(set(a) & set(b))
    out = {"items_scored_by_both": len(both), "dimensions": {}, "to_adjudicate": []}
    for i, d in enumerate(DIMENSIONS):
        x, y = [a[t][i] for t in both], [b[t][i] for t in both]
        out["dimensions"][d] = {
            "weighted_kappa": weighted_kappa(x, y),
            "exact": round(sum(p == q for p, q in zip(x, y)) / len(both), 4) if both else None,
            "within_one": round(sum(abs(p - q) <= 1 for p, q in zip(x, y)) / len(both), 4) if both else None,
        }
    for t in both:
        gaps = {d: (a[t][i], b[t][i]) for i, d in enumerate(DIMENSIONS) if abs(a[t][i] - b[t][i]) >= 2}
        if gaps:
            out["to_adjudicate"].append({"test_case_id": t, **gaps})
    if key_rows:
        sug = _scores(key_rows, "suggested")
        agreed = {t: [(a[t][i] + b[t][i]) / 2 for i in range(len(DIMENSIONS))] for t in both}
        out["human_vs_suggested"] = {
            d: {"mean_human": round(sum(agreed[t][i] for t in agreed if t in sug) / max(1, sum(1 for t in agreed if t in sug)), 2),
                "mean_suggested": round(sum(sug[t][i] for t in agreed if t in sug) / max(1, sum(1 for t in agreed if t in sug)), 2)}
            for i, d in enumerate(DIMENSIONS)
        }
    return out
