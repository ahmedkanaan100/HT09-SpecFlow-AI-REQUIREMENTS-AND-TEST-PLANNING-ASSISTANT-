"""REST API used by Ahmed Kanaan's UI: shapes, reviewer decisions persisting, error states."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from specflow_detect import api
from specflow_detect.llm_client import LLMResponse, MockClient, ScriptedClient
from specflow_detect.schemas import errors_for_case, errors_for_finding

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    api.set_client_for_tests(MockClient())
    yield TestClient(api.app)
    api.set_client_for_tests(None)


def test_empty_workspace_is_well_formed(client):
    ws = client.get("/api/workspace").json()
    assert ws["requirements"] == [] and ws["findings"] == [] and ws["test_cases"] == []
    assert ws["runs"] == {"detection": None, "testgen": None}
    assert client.get("/api/health").json()["status"] == "ok"


def test_sample_run_serves_contract_shapes(client, tmp_path):
    out = client.post("/api/analyze/sample").json()
    ws = out["workspace"]
    assert len(ws["requirements"]) == 19 and out["summary"]["detection"]["is_mock"] is True
    assert all(errors_for_finding(f) == [] for f in ws["findings"])
    assert all(errors_for_case(t) == [] for t in ws["test_cases"])
    assert ws["requirement_status"]["T01"]["detection"]["status"] == "checked"
    assert ws["requirement_status"]["T01"]["testgen"]["status"] == "generated"
    assert (tmp_path / "out/findings.json").exists() and (tmp_path / "out/test_cases.json").exists()
    # pair findings are reachable from either requirement
    assert any(f["finding_id"] == "F-T16-potential_conflict-T17" for f in client.get("/api/findings?requirement_id=T17").json())


def test_reviewer_decisions_persist_across_reload_and_rerun(client):
    client.post("/api/analyze/sample")
    fid = "F-T16-potential_conflict-T17"
    r = client.patch(f"/api/findings/{fid}", json={"status": "not_accepted"})
    assert r.status_code == 200 and r.json()["status"] == "not_accepted"
    r = client.patch("/api/findings/F-T08-missing_measure", json={"explanation": "Reviewer: needs a load-time bound in seconds."})
    assert r.json()["status"] == "changed"
    tc = client.get("/api/test-cases?requirement_id=T01").json()[0]
    assert client.patch(f"/api/test-cases/{tc['test_case_id']}", json={"status": "approved"}).json()["status"] == "approved"

    client.post("/api/analyze/sample")                               # same document re-analysed
    by_id = {f["finding_id"]: f for f in client.get("/api/findings").json()}
    assert by_id[fid]["status"] == "not_accepted"
    assert by_id["F-T08-missing_measure"]["explanation"].startswith("Reviewer:")
    assert client.get(f"/api/test-cases?requirement_id=T01").json()[0]["status"] == "approved"


def test_regenerate_drops_tests_for_rejected_findings(client):
    client.post("/api/analyze/sample")
    fid = "F-T16-potential_conflict-T17"
    assert client.get(f"/api/test-cases?finding_id={fid}").json()
    client.patch(f"/api/findings/{fid}", json={"status": "not_accepted"})
    client.post("/api/test-cases/regenerate")
    assert client.get(f"/api/test-cases?finding_id={fid}").json() == []
    assert client.get("/api/test-cases?requirement_id=T16").json()[0]["finding_id"] is None   # now verified directly


def test_txt_upload_uses_extraction_and_new_document_resets_workspace(client):
    client.post("/api/analyze/sample")
    with open(ROOT / "samples/sample_requirements.txt", "rb") as fh:
        out = client.post("/api/analyze", files={"file": ("sample_requirements.txt", fh, "text/plain")}).json()
    ws = out["workspace"]
    by_text = {r["text"]: r["requirement_id"] for r in ws["requirements"]}
    assert len(by_text) == 9 and all(rid.startswith("REQ-") for rid in by_text.values())
    assert all(r["source_doc"] == "sample_requirements.txt" for r in ws["requirements"])   # old T* rows gone
    assert "Ali Aljasim extraction" in out["input_note"] and "automatic candidate detection" in out["input_note"]
    issue_by_req = {(f["requirement_id"], f["issue_type"]) for f in ws["findings"]}
    assert (by_text["The system should respond quickly."], "missing_measure") in issue_by_req
    assert (by_text["The interface should be user-friendly."], "untestable") in issue_by_req


def test_json_upload_in_student_a_format(client):
    reqs = json.loads((ROOT / "stubs/extraction_output_stub.json").read_text(encoding="utf-8"))[:5]
    body = json.dumps({"requirements": reqs, "candidate_pairs": []}).encode()
    out = client.post("/api/analyze", files={"file": ("a_output.json", body, "application/json")}).json()
    assert len(out["workspace"]["requirements"]) == 5


def test_upload_errors_are_clear(client):
    """A rejected upload must say why, with the right status: 415 unsupported, 422 unusable."""
    wrong = []
    for name, body, code in (("spec.pdf", b"%PDF-1.7", 422),
                             ("spec.doc", b"\xd0\xcf\x11\xe0", 415),
                             ("bad.json", b"{not json", 422),
                             ("empty.txt", b"Just a heading\n", 422)):
        r = client.post("/api/analyze", files={"file": (name, body, "application/octet-stream")})
        if r.status_code != code or not r.json().get("detail"):
            wrong.append({"file": name, "expected": code, "got": r.status_code, "body": r.json()})
    assert wrong == []


def test_patch_validation(client):
    client.post("/api/analyze/sample")
    assert client.patch("/api/findings/F-nope", json={"status": "accepted"}).status_code == 404
    assert client.patch("/api/findings/F-T08-missing_measure", json={"status": "done"}).status_code == 422
    assert client.patch("/api/findings/F-T08-missing_measure", json={}).status_code == 422
    tc = client.get("/api/test-cases").json()[0]["test_case_id"]
    assert client.patch(f"/api/test-cases/{tc}", json={"steps": []}).status_code == 422


def test_llm_failure_is_visible_not_silent(client):
    api.set_client_for_tests(ScriptedClient([LLMResponse(None, "m", error="APIConnectionError")] * 20))
    reqs = [{"requirement_id": "R1", "text": "The UI shall load quickly.", "source_doc": "x.txt"}]
    ws = client.post("/api/analyze/json", json={"requirements": reqs}).json()["workspace"]
    assert ws["requirement_status"]["R1"]["detection"]["status"] == "error"
    assert ws["findings"] == [] and ws["test_cases"] == []


@pytest.mark.parametrize("same_filename", [False, True],
                         ids=["new filename", "same filename"])
def test_revised_documents_preserve_only_unchanged_reviews(client, same_filename):
    """Kept parametrized deliberately: the two filename cases exercise different version-detection
    paths and each runs a full two-upload reviewer journey, so a failure must name which one broke."""
    def upload(version):
        name = f"week7_spec_{version}.txt"
        response = client.post("/api/analyze", files={"file": (
            "spec.txt" if same_filename else name, (ROOT / "samples" / name).read_bytes(), "text/plain")})
        assert response.status_code == 200, response.text
        return response.json()["workspace"]

    first = upload("v1")
    by_text = {r["text"]: r["requirement_id"] for r in first["requirements"]}
    stable = by_text["The system shall respond quickly."]
    removed = by_text["The display shall be user-friendly."]
    finding = next(f for f in first["findings"] if f["requirement_id"] == stable)
    old_finding = next(f for f in first["findings"] if f["requirement_id"] == removed)
    test = next(t for t in first["test_cases"] if t["requirement_id"] == stable)
    old_test = next(t for t in first["test_cases"] if t["requirement_id"] == removed)
    client.patch(f"/api/findings/{finding['finding_id']}", json={"explanation": "Reviewer retained explanation"})
    client.patch(f"/api/findings/{old_finding['finding_id']}", json={"status": "accepted"})
    client.patch(f"/api/test-cases/{test['test_case_id']}", json={"status": "approved"})
    client.patch(f"/api/test-cases/{old_test['test_case_id']}", json={"status": "approved"})

    revised = upload("v2")
    ids = {r["requirement_id"] for r in revised["requirements"]}
    assert stable in ids and removed not in ids
    assert all(r["version"] == "v2" for r in revised["requirements"])
    current_finding = next(f for f in revised["findings"] if f["finding_id"] == finding["finding_id"])
    assert current_finding["status"] == "changed"
    assert current_finding["explanation"] == "Reviewer retained explanation"
    assert next(t for t in revised["test_cases"] if t["test_case_id"] == test["test_case_id"])["status"] == "approved"
    assert all(f["requirement_id"] in ids and (not f["related_requirement_id"] or f["related_requirement_id"] in ids)
               for f in revised["findings"])
    fids = {f["finding_id"] for f in revised["findings"]}
    assert all(t["requirement_id"] in ids and (not t["finding_id"] or t["finding_id"] in fids)
               for t in revised["test_cases"])
    assert client.get(f"/api/findings?requirement_id={removed}").json() == []
    assert client.get(f"/api/test-cases?requirement_id={removed}").json() == []
    history = client.get("/api/versions").json()
    assert len(history) == 1
    assert next(t for t in history[0]["test_cases"] if t["test_case_id"] == old_test["test_case_id"])["status"] == "approved"
    assert client.get("/api/workspace").json() == revised
    upload("v2")
    assert len(client.get("/api/versions").json()) == 1


def test_changed_json_id_invalidates_pair_and_reviewed_tests(client):
    reqs = [{"requirement_id": rid, "text": "The system shall respond quickly.",
             "source_doc": "same.txt", "version": "v1"} for rid in ["R1", "R2"]]
    first = client.post("/api/analyze/json", json={"requirements": reqs}).json()["workspace"]
    pair = next(f for f in first["findings"] if f["related_requirement_id"])
    test = next(t for t in first["test_cases"] if t["finding_id"] == pair["finding_id"])
    client.patch(f"/api/findings/{pair['finding_id']}", json={"status": "accepted"})
    client.patch(f"/api/test-cases/{test['test_case_id']}", json={"status": "approved"})
    reqs[1]["text"] = "The service shall encrypt stored data using AES-256."
    # No test generation: invalid tests must still be removed immediately.
    revised = client.post("/api/analyze/json", json={"requirements": reqs, "generate_tests": False}).json()["workspace"]
    assert pair["finding_id"] not in {f["finding_id"] for f in revised["findings"]}
    assert test["test_case_id"] not in {t["test_case_id"] for t in revised["test_cases"]}
    assert not any(t["requirement_id"] == "R2" for t in revised["test_cases"])
    assert revised["testgen_checks"] == [] and revised["runs"]["testgen"] is None
    regenerated = client.post("/api/test-cases/regenerate").json()["workspace"]
    assert any(t["requirement_id"] == "R2" for t in regenerated["test_cases"])


def test_automatic_pairs_and_explicit_empty_override(client):
    reqs = [{"requirement_id": rid, "text": "The system shall respond quickly."} for rid in ["A", "B"]]
    automatic = client.post("/api/analyze/json", json={"requirements": reqs}).json()
    assert automatic["summary"]["detection"]["stats"]["pairs_checked"] == 1
    explicit = client.post("/api/analyze/json", json={"requirements": reqs, "candidate_pairs": []}).json()
    assert explicit["summary"]["detection"]["stats"]["pairs_checked"] == 0


def test_upload_generates_tests_when_the_form_field_is_omitted(client):
    """Regression: newer FastAPI turned an omitted bool form field into False (no tests generated)."""
    with open(ROOT / "samples/week7_spec_v1.txt", "rb") as fh:
        ws = client.post("/api/analyze", files={"file": ("week7_spec_v1.txt", fh)}).json()["workspace"]
    assert ws["test_cases"] and len(ws["testgen_checks"]) == len(ws["requirements"])
    with open(ROOT / "samples/week7_spec_v1.txt", "rb") as fh:
        ws = client.post("/api/analyze", files={"file": ("week7_spec_v1.txt", fh)}, data={"generate_tests": "false"}).json()
    assert ws["summary"]["testgen"] is None


@pytest.mark.parametrize("status", ["accepted", "not_accepted", "pending"])
def test_edit_survives_later_decision_and_rerun(client, status):
    client.post("/api/analyze/sample")
    fid = "F-T08-missing_measure"
    client.patch(f"/api/findings/{fid}", json={"explanation": "Reviewer: response must be under 2 seconds."})
    client.patch(f"/api/findings/{fid}", json={"status": status})
    client.post("/api/analyze/sample")
    saved = next(f for f in client.get("/api/workspace").json()["findings"] if f["finding_id"] == fid)
    assert saved["status"] == status
    assert saved["explanation"] == "Reviewer: response must be under 2 seconds."


def test_test_reviews_and_contracts_survive_reload(client):
    from specflow_detect.schemas import errors_for_requirement, errors_for_pair
    from specflow_detect.candidate_detection import detect_candidates
    raw = (ROOT / "samples/week8_review_v1.txt").read_bytes()
    result = client.post("/api/analyze", files={"file": ("week8_review_v1.txt", raw, "text/plain")})
    assert result.status_code == 200
    ws = result.json()["workspace"]
    assert ws["runs"]["detection"]["input_label"] == "upload:week8_review_v1.txt"
    assert all(not errors_for_requirement(r) for r in ws["requirements"])
    assert all(not errors_for_pair(p) for p in detect_candidates(ws["requirements"]))
    assert all(not errors_for_finding(f) for f in ws["findings"])
    assert all(not errors_for_case(t) for t in ws["test_cases"])
    texts = {r["requirement_id"]: r["text"] for r in ws["requirements"]}
    document_text = raw.decode()
    assert all(document_text[r["char_start"]:r["char_end"]] == r["source_text"] for r in ws["requirements"])
    assert all(texts[f["requirement_id"]][f["evidence_char_start"]:f["evidence_char_end"]] == f["evidence_quote"] for f in ws["findings"])
    tc = ws["test_cases"][0]
    path = f"/api/test-cases/{tc['test_case_id']}"
    assert client.patch(path, json={"title": "Reviewer edited test"}).json()["status"] == "changed"
    assert client.patch(path, json={"status": "approved"}).status_code == 200
    client.post("/api/test-cases/regenerate")
    reloaded = client.get("/api/test-cases").json()
    saved = next(t for t in reloaded if t["test_case_id"] == tc["test_case_id"])
    assert saved["status"] == "approved" and saved["title"] == "Reviewer edited test"


@pytest.mark.parametrize("payload", [
    {"requirements": [{"requirement_id": "X", "text": 42}]},
    {"requirements": [{"requirement_id": "X", "text": "The system shall log."}] * 2},
    {"requirements": [{"requirement_id": "X", "text": "The system shall log."}], "candidate_pairs": [{"id_a": "X", "id_b": "Y", "similarity": 2}]},
])
def test_invalid_upstream_contract_keeps_workspace(client, payload):
    client.post("/api/analyze/sample")
    before = client.get("/api/workspace").json()
    response = client.post("/api/analyze/json", json=payload)
    assert response.status_code == 422
    assert client.get("/api/workspace").json() == before


def test_workspace_reads_and_review_writes_are_rejected_during_active_run(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    started, release = Event(), Event()
    original = api.run_full_pipeline

    def slow_pipeline(*args, **kwargs):
        started.set()
        assert release.wait(timeout=5)
        return original(*args, **kwargs)

    initial = client.post("/api/analyze/sample").json()["workspace"]
    fid = initial["findings"][0]["finding_id"]
    tid = initial["test_cases"][0]["test_case_id"]
    monkeypatch.setattr(api, "run_full_pipeline", slow_pipeline)
    with ThreadPoolExecutor(max_workers=1) as executor:
        upload = executor.submit(client.post, "/api/analyze", files={
            "file": ("new.txt", b"The system shall retain audit logs for 30 days.", "text/plain"),
        })
        try:
            assert started.wait(timeout=3)
            assert client.get("/api/workspace").status_code == 409
            assert client.patch(f"/api/findings/{fid}", json={"status": "accepted"}).status_code == 409
            assert client.patch(f"/api/test-cases/{tid}", json={"status": "approved"}).status_code == 409
        finally:
            release.set()
        assert upload.result(timeout=5).status_code == 200
    assert client.get("/api/workspace").json()["requirements"][0]["source_doc"] == "new.txt"


@pytest.mark.parametrize("approve", [False, True])
def test_rerun_keeps_trace_links_when_a_pending_finding_disappears(client, approve):
    reqs = [{"requirement_id": "R", "text": "The system shall respond quickly."}]
    first = client.post("/api/analyze/json", json={"requirements": reqs}).json()["workspace"]
    finding = first["findings"][0]["finding_id"]
    test = first["test_cases"][0]["test_case_id"]
    if approve:
        assert client.patch(f"/api/test-cases/{test}", json={"status": "approved"}).status_code == 200
    api.set_client_for_tests(ScriptedClient([
        LLMResponse({"results": [{"requirement_id": "R", "related_requirement_id": None, "findings": []}]}, "scripted"),
    ]))
    second = client.post("/api/analyze/json", json={"requirements": reqs, "generate_tests": False}).json()["workspace"]
    assert {f["finding_id"] for f in second["findings"]} == ({finding} if approve else set())
    assert {t["test_case_id"] for t in second["test_cases"]} == ({test} if approve else set())
