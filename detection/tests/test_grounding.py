"""Bad-evidence rejection tests (Week 5 milestone: at least 5 deliberately bad outputs).

Cases 1-5 are the five rows of the MCR table. Every one of them must be REJECTED: zero accepted
findings and the expected rejection reason. The extra tests below cover further failure modes and
prove that good output is still accepted.
"""
import pytest

from specflow_detect.validator import (
    R_CONFIDENCE, R_DUPLICATE_FINDING, R_ID_NOT_IN_BATCH, R_INVALID_ISSUE_TYPE, R_MALFORMED_OUTPUT,
    R_MISSING_EXPLANATION, R_MISSING_RELATED, R_PAIR_NOT_IN_CANDIDATES, R_QUOTE_EMPTY, R_QUOTE_FROM_OTHER,
    R_QUOTE_NOT_VERBATIM, R_QUOTE_TOO_SHORT, R_SELF_PAIR, R_TYPE_NOT_ALLOWED, R_UNEXPECTED_RELATED,
    validate_tool_output,
)
from conftest import entry, finding, pair_ctx, single_ctx, tool_out

TEXTS = {
    "R1": "The system shall respond quickly to user input.",
    "R2": "The pump shall start within 3 seconds of the button press.",
}


def reasons(result):
    return [r.reason for r in result.rejections]


# ---- the five MCR cases ------------------------------------------------------------------
def test_case1_fabricated_quote_is_rejected():
    out = tool_out(entry("R1", [finding(quote="responds in under 2 ms")]))
    res = validate_tool_output(out, single_ctx(TEXTS))
    assert res.findings == [] and reasons(res) == [R_QUOTE_NOT_VERBATIM]
    assert res.ungrounded_count == 1


def test_case2_paraphrased_quote_is_rejected():
    out = tool_out(entry("R1", [finding(quote="answers fast")]))  # source says "respond quickly"
    res = validate_tool_output(out, single_ctx(TEXTS))
    assert res.findings == [] and reasons(res) == [R_QUOTE_NOT_VERBATIM]


def test_case3_quote_from_a_different_requirement_in_the_batch_is_rejected():
    out = tool_out(entry("R1", [finding(quote="within 3 seconds")]))  # real text, but of R2
    res = validate_tool_output(out, single_ctx(TEXTS))
    assert res.findings == [] and reasons(res) == [R_QUOTE_FROM_OTHER]
    assert res.ungrounded_count == 1


def test_case4_invented_issue_type_is_rejected():
    out = tool_out(entry("R1", [finding(issue_type="vague")]))
    res = validate_tool_output(out, single_ctx(TEXTS))
    assert res.findings == [] and reasons(res) == [R_INVALID_ISSUE_TYPE]


def test_case5_conflict_for_pair_not_in_candidate_list_is_rejected():
    ctx = pair_ctx({"R1": "A shall do X.", "R2": "B shall do Y.", "R3": "C shall do Z.", "R4": "D shall do W."},
                   [("R1", "R2"), ("R3", "R4")])
    out = tool_out(entry("R1", [finding("potential_conflict", "A shall do X")], related="R3"))  # R1~R3 never supplied
    res = validate_tool_output(out, ctx)
    assert res.findings == [] and reasons(res) == [R_PAIR_NOT_IN_CANDIDATES]


def test_case5b_conflict_type_in_single_mode_is_rejected():
    out = tool_out(entry("R1", [finding("potential_conflict", "respond quickly")]))
    res = validate_tool_output(out, single_ctx(TEXTS))
    assert res.findings == [] and reasons(res) == [R_TYPE_NOT_ALLOWED]


# ---- further bad-output cases ------------------------------------------------------------
BAD_CASES = [
    ("confidence above 1", tool_out(entry("R1", [finding(confidence=1.7)])), R_CONFIDENCE),
    ("negative confidence", tool_out(entry("R1", [finding(confidence=-0.1)])), R_CONFIDENCE),
    ("confidence as string", tool_out(entry("R1", [finding(confidence="high")])), R_CONFIDENCE),
    ("confidence as bool", tool_out(entry("R1", [finding(confidence=True)])), R_CONFIDENCE),
    ("confidence NaN", tool_out(entry("R1", [finding(confidence=float("nan"))])), R_CONFIDENCE),
    ("empty quote", tool_out(entry("R1", [finding(quote="")])), R_QUOTE_EMPTY),
    ("whitespace-only quote", tool_out(entry("R1", [finding(quote="   ")])), R_QUOTE_EMPTY),
    ("1-2 character quote", tool_out(entry("R1", [finding(quote="e")])), R_QUOTE_TOO_SHORT),
    ("empty explanation", tool_out(entry("R1", [finding(explanation="  ")])), R_MISSING_EXPLANATION),
    ("requirement id outside the batch", tool_out(entry("R99", [finding()])), R_ID_NOT_IN_BATCH),
    ("related id on a single-requirement finding", tool_out(entry("R1", [finding()], related="R2")), R_UNEXPECTED_RELATED),
]


def test_other_bad_outputs_are_rejected():
    """Each row must yield zero accepted findings and the expected rejection reason."""
    wrong = []
    for label, out, reason in BAD_CASES:
        res = validate_tool_output(out, single_ctx(TEXTS))
        if res.findings != [] or reason not in reasons(res):
            wrong.append({"case": label, "expected": reason, "got": reasons(res), "accepted": len(res.findings)})
    assert wrong == []


def test_duplicate_issue_type_for_one_requirement_keeps_only_the_first():
    out = tool_out(entry("R1", [finding(), finding(quote="respond quickly")]))
    res = validate_tool_output(out, single_ctx(TEXTS))
    assert len(res.findings) == 1 and reasons(res) == [R_DUPLICATE_FINDING]


def test_pair_entry_without_related_id_is_rejected():
    ctx = pair_ctx(TEXTS, [("R1", "R2")])
    res = validate_tool_output(tool_out(entry("R1", [finding("duplicate_meaning", "respond quickly")])), ctx)
    assert res.findings == [] and reasons(res) == [R_MISSING_RELATED]


def test_pair_entry_with_self_pair_is_rejected():
    ctx = pair_ctx(TEXTS, [("R1", "R2")])
    res = validate_tool_output(tool_out(entry("R1", [finding("duplicate_meaning", "respond quickly")], related="R1")), ctx)
    assert res.findings == [] and reasons(res) == [R_SELF_PAIR]


def test_malformed_tool_output_is_rejected_wholesale():
    for bad in (None, [], "text", {"results": "nope"}, {"findings": []}):
        res = validate_tool_output(bad, single_ctx(TEXTS))
        assert res.malformed and res.findings == [] and reasons(res) == [R_MALFORMED_OUTPUT], bad


# ---- good output must still pass (guards against an over-strict validator) --------------
def test_good_finding_is_accepted_with_validator_computed_offsets():
    res = validate_tool_output(tool_out(entry("R1", [finding(quote="respond quickly")])), single_ctx(TEXTS))
    assert reasons(res) == [] and len(res.findings) == 1
    f = res.findings[0]
    assert f["finding_id"] == "F-R1-missing_measure" and f["status"] == "pending"
    assert TEXTS["R1"][f["evidence_char_start"]:f["evidence_char_end"]] == "respond quickly"
    assert f["related_requirement_id"] is None


def test_quote_with_different_whitespace_is_accepted_and_canonicalised():
    texts = {"R1": "The system shall respond\n  quickly to input."}
    res = validate_tool_output(tool_out(entry("R1", [finding(quote="respond quickly")])), single_ctx(texts))
    assert len(res.findings) == 1
    assert res.findings[0]["evidence_quote"] == "respond\n  quickly"  # stored quote is the real slice


def test_valid_pair_finding_is_accepted_in_either_orientation():
    ctx = pair_ctx({"R1": "A shall log events for 365 days.", "R2": "B shall delete events after 90 days."}, [("R1", "R2")])
    for rid, rel, q in (("R1", "R2", "log events for 365 days"), ("R2", "R1", "delete events after 90 days")):
        res = validate_tool_output(tool_out(entry(rid, [finding("potential_conflict", q)], related=rel)), ctx)
        assert reasons(res) == [] and res.findings[0]["finding_id"] == "F-R1-potential_conflict-R2"
