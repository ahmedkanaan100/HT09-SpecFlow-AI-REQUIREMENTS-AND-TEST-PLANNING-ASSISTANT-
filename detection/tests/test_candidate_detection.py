
from specflow_detect.candidate_detection import detect_candidates
def test_detects_similar_requirements():
    requirements = [
        {"requirement_id": "T1", "text": "The system shall allow users to reset their passwords."},
        {"requirement_id": "T2", "text": "The system shall allow users to reset their password."},
    ]
    pairs = detect_candidates(requirements)
    assert len(pairs) == 1
    assert pairs[0]["id_a"] == "T1"
    assert pairs[0]["id_b"] == "T2"
    assert pairs[0]["suspected_type"] == "duplicate"
def test_ignores_unrelated_requirements():
    requirements = [
        {"requirement_id": "T1", "text": "The system shall encrypt stored passwords."},
        {"requirement_id": "T2", "text": "The dashboard shall display monthly sales charts."},
    ]
    pairs = detect_candidates(requirements)
    assert len(pairs) == 0
def test_handles_empty_requirements():
    assert detect_candidates([]) == []


import pytest
from specflow_detect.candidate_detection import normalize, similarity_score


def pair(a, b):
    return [{"requirement_id": "A", "text": a}, {"requirement_id": "B", "text": b}]


@pytest.mark.parametrize("text", ["", "   ", "!!!"])
def test_blank_texts_do_not_become_candidates(text):
    assert similarity_score(text, text) == 0
    assert detect_candidates(pair(text, text), threshold=0) == []


def test_case_punctuation_and_whitespace_normalization():
    assert normalize("  RESET, the PASSWORD! ") == "reset the password"
    assert similarity_score("RESET, the PASSWORD!", "reset the password") == 1


def test_threshold_boundary_is_inclusive():
    reqs = pair("The system shall save files.", "The system shall save documents.")
    score = similarity_score(reqs[0]["text"], reqs[1]["text"])
    assert len(detect_candidates(reqs, threshold=score)) == 1
    assert detect_candidates(reqs, threshold=score + 0.0001) == []


@pytest.mark.parametrize("threshold", [-0.1, 1.1, float("nan")])
def test_invalid_threshold_rejected(threshold):
    with pytest.raises(ValueError, match="threshold"):
        detect_candidates([], threshold)


def test_identical_texts_form_unique_pairs_without_self_pairs():
    reqs = [{"requirement_id": rid, "text": "The system shall save files."} for rid in ["A", "B", "C"]]
    assert [(p["id_a"], p["id_b"]) for p in detect_candidates(reqs, 1)] == [("A", "B"), ("A", "C"), ("B", "C")]


def test_single_requirement_has_no_pairs():
    assert detect_candidates(pair("Save files", "Save files")[:1]) == []


@pytest.mark.parametrize("a,b", [
    ("The system shall allow access.", "The system shall not allow access."),
    ("The system shall respond within 2 seconds.", "The system shall respond within 5 seconds."),
])
def test_semantic_differences_remain_candidates_for_downstream_review(a, b):
    # Candidate selection is lexical screening, not a final duplicate verdict.
    assert len(detect_candidates(pair(a, b))) == 1
