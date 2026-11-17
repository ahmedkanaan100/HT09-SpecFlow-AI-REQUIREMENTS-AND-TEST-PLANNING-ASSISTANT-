"""Report validation rejects omissions, orphan links, ungrounded evidence and provenance errors."""
from copy import deepcopy
import pytest
from specflow_detect.traceability import report_errors


def report():
    return {"report_schema_version": "1.0.0", "schema_version": "1.0.0", "exported_at": "2026-11-04T15:00:00Z",
            "provenance": {"detection": {"is_mock": True}, "testgen": None, "validation_mode": "offline_mock"},
            "requirements": [{"requirement_id": "R1", "text": "The system shall log."}], "findings": [],
            "test_cases": [], "checks": [], "testgen_checks": [],
            "traceability": [{"requirement_id": "R1", "detection": None, "testgen": None,
                              "finding_ids": [], "test_case_ids": [], "eligible_test_case_ids": []}]}


def test_complete_empty_coverage_report_is_valid():
    assert report_errors(report()) == []


@pytest.mark.parametrize("mutation", ["omit_requirement_row", "orphan_link", "duplicate_id", "wrong_provenance", "bad_schema"])
def test_invalid_reports_fail(mutation):
    data = deepcopy(report())
    if mutation == "omit_requirement_row":
        data["traceability"] = []
    elif mutation == "orphan_link":
        data["traceability"][0]["test_case_ids"] = ["missing"]
    elif mutation == "duplicate_id":
        data["requirements"] *= 2
    elif mutation == "wrong_provenance":
        data["provenance"]["validation_mode"] = "live_model"
    elif mutation == "bad_schema":
        data["requirements"][0]["text"] = 1
    assert report_errors(data)


def test_revision_archived_section_is_valid_and_kept_out_of_the_matrix():
    """Week 7 revisions: a finding on a removed requirement is exported under `archived`, not as an orphan."""
    data = deepcopy(report())
    data["archived"] = {"findings": [{
        "finding_id": "F-OLD", "requirement_id": "R-REMOVED", "related_requirement_id": None,
        "issue_type": "ambiguous", "evidence_quote": "fast", "evidence_char_start": 0, "evidence_char_end": 4,
        "confidence": 0.8, "explanation": "Vague.", "status": "accepted"}],
        "test_cases": [], "trace_flags": [{"item_type": "finding", "item_id": "F-OLD", "reason": "requirement_removed"}]}
    assert report_errors(data) == []
    data["findings"] = data["archived"]["findings"]
    assert any("orphan finding" in e for e in report_errors(data))
