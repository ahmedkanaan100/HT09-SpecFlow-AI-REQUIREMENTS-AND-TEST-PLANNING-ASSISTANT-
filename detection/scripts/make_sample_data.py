#!/usr/bin/env python3
"""Generate stubs/sample_findings.json and stubs/sample_test_cases.json for Ahmed Kanaan's UI work.

SAMPLE DATA ONLY: findings come from the offline mock client (not an LLM), reviewer statuses are set
by hand so the UI can be built against every state, and extra requirements (T20, T21, T22) exist
purely to show the skipped / error check states. Replace with real output as soon as it exists.
"""
import _bootstrap  # noqa: F401

import json
from pathlib import Path

from specflow_detect.evaluation import load_gold, requirement_records
from specflow_detect.llm_client import MockClient
from specflow_detect.pipeline import DetectConfig, Detector
from specflow_detect.schemas import errors_for_case, errors_for_finding
from specflow_detect.storage import FindingStore
from specflow_detect import constants as C
from specflow_detect.util import utc_now_iso

ROOT = Path(__file__).resolve().parents[1]

TEST_CASES = [
    {
        "test_case_id": "TC-T08-1", "requirement_id": "T08", "finding_id": "F-T08-missing_measure",
        "title": "Dashboard initial load time",
        "preconditions": ["Dashboard server running with the reference dataset", "Cold browser cache"],
        "steps": ["Open the dashboard URL", "Record the time until the alarm-status panel is rendered", "Repeat 100 times"],
        "expected_result": "The alarm-status panel renders within 3 s in at least 95 of the 100 loads (value to be confirmed once the requirement states a limit).",
        "status": "pending",
    },
    {
        "test_case_id": "TC-T01-1", "requirement_id": "T01", "finding_id": None,
        "title": "Door relay response to a valid badge read",
        "preconditions": ["Access controller powered", "Test badge enrolled and valid"],
        "steps": ["Present the valid badge to the reader", "Measure the time from the read event to relay energisation with a logic analyser"],
        "expected_result": "Relay energises within 500 ms of the badge read event in 100 consecutive attempts.",
        "status": "approved",
    },
    {
        "test_case_id": "TC-T16-1", "requirement_id": "T16", "finding_id": "F-T16-potential_conflict-T17",
        "title": "Log retention boundary (365 days vs 90 days)",
        "preconditions": ["Access-event log containing entries aged 89, 91 and 366 days"],
        "steps": ["Run the retention job", "Query the log for each aged entry"],
        "expected_result": "Outcome is recorded against both T16 and T17; the entry aged 91 days cannot satisfy both requirements, so the conflict is confirmed or resolved by the reviewer.",
        "status": "changed",
    },
]


def main() -> int:
    gold = load_gold(ROOT / "data/week3_hand_tagged_set.json")
    reqs = requirement_records(gold) + [
        {"requirement_id": "T20", "text": "", "source_doc": "week3_personal_set.txt", "version": "v1", "page_section": "n/a", "char_start": 0, "char_end": 0},
        {"requirement_id": "T21", "text": "3.2 Performance Requirements", "source_doc": "week3_personal_set.txt", "version": "v1", "page_section": "n/a", "char_start": 0, "char_end": 28},
    ]
    store = FindingStore(":memory:")
    result = Detector(MockClient(), DetectConfig(), store=store).run(reqs, gold["candidate_pairs"], input_label="SAMPLE (mock)")

    # Show every reviewer state so the UI can be built against all of them.
    demo_status = {
        "F-T05-ambiguous": "accepted",
        "F-T09-missing_measure": "not_accepted",
        "F-T11-untestable": "changed",
        "F-T18-duplicate_meaning-T19": "approved",
    }
    for fid, st in demo_status.items():
        store.set_status(fid, st)
    # One synthetic 'error' check to show that state too.
    store.record_check({"check_key": "T22", "kind": "requirement", "status": C.CHECK_ERROR,
                        "detail": "no valid result after 2 attempt(s): RateLimitError (sample)"}, result.run_id)

    findings, checks = store.get_findings(), store.get_checks()
    assert all(errors_for_finding(f) == [] for f in findings)
    assert all(errors_for_case(t) == [] for t in TEST_CASES)

    note = ("SAMPLE DATA for UI development. Findings are from the offline mock client, reviewer statuses were set by hand, "
            "T20/T21/T22 exist only to show skipped/error check states. Not real results.")
    (ROOT / "stubs/sample_findings.json").write_text(json.dumps(
        {"_note": note, "schema_version": C.SCHEMA_VERSION, "exported_at": utc_now_iso(), "findings": findings, "checks": checks},
        indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (ROOT / "stubs/sample_test_cases.json").write_text(json.dumps(
        {"_note": note, "schema_version": C.SCHEMA_VERSION, "test_cases": TEST_CASES}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote stubs/sample_findings.json ({len(findings)} findings, {len(checks)} checks) and stubs/sample_test_cases.json ({len(TEST_CASES)})")
    store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
