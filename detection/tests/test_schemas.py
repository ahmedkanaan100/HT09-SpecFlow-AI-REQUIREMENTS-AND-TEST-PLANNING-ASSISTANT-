"""The JSON schemas ARE the contract with Students A, B and D. These tests keep code and contract in sync."""
import copy

import pytest
from jsonschema import Draft202012Validator

from specflow_detect import constants as C
from specflow_detect.schemas import errors_for_case, errors_for_finding, load_schema, tool_definition

GOOD_FINDING = {
    "finding_id": "F-T08-missing_measure", "requirement_id": "T08", "issue_type": "missing_measure",
    "evidence_quote": "quickly", "evidence_char_start": 25, "evidence_char_end": 32, "confidence": 0.93,
    "explanation": "No load-time limit is given.", "related_requirement_id": None, "status": "pending",
}
GOOD_CASE = {
    "test_case_id": "TC-T08-1", "requirement_id": "T08", "finding_id": "F-T08-missing_measure",
    "title": "Dashboard load time", "preconditions": ["Dashboard server running"],
    "steps": ["Open the dashboard", "Record time until the status panel is rendered"],
    "expected_result": "Status panel renders within 3 s in 95 of 100 loads.", "status": "pending",
}


def test_good_examples_are_valid():
    assert errors_for_finding(GOOD_FINDING) == []
    assert errors_for_case(GOOD_CASE) == []


def mutate(base, **changes):
    d = copy.deepcopy(base)
    for k, v in changes.items():
        if v == "__delete__":
            d.pop(k)
        else:
            d[k] = v
    return d


@pytest.mark.parametrize("bad", [
    mutate(GOOD_FINDING, issue_type="vague"),
    mutate(GOOD_FINDING, confidence=1.2),
    mutate(GOOD_FINDING, status="done"),
    mutate(GOOD_FINDING, evidence_quote=""),
    mutate(GOOD_FINDING, evidence_char_start=-1),
    mutate(GOOD_FINDING, explanation="__delete__"),
    mutate(GOOD_FINDING, related_requirement_id="__delete__"),
    mutate(GOOD_FINDING, extra_field=1),
    mutate(GOOD_FINDING, related_requirement_id="T09"),                   # non-pair type must have null related id
    mutate(GOOD_FINDING, issue_type="potential_conflict"),                # pair type must have a related id
    mutate(GOOD_FINDING, issue_type="duplicate_meaning", related_requirement_id=""),
])
def test_bad_findings_are_invalid(bad):
    assert errors_for_finding(bad) != []


def test_pair_finding_with_related_id_is_valid():
    f = mutate(GOOD_FINDING, issue_type="potential_conflict", related_requirement_id="T17", finding_id="F-T16-potential_conflict-T17")
    assert errors_for_finding(f) == []


@pytest.mark.parametrize("bad", [
    mutate(GOOD_CASE, steps=[]),                       # empty steps
    mutate(GOOD_CASE, steps=[""]),
    mutate(GOOD_CASE, expected_result=""),
    mutate(GOOD_CASE, title="__delete__"),
    mutate(GOOD_CASE, finding_id="__delete__"),
    mutate(GOOD_CASE, status="maybe"),
    mutate(GOOD_CASE, preconditions="none"),           # must be an array
])
def test_bad_test_cases_are_invalid(bad):
    assert errors_for_case(bad) != []


def test_test_case_may_have_no_finding_and_no_preconditions():
    assert errors_for_case(mutate(GOOD_CASE, finding_id=None, preconditions=[])) == []


@pytest.mark.parametrize("name", [
    "finding.schema.json", "test_case.schema.json", "upstream/requirement.schema.json", "upstream/candidate_pair.schema.json",
])
def test_schema_files_are_valid_json_schemas(name):
    Draft202012Validator.check_schema(load_schema(name))


@pytest.mark.parametrize("name", ["report_findings", "propose_test_cases"])
def test_tool_definitions_have_the_shape_the_api_expects(name):
    tool = tool_definition(name)
    assert set(tool) == {"name", "description", "input_schema"} and tool["name"] == name
    Draft202012Validator.check_schema(tool["input_schema"])
    assert tool["input_schema"]["type"] == "object"


def test_enums_in_code_and_schemas_cannot_drift_apart():
    finding = load_schema("finding.schema.json")["properties"]
    tool_item = tool_definition("report_findings")["input_schema"]["properties"]["results"]["items"]["properties"]["findings"]["items"]["properties"]
    assert tuple(finding["issue_type"]["enum"]) == C.ISSUE_TYPES
    assert tuple(tool_item["issue_type"]["enum"]) == C.ISSUE_TYPES
    assert tuple(finding["status"]["enum"]) == C.STATUSES
    assert tuple(load_schema("test_case.schema.json")["properties"]["status"]["enum"]) == C.STATUSES
    assert set(C.SINGLE_ISSUE_TYPES) | set(C.PAIR_ISSUE_TYPES) == set(C.ISSUE_TYPES)


def test_upstream_mirrors_accept_the_agreed_shapes():
    req = {"requirement_id": "REQ-001", "text": "The system shall X.", "source_doc": "a.pdf", "version": "v1",
           "page_section": "3.2", "char_start": 10, "char_end": 30}
    pair = {"id_a": "REQ-001", "id_b": "REQ-002", "similarity": 0.9, "suspected_type": "duplicate"}
    assert list(Draft202012Validator(load_schema("upstream/requirement.schema.json")).iter_errors(req)) == []
    assert list(Draft202012Validator(load_schema("upstream/candidate_pair.schema.json")).iter_errors(pair)) == []
