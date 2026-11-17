#!/usr/bin/env python3
"""Feed deliberately bad LLM outputs through the real finding and test validators.

Real runs with a strong model rarely produce bad output, so this shows each validator rule actually fires:
every adversarial case must be rejected with the expected reason code and every control case accepted.
No LLM and no API key needed.

  python scripts/validator_selftest.py --out results/evidence/validator_selftest.csv
"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import csv
import sys
from pathlib import Path

from specflow_detect import validator as C
from specflow_detect.testgen import TestgenUnit, validate_test_output
from specflow_detect.validator import ValidationContext, validate_tool_output

R1 = "The dashboard shall load quickly."
R2 = "The controller shall retain access-event logs for 365 days."
R3 = "The controller shall delete access-event logs after 90 days."
R4 = "The server must acknowledge each event within 2 seconds."
TEXTS = {"R1": R1, "R2": R2, "R3": R3, "R4": R4}


def finding(issue="missing_measure", quote="load quickly", conf=0.8, expl="No load-time limit is given."):
    return {"issue_type": issue, "evidence_quote": quote, "confidence": conf, "explanation": expl}


def single(rid, *fs):
    return {"results": [{"requirement_id": rid, "related_requirement_id": None, "findings": list(fs)}]}


def pair(a, b, *fs):
    return {"results": [{"requirement_id": a, "related_requirement_id": b, "findings": list(fs)}]}


CONFLICT = finding("potential_conflict", "retain access-event logs for 365 days", 0.8, "R3 deletes the same logs after 90 days.")
FINDING_CASES = [
    # (case, rule, mode, tool output, expected reason or None for accept)
    ("Grounded finding (control)", "accepted", "single", single("R1", finding()), None),
    ("Quote paraphrased, not verbatim", "verbatim quote", "single", single("R1", finding(quote="loads fast")), C.R_QUOTE_NOT_VERBATIM),
    ("Quote copied from another requirement", "quote in own requirement", "single",
     single("R1", finding(quote="within 2 seconds")), C.R_QUOTE_FROM_OTHER),
    ("Issue type outside the closed list", "closed enum", "single", single("R1", finding(issue="performance")), C.R_INVALID_ISSUE_TYPE),
    ("Pair-only type on a single requirement", "type allowed in mode", "single",
     single("R1", finding(issue="potential_conflict")), C.R_TYPE_NOT_ALLOWED),
    ("Confidence 1.4", "confidence in [0, 1]", "single", single("R1", finding(conf=1.4)), C.R_CONFIDENCE),
    ("Empty explanation", "explanation required", "single", single("R1", finding(expl="")), C.R_MISSING_EXPLANATION),
    ("Requirement ID not in the batch", "ID in batch", "single", single("R9", finding()), C.R_ID_NOT_IN_BATCH),
    ("Same issue reported twice", "no duplicates", "single", single("R1", finding(), finding()), C.R_DUPLICATE_FINDING),
    ("Output is not the tool schema", "schema", "single", {"answer": "R1 is vague"}, C.R_MALFORMED_OUTPUT),
    ("Conflict on a candidate pair (control)", "accepted", "pair", pair("R2", "R3", CONFLICT), None),
    ("Conflict on a pair Student B never proposed", "pair in candidate list", "pair",
     pair("R2", "R4", CONFLICT), C.R_PAIR_NOT_IN_CANDIDATES),
]


def run_finding_case(mode, out):
    ids = {"R1", "R4"} if mode == "single" else {"R2", "R3", "R4"}
    ctx = ValidationContext(mode=mode, texts=TEXTS, batch_ids=ids,
                            candidate_pairs={frozenset({"R2", "R3"})} if mode == "pair" else set())
    res = validate_tool_output(out, ctx)
    reasons = [r.reason for r in res.rejections]
    return len(res.findings), reasons


UNIT = TestgenUnit("R1", R1, [{"finding_id": "F-R1-missing_measure", "issue_type": "missing_measure",
                               "evidence_quote": "load quickly", "explanation": "No load-time limit."}])
UNIT4 = TestgenUnit("R4", R4, [])
GOOD_TEST = {"requirement_id": "R1", "finding_id": "F-R1-missing_measure",
             "title": "Dashboard load time on the reference workstation",
             "preconditions": ["Assumed threshold: 3 s (confirm with requirement owner)", "Reference workstation, cache cleared"],
             "steps": ["Open the dashboard URL and start a timer", "Stop the timer when all widgets have rendered",
                       "Repeat the measurement 20 times"],
             "expected_result": "All 20 loads complete in at most 3.0 s."}


def t(**kw):
    return {"test_cases": [{**GOOD_TEST, **kw}]}


TEST_CASES = [
    ("Concrete, measurable test (control)", "accepted", t(), None),
    ("Vague expected result", "concrete", t(expected_result="The dashboard loads quickly and works correctly."), "vague_expected_result"),
    ("No value or observable state", "measurable", t(expected_result="The user is satisfied with the dashboard."), "unmeasurable_expected_result"),
    ("Expected result repeats the requirement", "not a copy",
     t(requirement_id="R4", finding_id=None, expected_result=R4), "expected_result_copies_requirement"),
    ("Placeholder left in a step", "complete", t(steps=["Open the dashboard URL and start a timer", "Wait for TBD seconds then stop"]), "placeholder_text"),
    ("One-word step", "concrete steps", t(steps=["Load", "Open the dashboard URL and start a timer"]), "step_too_short"),
    ("Finding ID that does not exist", "traceable", t(finding_id="F-R1-ambiguous"), "unknown_finding"),
    ("Requirement ID not in the batch", "traceable", t(requirement_id="R7"), "id_not_in_batch"),
    ("Two tests for the same finding", "unique", {"test_cases": [GOOD_TEST, GOOD_TEST]}, "duplicate_test"),
]


def run_test_case(out):
    res = validate_test_output(out, [UNIT, UNIT4], "testgen_v1", "selftest")
    return len(res.tests), [r.reason for r in res.rejections]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="results/evidence/validator_selftest.csv")
    args = ap.parse_args()
    rows, ok_all = [], True
    for case, rule, mode, out, expected in FINDING_CASES:
        accepted, reasons = run_finding_case(mode, out)
        ok = (expected is None and accepted >= 1 and not reasons) or (expected is not None and expected in reasons)
        rows.append({"validator": "finding", "case": case, "rule": rule, "expected": expected or "accept",
                     "actual": ", ".join(reasons) or f"accepted ({accepted})", "pass": ok})
    for case, rule, out, expected in TEST_CASES:
        accepted, reasons = run_test_case(out)
        ok = (expected is None and accepted == 1 and not reasons) or (expected is not None and expected in reasons)
        rows.append({"validator": "test", "case": case, "rule": rule, "expected": expected or "accept",
                     "actual": ", ".join(reasons) or f"accepted ({accepted})", "pass": ok})
    for r in rows:
        ok_all &= r["pass"]
        print(f"{'PASS' if r['pass'] else 'FAIL'}  {r['validator']:<7} {r['case']:<45} -> {r['actual']}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"{sum(r['pass'] for r in rows)}/{len(rows)} cases behaved as expected -> {args.out}")
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
