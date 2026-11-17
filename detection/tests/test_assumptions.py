"""Week 10: a test's own assumptions must be visible to the reviewer, not buried in prose.

The generator proposes a number when the requirement gives none, and states a reading when the
requirement is ambiguous. Both are the test's decision rather than the requirement's, so both are
surfaced as structured data. They are derived from the text on every read, which is what makes a
reviewer's edit clear the flag without anything else having to happen.
"""
import pytest

from specflow_detect.schemas import errors_for_case
from specflow_detect.testgen import assumptions, has_assumptions
from conftest import req, store  # noqa: F401

BASE = {
    "test_case_id": "TC-A-1", "requirement_id": "A", "finding_id": None,
    "title": "Dashboard load time", "preconditions": ["Reference workstation"],
    "steps": ["Open the dashboard and start a timer", "Stop it when every widget has rendered"],
    "expected_result": "All 20 loads complete in at most 3.0 s.", "status": "pending",
    "prompt_version": "testgen_v1", "model": "mock-heuristic", "created_at": "2026-11-01T00:00:00Z",
}


def t(**kw):
    return {**BASE, **kw}


def test_a_test_that_invents_a_number_is_flagged_as_a_threshold():
    found = assumptions(t(expected_result="At most 3.0 s (assumed threshold - confirm with requirement owner)."))
    assert len(found) == 1
    assert found[0]["kind"] == "threshold" and found[0]["field"] == "expected_result"
    assert "assumed threshold" in found[0]["text"]


def test_a_test_that_chooses_a_reading_is_flagged_as_an_interpretation():
    found = assumptions(t(preconditions=["Interpretation: 'they' refers to the alarms, not the notifications"]))
    assert len(found) == 1
    assert found[0]["kind"] == "interpretation" and found[0]["field"] == "preconditions"


def test_both_kinds_are_reported_separately():
    found = assumptions(t(preconditions=["Interpretation: the team is the HVAC maintenance team"],
                          expected_result="Alert within 60 s (assumed threshold - confirm with requirement owner)."))
    assert sorted(a["kind"] for a in found) == ["interpretation", "threshold"]


def test_a_test_resting_only_on_the_requirement_is_not_flagged():
    assert assumptions(BASE) == []
    assert has_assumptions(BASE) is False


def test_the_flag_clears_when_a_reviewer_confirms_the_value():
    """The point of deriving rather than storing: editing the marker away is enough."""
    invented = t(expected_result="At most 3.0 s (assumed threshold - confirm with requirement owner).")
    assert has_assumptions(invented)
    confirmed = t(expected_result="At most 3.0 s, per the agreed performance budget.")
    assert not has_assumptions(confirmed)


def test_an_assumption_in_a_precondition_is_found_too():
    found = assumptions(t(preconditions=["Build deployed",
                                         "At least 4 of 5 users succeed (assumed criterion - confirm with requirement owner)"]))
    assert len(found) == 1 and found[0]["field"] == "preconditions" and found[0]["index"] == 1


def test_assumptions_survive_the_round_trip_through_the_store(store):
    """Both fields come back on read, the result is schema-valid, and a row written before the field
    existed reports its assumptions with no migration - which is the point of deriving it."""
    marker = "(assumed threshold - confirm with requirement owner)"
    store.replace_requirements([req("A", "The dashboard shall load quickly.")])

    for i, field in enumerate(("preconditions", "expected_result")):
        case = t(test_case_id=f"TC-A-{i + 1}",
                 preconditions=[f"Setup {marker}"] if field == "preconditions" else ["Setup"],
                 expected_result=f"Within 3 s {marker}." if field == "expected_result" else "Within 3 s.")
        store.upsert_test_cases([case], "run-1")
        back = store.get_test_case(case["test_case_id"])
        assert back["assumptions"], f"the field must come back on read ({field})"
        assert back["assumptions"][0]["field"] == field
        assert back["assumptions"][0]["kind"] == "threshold"
        assert errors_for_case(back) == [], f"the derived field must stay schema-valid ({field})"


def test_the_api_exposes_assumptions_on_every_test(store, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from specflow_detect import api
    from specflow_detect.llm_client import MockClient
    from specflow_detect.service import run_full_pipeline

    db = tmp_path / "s.db"
    monkeypatch.setenv("SPECFLOW_DB", str(db))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    from specflow_detect.storage import FindingStore
    st = FindingStore(db)
    run_full_pipeline([req("A", "The dashboard shall load quickly.")], [], MockClient(), st)
    st.close()
    body = TestClient(api.app).get("/api/workspace").json()
    assert body["test_cases"], "the fixture should have produced a test"
    assert all("assumptions" in case for case in body["test_cases"])
