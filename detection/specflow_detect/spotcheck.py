"""Week 7: does a claimed relationship between two requirements hold up?

The validator (Week 5) proves a pair finding is *grounded*: its quote is verbatim, the pair came from
Student B's candidate list, the type is allowed. It cannot prove the *relationship* is real, because
"these two requirements conflict" is a judgement. This module adds the two things that can:

1. Automated relationship checks (cheap, run on every pair finding). They never delete a finding;
   they raise flags that put the finding at the top of the manual spot-check:
     numbers_differ            duplicate_meaning, but the two texts state different numbers. By the
                               Defining Terms rule a stricter threshold is NOT a duplicate.
     no_numbers_or_negation    potential_conflict, but neither text has a number or a negation that
                               could contradict the other (contradictions usually need one of them).
     no_shared_terms           the two texts share almost no content words (overlap < 0.1).
     explanation_omits_related the explanation never mentions the other requirement's id.
     low_confidence            model confidence below 0.70.

2. A manual spot-check sheet (CSV, opens in Excel/Sheets): every flagged pair finding plus a seeded
   random sample of the unflagged ones, with both texts side by side and an empty `verdict` column
   (holds / does_not_hold / unsure). `score_sheet` turns the filled sheet into a relationship-precision
   figure and shows whether the flags actually predict failures.
"""
from __future__ import annotations

import csv
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import constants as C

F_NUMBERS_DIFFER = "numbers_differ"
F_NO_CONTRADICTION_CUE = "no_numbers_or_negation"
F_NO_SHARED_TERMS = "no_shared_terms"
F_EXPLANATION_OMITS_RELATED = "explanation_omits_related"
F_LOW_CONFIDENCE = "low_confidence"
RELATIONSHIP_FLAGS = (F_NUMBERS_DIFFER, F_NO_CONTRADICTION_CUE, F_NO_SHARED_TERMS, F_EXPLANATION_OMITS_RELATED, F_LOW_CONFIDENCE)

VERDICTS = ("holds", "does_not_hold", "unsure")
SHEET_COLUMNS = (
    "finding_id", "issue_type", "requirement_id", "related_requirement_id", "requirement_text", "related_text",
    "evidence_quote", "confidence", "explanation", "auto_flags", "verdict", "notes",
)
MIN_SHARED_OVERLAP = 0.1
LOW_CONFIDENCE = 0.70

_STOP = frozenset(
    "a an the and or of to for in on at by with be is are was were shall must should will may can it its this that "
    "these those from as each any all than then when if into per".split()
)
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_NEGATION = re.compile(r"\b(not|never|no|none|without|prohibit\w*|forbid\w*|disallow\w*|except|only|cannot|delete\w*|disable\w*)\b", re.I)


def _content_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and (len(w) > 2 or w.isdigit())}


def _numbers(text: str) -> set:
    return {n.replace(",", "") for n in _NUM.findall(text)}


def term_overlap(a: str, b: str) -> float:
    wa, wb = _content_words(a), _content_words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def relationship_flags(finding: dict, text_a: str, text_b: str) -> list[str]:
    """Flags that make a duplicate/conflict claim suspicious. Empty list = nothing suspicious."""
    if finding.get("issue_type") not in C.PAIR_ISSUE_TYPES:
        return []
    flags = []
    na, nb = _numbers(text_a), _numbers(text_b)
    if finding["issue_type"] == "duplicate_meaning" and na and nb and na != nb:
        flags.append(F_NUMBERS_DIFFER)
    if finding["issue_type"] == "potential_conflict" and not (na or nb) and not (_NEGATION.search(text_a) or _NEGATION.search(text_b)):
        flags.append(F_NO_CONTRADICTION_CUE)
    if term_overlap(text_a, text_b) < MIN_SHARED_OVERLAP:
        flags.append(F_NO_SHARED_TERMS)
    rel = finding.get("related_requirement_id") or ""
    if rel and rel not in (finding.get("explanation") or ""):
        flags.append(F_EXPLANATION_OMITS_RELATED)
    if float(finding.get("confidence", 1.0)) < LOW_CONFIDENCE:
        flags.append(F_LOW_CONFIDENCE)
    return flags


def build_sheet(findings: list[dict], requirements: list[dict], sample_unflagged: int = 10, seed: int = 7) -> list[dict]:
    """Every flagged pair finding + a seeded random sample of unflagged ones (deterministic for a given seed)."""
    texts = {r["requirement_id"]: r.get("text") or "" for r in requirements if isinstance(r, dict) and r.get("requirement_id")}
    rows_flagged, rows_clean = [], []
    for f in findings:
        if f.get("issue_type") not in C.PAIR_ISSUE_TYPES:
            continue
        a, b = texts.get(f["requirement_id"], ""), texts.get(f.get("related_requirement_id") or "", "")
        flags = relationship_flags(f, a, b)
        row = {
            "finding_id": f["finding_id"], "issue_type": f["issue_type"], "requirement_id": f["requirement_id"],
            "related_requirement_id": f.get("related_requirement_id") or "", "requirement_text": a, "related_text": b,
            "evidence_quote": f.get("evidence_quote", ""), "confidence": f.get("confidence", ""),
            "explanation": f.get("explanation", ""), "auto_flags": ";".join(flags), "verdict": "", "notes": "",
        }
        (rows_flagged if flags else rows_clean).append(row)
    rows_clean.sort(key=lambda r: r["finding_id"])
    rng = random.Random(seed)
    sample = rows_clean if len(rows_clean) <= sample_unflagged else rng.sample(rows_clean, sample_unflagged)
    rows_flagged.sort(key=lambda r: (-len(r["auto_flags"].split(";")), r["finding_id"]))
    return rows_flagged + sorted(sample, key=lambda r: r["finding_id"])


def write_sheet(rows: list[dict], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as fh:  # BOM so Excel opens UTF-8 correctly
        w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in SHEET_COLUMNS})
    return out


def read_sheet(path: str | Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def score_sheet(rows: list[dict]) -> dict:
    """Relationship precision = holds / (holds + does_not_hold). `unsure` and blank verdicts are not counted."""
    verdicts = Counter()
    by_type: dict = defaultdict(Counter)
    flagged_fail, flagged_total, clean_fail, clean_total = 0, 0, 0, 0
    per_flag: dict = defaultdict(Counter)
    invalid = []
    for r in rows:
        v = (r.get("verdict") or "").strip().lower().replace(" ", "_").replace("-", "_")
        if not v:
            continue
        if v not in VERDICTS:
            invalid.append({"finding_id": r.get("finding_id"), "verdict": r.get("verdict")})
            continue
        verdicts[v] += 1
        by_type[r.get("issue_type", "")][v] += 1
        if v == "unsure":
            continue
        flags = [x for x in (r.get("auto_flags") or "").split(";") if x]
        failed = v == "does_not_hold"
        if flags:
            flagged_total += 1
            flagged_fail += failed
            for fl in flags:
                per_flag[fl]["fail" if failed else "hold"] += 1
        else:
            clean_total += 1
            clean_fail += failed

    def prec(c: Counter):
        d = c["holds"] + c["does_not_hold"]
        return round(c["holds"] / d, 4) if d else None

    return {
        "rows_in_sheet": len(rows),
        "reviewed": sum(verdicts.values()),
        "verdicts": dict(verdicts),
        "relationship_precision": prec(verdicts),
        "by_issue_type": {t: {"verdicts": dict(c), "relationship_precision": prec(c)} for t, c in sorted(by_type.items())},
        "flagged_failure_rate": round(flagged_fail / flagged_total, 4) if flagged_total else None,
        "unflagged_failure_rate": round(clean_fail / clean_total, 4) if clean_total else None,
        "per_flag": {k: dict(v) for k, v in sorted(per_flag.items())},
        "invalid_verdicts": invalid,
    }
