"""Week 8: the test-quality rubric's objective signals and its suggested 1-5 scores."""
import pytest

from specflow_detect.rubric import DIMENSIONS, MAX_TOTAL, SHEET_COLUMNS, overlap, signals_for, summarize

REQ = "The dashboard shall load within 3 seconds on the reference workstation."

GOOD = {
    "test_case_id": "TC-R1-1", "requirement_id": "R1", "finding_id": None,
    "title": "Dashboard load time on the reference workstation",
    "preconditions": ["Reference workstation with the browser cache cleared", "Build 1.4.2 deployed"],
    "steps": ["Open the dashboard URL and start a timer",
              "Stop the timer when every widget has rendered",
              "Repeat the measurement 20 times and record each value"],
    "expected_result": "All 20 loads complete in at most 3.0 s.",
}
TEMPLATE = {
    "test_case_id": "TC-R1-2", "requirement_id": "R1", "finding_id": None,
    "title": "Verify R1 as written",
    "preconditions": ["System under test is available"],
    "steps": ["Perform the action described in R1", "Record the outcome"],
    "expected_result": "The behaviour stated in R1 is observed in 10 of 10 attempts.",
}


def sig(test, req=REQ, finding=None, traceable=True):
    return signals_for(test, req, finding, traceable=traceable)


def test_overlap_ignores_stop_words_and_is_a_share_of_the_requirement():
    assert overlap(REQ, REQ) == 1.0
    assert overlap(REQ, "completely unrelated wording about badges") < 0.2
    assert overlap("", "anything") == 0.0


def test_a_specific_test_scores_far_above_a_template_on_verifies():
    """D1 is the dimension that has to separate a real test from a filled-in template - and a test
    that traces to nothing cannot score above 1 on it however well written it is."""
    good, template = sig(GOOD), sig(TEMPLATE)
    assert good.suggested["verifies"] == 5
    assert template.suggested["verifies"] <= 2
    assert good.suggested["total"] > template.suggested["total"]
    assert sig(GOOD, traceable=False).suggested["verifies"] == 1


def test_a_placeholder_anywhere_drops_concrete_to_one():
    for field, value in (("steps", ["Open the dashboard URL", "Wait for TBD seconds then stop"]),
                         ("expected_result", "Loads complete in at most <threshold> s."),
                         ("preconditions", ["Reference workstation, etc."])):
        s = sig({**GOOD, field: value})
        assert s.has_placeholder and s.suggested["concrete"] == 1, field


def test_measurable_needs_a_number_and_punishes_vague_wording():
    assert sig(GOOD).suggested["measurable"] == 5
    vague = sig({**GOOD, "expected_result": "The dashboard loads quickly and behaves correctly."})
    assert vague.expected_has_vague_word and vague.suggested["measurable"] <= 2
    state_only = sig({**GOOD, "expected_result": "The entry is still present in the audit log."})
    assert state_only.suggested["measurable"] == 3, "an observable state with no quantity is a 3"
    nothing = sig({**GOOD, "expected_result": "Operator satisfaction with the new layout."})
    assert nothing.suggested["measurable"] == 2, "no quantity and no observable state is a 2"


def test_a_marked_assumption_is_detected():
    s = sig({**GOOD, "preconditions": ["Assumed threshold: 3 s (confirm with requirement owner)"]})
    assert s.assumption_marked
    assert not sig(GOOD).assumption_marked


def test_mentions_evidence_tracks_the_findings_quote():
    finding = {"finding_id": "F-R1-missing_measure", "issue_type": "missing_measure",
               "evidence_quote": "load within 3 seconds"}
    assert sig(GOOD, finding=finding).mentions_evidence
    assert not sig({**GOOD, "title": "Unrelated check", "steps": ["Open an unrelated page and look at it"],
                    "preconditions": [], "expected_result": "Something happens."},
                   finding=finding).mentions_evidence


def test_scores_stay_inside_the_one_to_five_scale():
    for test in (GOOD, TEMPLATE, {**GOOD, "steps": [], "preconditions": [], "expected_result": ""}):
        s = signals_for(test, REQ)
        assert all(1 <= s.suggested[d] <= 5 for d in DIMENSIONS)
        assert s.suggested["total"] == sum(s.suggested[d] for d in DIMENSIONS) <= MAX_TOTAL


def test_sheet_row_has_every_column_the_sheet_declares():
    row = sig(GOOD).to_row()
    assert set(row) <= set(SHEET_COLUMNS)
    for d in DIMENSIONS:
        assert f"suggested_{d}" in row
        assert f"reviewer_{d}" in SHEET_COLUMNS, "the reviewer must have somewhere to disagree"


def test_summarize_reports_a_distribution_and_tolerates_unscored_rows():
    rows = [sig(GOOD).to_row(), sig(TEMPLATE).to_row()]
    for r in rows:
        r.update({f"reviewer_{d}": None for d in DIMENSIONS})
    s = summarize(rows, "suggested")
    assert s["n"] == 2 and s["scored"] == 2
    assert s["verifies"]["max"] == 5 and sum(s["verifies"]["distribution"].values()) == 2
    assert s["total"]["max_possible"] == MAX_TOTAL
    empty = summarize(rows, "reviewer")
    assert empty["scored"] == 0 and empty["total"]["mean"] is None


def test_concrete_buckets_match_the_documented_rules():
    """The table in docs/test_quality_rubric.md, asserted directly. Also covers the thin-test case:
    one step and one precondition is a 2, three steps and a precondition is a 5."""
    wrong = []
    for n_steps, n_pre, expected in ((3, 1, 5), (3, 0, 3), (2, 1, 3), (1, 1, 2)):
        test = {**GOOD,
                "steps": ["Open the dashboard URL and start a timer here"] * n_steps,
                "preconditions": ["Reference workstation with the cache cleared"] * n_pre}
        got = signals_for(test, REQ).suggested["concrete"]
        if got != expected:
            wrong.append({"steps": n_steps, "preconditions": n_pre, "expected": expected, "got": got})
    assert wrong == []
