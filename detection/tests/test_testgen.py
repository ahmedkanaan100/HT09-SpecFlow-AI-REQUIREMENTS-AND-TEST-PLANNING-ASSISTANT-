"""Week 6: test-case generation. A proposed test is stored only if it is a *valid* test
(docs/test_validity.md): traceable, complete, concrete, measurable, not a copy, unique."""
import copy
import json
from pathlib import Path

import pytest

from specflow_detect.llm_client import LLMResponse, MockClient, ScriptedClient
from specflow_detect.pipeline import load_pairs_file, load_requirements_file
from specflow_detect.schemas import errors_for_case
from specflow_detect.service import run_full_pipeline
from specflow_detect.testgen import (
    T_COPIES_REQUIREMENT, T_DUPLICATE_TEST, T_ID_NOT_IN_BATCH, T_MALFORMED_OUTPUT, T_PLACEHOLDER, T_SCHEMA,
    T_STEP_TOO_SHORT, T_UNKNOWN_FINDING, T_UNMEASURABLE, T_VAGUE_EXPECTED, TG_ERROR, TG_GENERATED, TG_PARTIAL,
    TG_SKIPPED_REVIEWED, TestCaseGenerator, TestgenConfig, TestgenUnit, TestIdAllocator, build_testgen_message,
    validate_test_output,
)
from conftest import req, store  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]

R1_TEXT = "The dashboard shall load quickly."
R2_TEXT = "The relay shall close within 1 s of a valid badge read."
F_R1 = {"finding_id": "F-R1-missing_measure", "requirement_id": "R1", "issue_type": "missing_measure",
        "evidence_quote": "quickly", "evidence_char_start": 25, "evidence_char_end": 32, "confidence": 0.9,
        "explanation": "No load-time limit.", "related_requirement_id": None, "status": "pending"}
REQS = [req("R1", R1_TEXT), req("R2", R2_TEXT)]
UNITS = [TestgenUnit("R1", R1_TEXT, [F_R1]), TestgenUnit("R2", R2_TEXT, [])]


def tc(rid="R1", fid="F-R1-missing_measure", **kw):
    base = {"requirement_id": rid, "finding_id": fid, "title": "Dashboard load time",
            "preconditions": ["Dashboard server running"],
            "steps": ["Open the dashboard 50 times", "Record the time until the status panel renders"],
            "expected_result": "At least 48 of 50 loads finish within 2 s (assumed threshold - confirm with requirement owner)."}
    base.update(kw)
    return base


def direct(**kw):
    base = dict(title="Relay close time", steps=["Present a valid badge 100 times", "Measure relay close time with a logic analyser"],
                expected_result="Relay closes within 1 s in 100 of 100 reads.")
    base.update(kw)
    return tc("R2", None, **base)


def out(*tests):
    return {"test_cases": list(tests)}


# ---- valid tests --------------------------------------------------------------------------
def test_good_tests_are_accepted_and_schema_valid():
    vr = validate_test_output(out(tc(), direct()), UNITS, "testgen_v1", "m")
    assert vr.rejections == [] and len(vr.tests) == 2
    for t in vr.tests:
        assert errors_for_case({"test_case_id": "TC-x-1", **t}) == []
        assert t["status"] == "pending" and t["prompt_version"] == "testgen_v1"


OBSERVABLE_STATES = [
    "Account status is LOCKED after the 5th failed attempt.",
    "HTTP 403 is returned.",
    "No reset email is sent to the address.",
    "The audit log contains an entry 'badge_denied' for the read.",
]


def test_observable_states_count_as_measurable():
    """A state you can look at is as measurable as a number; none of these may be rejected."""
    wrongly_rejected = [(e, [r.reason for r in validate_test_output(out(direct(expected_result=e)), UNITS, "v", "m").rejections])
                        for e in OBSERVABLE_STATES]
    assert [x for x in wrongly_rejected if x[1]] == []


# ---- deliberately bad tests: each must be rejected -----------------------------------------
BAD = [
    (tc(rid="R9"), T_ID_NOT_IN_BATCH),                                                    # requirement not in batch
    (tc(fid="F-R2-ambiguous"), T_UNKNOWN_FINDING),                                       # invented finding id
    (tc(rid="R2"), T_UNKNOWN_FINDING),                                                   # R1's finding on R2's test
    (tc(steps=[]), T_SCHEMA),                                                            # no steps
    (tc(title=""), T_SCHEMA),                                                            # empty title
    (tc(steps="Open the dashboard"), "malformed_test"),                                  # steps not an array
    (tc(expected_result="The dashboard loads quickly."), T_VAGUE_EXPECTED),              # vague wording
    (tc(expected_result="The system works as expected."), T_VAGUE_EXPECTED),
    (tc(expected_result="Load time is within the limit TBD."), T_PLACEHOLDER),           # placeholder
    (tc(steps=["Open the dashboard", "Measure load time etc."]), T_PLACEHOLDER),
    (tc(steps=["Open <url>", "Record the load time"]), T_PLACEHOLDER),
    (tc(steps=["Load it", "Record the time until the panel renders"]), T_STEP_TOO_SHORT),  # not a concrete action
    (tc(expected_result="The dashboard behaves according to the specification."), T_UNMEASURABLE),
    (direct(expected_result="The relay shall close within 1 s of a valid badge read."), T_COPIES_REQUIREMENT),
]


def test_bad_tests_are_rejected():
    """Every row of BAD must be rejected, and for the stated reason - a test rejected for the wrong
    reason is still a bug. Reported as one list so a failure names every input that misbehaved."""
    wrong = []
    for bad, reason in BAD:
        vr = validate_test_output(out(bad), UNITS, "v", "m")
        got = [r.reason for r in vr.rejections]
        if vr.tests != [] or got != [reason]:
            wrong.append({"expected": reason, "got": got, "stored": len(vr.tests), "test": bad})
    assert wrong == []


def test_second_test_for_same_finding_is_rejected_first_kept():
    vr = validate_test_output(out(tc(), tc(title="Another")), UNITS, "v", "m")
    assert len(vr.tests) == 1 and vr.tests[0]["title"] == "Dashboard load time"
    assert [r.reason for r in vr.rejections] == [T_DUPLICATE_TEST]


def test_malformed_output_is_flagged():
    for bad in (None, {}, {"test_cases": "x"}, []):
        vr = validate_test_output(bad, UNITS, "v", "m")
        assert vr.malformed and vr.rejections[0].reason == T_MALFORMED_OUTPUT


# ---- message --------------------------------------------------------------------------------
def test_message_lists_findings_escapes_attributes_and_includes_pair_context():
    f = dict(F_R1, evidence_quote='the "fast" path', finding_id="F-R1-potential_conflict-R2",
             issue_type="potential_conflict", related_requirement_id="R2")
    msg = build_testgen_message([TestgenUnit("R1", R1_TEXT, [f], {"R2": R2_TEXT})])
    assert 'evidence_quote="the &quot;fast&quot; path"' in msg
    assert 'related_requirement_id="R2"' in msg and '<related_requirement id="R2">\n' + R2_TEXT in msg
    assert 'mode="testgen"' in msg and "<text>\n" + R1_TEXT + "\n</text>" in msg


def test_units_skip_reviewer_rejected_findings_and_unchecked_requirements():
    rejected = dict(F_R1, status="not_accepted")
    units = TestCaseGenerator.build_units(REQS + [req("H1", "3.2 Performance")], [rejected], checked_ids={"R1", "R2", "H1"})
    assert [u.requirement_id for u in units] == ["R1", "R2"]                  # heading skipped
    assert units[0].findings == [] and units[0].expected_keys == {("R1", None)}  # rejected finding -> direct test
    assert [u.requirement_id for u in TestCaseGenerator.build_units(REQS, [F_R1], checked_ids={"R2"})] == ["R2"]


# ---- generator: ids, retries, storage rules --------------------------------------------------
def test_ids_follow_convention_and_are_stable_per_key():
    alloc = TestIdAllocator([{"test_case_id": "TC-R1-3", "requirement_id": "R1", "finding_id": "F-R1-missing_measure"}])
    assert alloc.id_for("R1", "F-R1-missing_measure") == "TC-R1-3"
    assert alloc.id_for("R1", None) == "TC-R1-4" and alloc.id_for("R2", None) == "TC-R2-1"


def test_generator_stores_tests_and_marks_checks(store):
    store.upsert_findings([F_R1], "run-1")
    res = TestCaseGenerator(ScriptedClient([out(tc(), direct())]), store=store).run(REQS, [F_R1])
    assert {t["test_case_id"] for t in store.get_test_cases()} == {"TC-R1-1", "TC-R2-1"}
    assert {c["status"] for c in res.checks} == {TG_GENERATED}
    assert res.stats["tests_with_assumed_values"] == 1 and res.stats["invalid_test_rate"] == 0.0


def test_missing_test_is_retried_then_reported(store):
    client = ScriptedClient([out(tc()), out(direct(expected_result="It is fine."))])  # R2 missing, then invalid
    res = TestCaseGenerator(client, store=store).run(REQS, [F_R1])
    assert len(client.calls) == 2 and res.stats["retries"] == 1
    st = {c["requirement_id"]: c["status"] for c in res.checks}
    assert st == {"R1": TG_GENERATED, "R2": TG_ERROR}


def test_partial_when_only_some_findings_get_tests(store):
    f2 = dict(F_R1, finding_id="F-R1-ambiguous", issue_type="ambiguous", evidence_quote="dashboard")
    client = ScriptedClient([out(tc()), out(tc())])
    res = TestCaseGenerator(client, store=store).run(REQS[:1], [F_R1, f2])
    assert res.checks[0]["status"] == TG_PARTIAL and "F-R1-ambiguous" in res.checks[0]["detail"]


def test_api_error_and_truncation_are_retried(store):
    client = ScriptedClient([LLMResponse(None, "m", error="RateLimitError"), out(tc(), direct())])
    res = TestCaseGenerator(client, store=store).run(REQS, [F_R1])
    assert {c["status"] for c in res.checks} == {TG_GENERATED} and res.calls[0]["error"] == "RateLimitError"


def test_reviewed_tests_are_never_overwritten_and_are_skipped(store):
    TestCaseGenerator(ScriptedClient([out(tc(), direct())]), store=store).run(REQS, [F_R1])
    store.update_test_case("TC-R2-1", status="approved")
    store.update_test_case("TC-R1-1", expected_result="Loads finish within 1.5 s in 50 of 50 runs.")  # -> changed
    assert store.get_test_case("TC-R1-1")["status"] == "changed"
    res = TestCaseGenerator(ScriptedClient([]), store=store).run(REQS, [F_R1])               # nothing to regenerate
    assert {c["status"] for c in res.checks} == {TG_SKIPPED_REVIEWED} and res.stats["llm_calls"] == 0
    assert store.get_test_case("TC-R1-1")["expected_result"].startswith("Loads finish within 1.5 s")


def test_pending_tests_are_refreshed_and_stale_ones_pruned(store):
    TestCaseGenerator(ScriptedClient([out(tc(), direct())]), store=store).run(REQS, [F_R1])
    # finding disappears (e.g. requirement was fixed) -> R1 now needs a direct test instead
    new_r1 = tc(fid=None, title="Dashboard load", expected_result="Dashboard loads within 3 s in 20 of 20 runs.")
    TestCaseGenerator(ScriptedClient([out(new_r1, direct(title="Relay close time v2"))]), store=store).run(REQS, [])
    tests = {t["test_case_id"]: t for t in store.get_test_cases()}
    assert set(tests) == {"TC-R1-2", "TC-R2-1"} and tests["TC-R2-1"]["title"] == "Relay close time v2"


def test_reviewer_edit_is_schema_checked(store):
    TestCaseGenerator(ScriptedClient([out(tc(), direct())]), store=store).run(REQS, [F_R1])
    with pytest.raises(ValueError):
        store.update_test_case("TC-R1-1", steps=[])
    with pytest.raises(ValueError):
        store.update_test_case("TC-R1-1", requirement_id="R2")
    assert store.update_test_case("TC-404", status="approved") is None


# ---- full chain on the stubs (mock, offline) ---------------------------------------------------
def test_full_pipeline_on_stubs_gives_every_finding_a_test(store, tmp_path):
    reqs = load_requirements_file(ROOT / "stubs/extraction_output_stub.json")
    pairs = load_pairs_file(ROOT / "stubs/candidate_pairs_stub.json")
    res = run_full_pipeline(reqs, pairs, MockClient(), store, call_log_path=tmp_path / "log.jsonl",
                            findings_json=tmp_path / "f.json", test_cases_json=tmp_path / "tc.json")
    findings, tests = store.get_findings(), store.get_test_cases()
    covered = {t["finding_id"] for t in tests}
    assert {f["finding_id"] for f in findings} <= covered
    assert all(errors_for_case(t) == [] for t in tests)
    for t in tests:                                   # traceability: every test points at a real requirement
        assert t["requirement_id"] in {r["requirement_id"] for r in reqs}
    assert res.testgen.stats["rejected_tests"] == 0 and store.latest_run("testgen")["is_mock"] is True
    exported = json.loads((tmp_path / "tc.json").read_text(encoding="utf-8"))
    assert len(exported["test_cases"]) == len(tests) and exported["testgen_checks"]
    modes = [json.loads(l)["mode"] for l in (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert "testgen" in modes and "single" in modes and "pair" in modes


def test_prompt_examples_pass_the_validator():
    """The few-shot examples in testgen_v1.md must themselves be valid tests (the model copies their style)."""
    import re
    text = (ROOT / "prompts/testgen_v1.md").read_text(encoding="utf-8")
    blocks = [json.loads(m) for m in re.findall(r'^(\{"test_cases": \[.*?\n\]\})', text, re.S | re.M)]
    assert len(blocks) == 2
    units = [TestgenUnit("LIB-3", "The system shall email a due-date reminder to the borrower 48 hours before a loan is due.", []),
             TestgenUnit("LIB-1", "The renewal page shall load with minimal delay.", [dict(F_R1, finding_id="F-LIB-1-missing_measure")]),
             TestgenUnit("LIB-9", "Overdue fines shall be waived for loans returned within 7 days after the due date.",
                         [dict(F_R1, finding_id="F-LIB-10-potential_conflict-LIB-9")])]
    for b in blocks:
        vr = validate_test_output(copy.deepcopy(b), units, "v", "m")
        assert vr.rejections == [], [r.to_dict() for r in vr.rejections]
