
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
