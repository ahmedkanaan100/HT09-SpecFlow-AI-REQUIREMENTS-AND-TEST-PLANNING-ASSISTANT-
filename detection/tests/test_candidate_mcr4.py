import importlib.util
from pathlib import Path

import pytest
from specflow_detect.candidate_detection import candidate_tokens, candidate_score, detect_candidates, token_similarity_score
from specflow_detect.pipeline import DetectConfig, Detector
from specflow_detect.llm_client import MockClient
from specflow_extract import extract_bytes

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("a,b", [
    ("The software must keep audit logs.", "The application shall retain audit logs."),
    ("The service shall respond within 3 seconds.", "The service must respond within 3 s."),
])
def test_token_aliases_and_units(a,b):
    assert token_similarity_score(a,b) == 1


def test_token_order_and_decimal_negation_preservation():
    assert token_similarity_score("encrypt stored passwords", "passwords stored encrypt") == 1
    assert {"not", "1.5", "<"} <= candidate_tokens("must not respond in < 1.5 seconds")
    assert "1.5" not in candidate_tokens("15 seconds")
    assert "not" in candidate_tokens("cannot")


@pytest.mark.parametrize("method", ["sequence", "token", "hybrid"])
def test_empty_and_invalid_method(method):
    assert candidate_score("", "", method) == 0
    assert detect_candidates([{"requirement_id":"A", "text":"!!!"}, {"requirement_id":"B", "text":"!!!"}],0,method=method) == []
    with pytest.raises(ValueError, match="method"):
        detect_candidates([],method="embedding")


@pytest.mark.parametrize("other", ["The system shall not allow guest access.", "The system shall allow guest access within 5 seconds."])
def test_hybrid_keeps_potential_conflicts(other):
    reqs=[{"requirement_id":"A","text":"The system shall allow guest access within 2 seconds."}, {"requirement_id":"B","text":other}]
    assert len(detect_candidates(reqs,method="hybrid")) == 1


def test_extraction_to_hybrid_to_downstream_pair_checks():
    raw = b"Document: MCR4-INTEGRATION\n1 Security\nThe software must keep audit logs.\nThe application shall retain audit logs.\nThe relay shall close within 2 seconds.\nThe relay shall close within 5 seconds.\n"
    records = extract_bytes(raw,"mcr4_integration.txt").records
    assert len(records) == 4
    result = Detector(MockClient(), DetectConfig(candidate_method="hybrid", prompt_file="detect_v1.md")).run(records)
    expected = detect_candidates(records,method="hybrid")
    ids = [r["requirement_id"] for r in records]
    selected = {frozenset([p["id_a"], p["id_b"]]) for p in expected}
    assert frozenset(ids[:2]) in selected  # synonym pair reaches downstream
    assert frozenset(ids[2:]) in selected  # changed values are not filtered out
    import json
    from jsonschema import validate
    schema = json.loads((ROOT/"detection/schemas/upstream/candidate_pair.schema.json").read_text())
    for pair in expected:
        validate(pair, schema)
    rerun = extract_bytes(raw,"mcr4_integration.txt").records
    assert [r["requirement_id"] for r in rerun] == ids
    assert result.config["candidate_method"] == "hybrid"
    assert result.stats["candidate_pairs_source"] == "automatic"
    assert result.stats["pairs_checked"] == len(expected) >= 2
    assert result.stats["pairs_error"] == 0
    assert result.stats["requirements_checked"] == 4
    assert all(c["status"] == "checked" for c in result.checks)


def test_default_matches_explicit_sequence_and_schema():
    rows=[{"requirement_id":"A","text":"The software must keep audit logs."}, {"requirement_id":"B","text":"The application shall retain audit logs."}]
    assert detect_candidates(rows) == detect_candidates(rows,method="sequence")
    assert set(detect_candidates(rows,method="hybrid")[0]) == {"id_a","id_b","similarity","suspected_type"}


def test_evaluation_metrics_are_candidate_relevance_not_duplicate_only():
    ev=load("candidate_mcr4_eval",ROOT/"detection/scripts/evaluate_candidates_mcr4.py")
    rows=[dict(case_id=str(i),relation=rel,text_a="Save logs",text_b=text) for i,(rel,text) in enumerate([
        ("duplicate","Save logs"),("conflict","Save logs"),("none","Save logs"),("duplicate","xyz"),("none","xyz")])]
    r=ev.evaluate(rows,"sequence",0.65)
    assert (r["TP"],r["FP"],r["FN"],r["TN"]) == (2,1,1,1)
    assert r["precision"] == r["recall"] == r["f1"] == pytest.approx(2/3)
    assert r["by_relation"]["conflict"]["selected"] == 1
    data,pairs=ev.load_pairs(ROOT/"detection/data/candidate_mcr4_pairs.json")
    assert len(pairs) == 48


def test_segmentation_validator_accepts_dataset_and_rejects_bad_spans(tmp_path):
    import shutil
    import json
    folder=ROOT/"data/segmentation_mcr4_student_b"
    validator=load("seg_mcr4_validate",folder/"validate.py")
    assert validator.validate(folder) == {"documents":4,"requirements":21,"non_requirements":8}
    copied=tmp_path/"dataset"
    shutil.copytree(folder,copied)
    p=copied/"access.gold.json"
    gold=json.loads(p.read_text())
    gold["requirements"][0]["char_start"] += 1
    p.write_text(json.dumps(gold))
    with pytest.raises(ValueError, match="span mismatch"):
        validator.validate(copied)


def test_invalid_pipeline_candidate_config_fails_before_any_run():
    with pytest.raises(ValueError, match="method"):
        DetectConfig(candidate_method="unknown")
    with pytest.raises(ValueError, match="threshold"):
        DetectConfig(candidate_threshold=2)


def test_sign_out_is_not_canonicalized_to_sign_in():
    assert "login" in candidate_tokens("sign in")
    assert "login" not in candidate_tokens("sign out")


def test_hybrid_respects_supplied_empty_pairs_and_threshold():
    records = extract_bytes(b"The relay shall close within 2 seconds.\nThe relay shall close within 5 seconds.\n", "limits.txt").records
    config = DetectConfig(candidate_method="hybrid", candidate_threshold=1, prompt_file="detect_v1.md")
    assert Detector(MockClient(), config).run(records).stats["pairs_total"] == 0
    result = Detector(MockClient(), DetectConfig(candidate_method="hybrid", prompt_file="detect_v1.md")).run(records, candidate_pairs=[])
    assert result.stats["pairs_total"] == 0
    assert result.stats["candidate_pairs_source"] == "supplied"
