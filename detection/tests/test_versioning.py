"""Week 7 (incremental revision mode): findings and tests stay traceable when requirements are added,
removed or changed. The default full-run path (archive + drop changed reviews) is covered in test_api.py."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from specflow_detect import api
from specflow_detect.llm_client import MockClient
from specflow_detect.service import run_full_pipeline, run_revision
from specflow_detect.versioning import (
    CH_ADDED, CH_MODIFIED, CH_REMOVED, CH_UNCHANGED, FLAG_EVIDENCE_MISSING, FLAG_REQUIREMENT_MODIFIED,
    FLAG_REQUIREMENT_REMOVED, classify_changes, filter_pairs_for_revision,
)
from conftest import req, store  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


# ---- classification -------------------------------------------------------------------------
def test_classify_by_id_and_text_unless_the_extractor_states_the_change_type():
    """Fallback is id-then-text comparison; when Student A's extractor supplies change_type, that wins."""
    old = [req("A", "The relay shall close within 1 s."), req("B", "Logs shall be kept 30 days."), req("C", "Old one.")]
    new = [req("A", "The relay shall close   within 1 s."), req("B", "Logs shall be kept 90 days."), req("D", "New one shall exist.")]
    d = classify_changes(old, new)
    assert (d.ids(CH_UNCHANGED), d.ids(CH_MODIFIED), d.ids(CH_ADDED), d.ids(CH_REMOVED)) == ({"A"}, {"B"}, {"D"}, {"C"})
    assert [r["requirement_id"] for r in d.new_requirements] == ["A", "B", "D"]
    assert next(c for c in d.changes if c["requirement_id"] == "B")["old_text"] == "Logs shall be kept 30 days."

    stated_old = [req("A", "x shall y."), req("B", "b shall c.")]
    stated_new = [dict(req("A", "x shall y."), change_type="modified"),
                  dict(req("B", "b shall c."), change_type="removed")]
    d = classify_changes(stated_old, stated_new)
    assert d.ids(CH_MODIFIED) == {"A"} and d.ids(CH_REMOVED) == {"B"} and len(d.new_requirements) == 1


def test_only_pairs_touching_changed_requirements_are_rejudged():
    pairs = [{"id_a": "A", "id_b": "B"}, {"id_a": "C", "id_b": "D"}, {"id_a": "A", "id_b": "GONE"}]
    assert filter_pairs_for_revision(pairs, {"A"}, {"A", "B", "C", "D"}) == [{"id_a": "A", "id_b": "B"}]


# ---- the incremental revision flow ---------------------------------------------------------------
V1 = [req("R1", "The system should respond quickly."), req("R2", "The interface should be user-friendly."),
      req("R3", "The system shall keep audit logs for 30 days."), req("R4", "The system shall delete all logs after 7 days.")]
V2 = [req("R1", "The system shall respond to user requests within 2 seconds."), V1[1], V1[2],
      req("R5", "The system shall notify the account owner by email when the account is locked.")]


def _v1_then_reviewed(store):
    run_full_pipeline(V1, [], MockClient(), store)
    store.update_finding("F-R1-missing_measure", status="accepted")     # R1 will be modified
    store.update_finding("F-R2-untestable", status="accepted")          # R2 stays unchanged
    tc4 = store.get_test_cases(requirement_id="R4")[0]["test_case_id"]  # R4 will be removed
    store.update_test_case(tc4, status="approved")
    return tc4


def test_revision_reruns_only_changed_requirements_and_flags_stale_decisions(store):
    tc4 = _v1_then_reviewed(store)
    tests_before = store.get_test_cases(requirement_id="R2")
    res = run_revision(V2, [], MockClient(), store)

    assert res.diff.counts == {"unchanged": 2, "modified": 1, "added": 1, "removed": 1}
    assert res.detection.stats["requirements_total"] == 2           # only R1 and R5 went to the LLM
    flags = {(f["item_id"], f["reason"]) for f in store.get_trace_flags()}
    assert ("F-R1-missing_measure", FLAG_EVIDENCE_MISSING) in flags     # "quickly" is gone from the new text
    assert (tc4, FLAG_REQUIREMENT_REMOVED) in flags                     # approved test of a removed requirement
    assert not any(i == "F-R2-untestable" for i, _ in flags)            # unchanged requirement: untouched

    statuses = {f["finding_id"]: f["status"] for f in store.get_findings()}
    assert statuses["F-R1-missing_measure"] == "accepted" and statuses["F-R2-untestable"] == "accepted"
    assert store.get_test_case(tc4)["status"] == "approved"             # reviewed item kept for the audit trail
    assert store.get_test_cases(requirement_id="R2") == tests_before
    assert store.get_test_cases(requirement_id="R5")                    # added requirement got a test
    assert all(t["finding_id"] != "F-R1-missing_measure" for t in store.get_test_cases())  # no test for stale finding
    assert len(store.get_versions()) == 1                               # previous state archived


def test_reviewer_action_clears_the_flag(store):
    _v1_then_reviewed(store)
    run_revision(V2, [], MockClient(), store)
    assert any(f["item_id"] == "F-R1-missing_measure" for f in store.get_trace_flags())
    store.update_finding("F-R1-missing_measure", status="not_accepted")
    assert not any(f["item_id"] == "F-R1-missing_measure" for f in store.get_trace_flags())


def test_reproduced_finding_on_modified_requirement_is_flagged_for_rereview(store):
    run_full_pipeline([req("A", "The dashboard shall load quickly.")], [], MockClient(), store, generate_tests=False)
    store.update_finding("F-A-missing_measure", status="accepted")
    run_revision([req("A", "The dashboard page shall load quickly.")], [], MockClient(), store, generate_tests=False)
    assert store.get_trace_flags()[0]["reason"] == FLAG_REQUIREMENT_MODIFIED


def test_no_changes_means_no_llm_calls(store):
    reqs = [req("A", "The dashboard shall load quickly.")]
    run_full_pipeline(reqs, [], MockClient(), store)
    client = MockClient()
    res = run_revision(reqs, None, client, store)
    assert client.calls == [] and res.detection is None and res.diff.counts["unchanged"] == 1


def test_automatic_candidate_detection_runs_against_unchanged_context(store):
    base = [req("A", "Users shall be able to reset their password by email."), req("B", "The relay shall close within 1 s.")]
    run_full_pipeline(base, [], MockClient(), store, generate_tests=False)
    v2 = base + [req("C", "Users shall be able to reset their passwords by email.")]
    res = run_revision(v2, None, MockClient(), store, generate_tests=False)
    assert res.detection.stats["requirements_total"] == 1 and res.detection.stats["pairs_total"] >= 1
    assert any({c["check_key"]} & {"A~C", "C~A"} for c in store.get_checks() if c["kind"] == "pair")


# ---- API (real extraction module, Ahmed's week7 samples) -----------------------------------------
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    api.set_client_for_tests(MockClient())
    yield TestClient(api.app)
    api.set_client_for_tests(None)


def _upload(client, name, **data):
    with open(ROOT / "samples" / name, "rb") as fh:
        return client.post("/api/analyze", files={"file": (name, fh)}, data=data).json()


def test_api_incremental_revision_keeps_and_flags_reviewed_items(client):
    v1 = _upload(client, "week7_spec_v1.txt")
    assert v1["mode"] == "full"
    by_text = {r["text"]: r["requirement_id"] for r in v1["workspace"]["requirements"]}
    display = by_text["The display shall be user-friendly."]
    fid = f"F-{display}-untestable"
    client.patch(f"/api/findings/{fid}", json={"status": "accepted"})

    out = _upload(client, "week7_spec_v2.txt", as_revision="true")
    ws = out["workspace"]
    assert out["mode"] == "revision"
    assert out["summary"]["revision"]["counts"] == {"unchanged": 2, "modified": 0, "added": 2, "removed": 1}
    assert out["summary"]["detection"]["stats"]["requirements_total"] == 2          # only the 2 added ones
    assert {f["item_id"]: f["reason"] for f in ws["trace_flags"]} == {fid: "requirement_removed"}
    assert next(f for f in ws["findings"] if f["finding_id"] == fid)["status"] == "accepted"
    assert {r["version"] for r in ws["requirements"]} == {"v2"}
    assert len(client.get("/api/versions").json()) == 1


def test_api_default_upload_still_uses_full_reconcile(client):
    _upload(client, "week7_spec_v1.txt")
    out = _upload(client, "week7_spec_v2.txt")
    assert out["mode"] == "full" and out["workspace"]["trace_flags"] == [] and out["workspace"]["version_changes"] == []
