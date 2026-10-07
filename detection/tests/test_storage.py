"""Storage rules that protect Ahmed Kanaan's reviewer workflow."""
import json

from specflow_detect.schemas import errors_for_finding
from specflow_detect.validator import make_finding_id
from conftest import store  # noqa: F401  (fixture)


def f(rid="R1", it="missing_measure", status="pending", conf=0.9, related=None):
    return {
        "finding_id": make_finding_id(rid, it, related), "requirement_id": rid, "issue_type": it,
        "evidence_quote": "quickly", "evidence_char_start": 10, "evidence_char_end": 17, "confidence": conf,
        "explanation": "x", "related_requirement_id": related, "status": status,
        "prompt_version": "detect_v1", "model": "m", "created_at": "2026-10-06T00:00:00Z",
    }


def test_rerun_updates_detection_fields_but_never_the_reviewer_status(store):
    store.upsert_findings([f(conf=0.6)], "run-1")
    store.set_status("F-R1-missing_measure", "accepted")
    store.upsert_findings([f(conf=0.95)], "run-2")
    row = store.get_findings()[0]
    assert row["status"] == "accepted" and row["confidence"] == 0.95


def test_prune_removes_only_stale_pending_findings(store):
    store.upsert_findings([f("R1"), f("R2"), f("R3")], "run-1")
    store.set_status("F-R2-missing_measure", "approved")      # reviewed -> must survive
    store.upsert_findings([f("R3")], "run-2")                  # R1, R2 no longer produced
    deleted = store.prune_stale("run-2", {"R1", "R2", "R3"}, set())
    ids = {x["finding_id"] for x in store.get_findings()}
    assert deleted == 1 and ids == {"F-R2-missing_measure", "F-R3-missing_measure"}


def test_prune_leaves_requirements_that_were_not_checked_this_run(store):
    store.upsert_findings([f("R1")], "run-1")
    assert store.prune_stale("run-2", {"R9"}, set()) == 0
    assert len(store.get_findings()) == 1


def test_pair_findings_are_pruned_by_unordered_pair_and_found_from_either_side(store):
    store.upsert_findings([f("R1", "potential_conflict", related="R2")], "run-1")
    assert [x["finding_id"] for x in store.get_findings(requirement_id="R2")] == ["F-R1-potential_conflict-R2"]
    assert store.prune_stale("run-2", set(), {"R1~R2"}) == 1


def test_export_json_is_schema_valid_and_includes_checks(store, tmp_path):
    store.upsert_findings([f("R1"), f("R2", "ambiguous")], "run-1")
    store.record_check({"check_key": "R3", "kind": "requirement", "status": "checked", "findings_count": 0}, "run-1")
    out = json.loads(store.export_json(tmp_path / "findings.json").read_text(encoding="utf-8"))
    assert out["schema_version"] == "1.0.0" and len(out["findings"]) == 2
    assert all(errors_for_finding(x) == [] for x in out["findings"])
    assert out["checks"][0]["check_key"] == "R3" and out["checks"][0]["findings_count"] == 0


def test_invalid_status_is_refused(store):
    store.upsert_findings([f()], "run-1")
    import pytest
    with pytest.raises(ValueError):
        store.set_status("F-R1-missing_measure", "done")
