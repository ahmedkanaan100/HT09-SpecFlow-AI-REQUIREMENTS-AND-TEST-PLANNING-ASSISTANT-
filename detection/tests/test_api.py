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
    assert "Ali Aljasim extraction" in out["input_note"] and "STAND-IN" in out["input_note"]   # pairs still a stand-in
    issue_by_req = {(f["requirement_id"], f["issue_type"]) for f in ws["findings"]}
    assert (by_text["The system should respond quickly."], "missing_measure") in issue_by_req
    assert (by_text["The interface should be user-friendly."], "untestable") in issue_by_req


def test_json_upload_in_student_a_format(client):
    reqs = json.loads((ROOT / "stubs/extraction_output_stub.json").read_text(encoding="utf-8"))[:5]
    body = json.dumps({"requirements": reqs, "candidate_pairs": []}).encode()
    out = client.post("/api/analyze", files={"file": ("a_output.json", body, "application/json")}).json()
    assert len(out["workspace"]["requirements"]) == 5


@pytest.mark.parametrize("name,body,code", [
    ("spec.pdf", b"%PDF-1.7", 422),
    ("spec.doc", b"\xd0\xcf\x11\xe0", 415),
    ("bad.json", b"{not json", 422),
    ("empty.txt", b"Just a heading\n", 422),
])
def test_upload_errors_are_clear(client, name, body, code):
    r = client.post("/api/analyze", files={"file": (name, body, "application/octet-stream")})
    assert r.status_code == code and r.json()["detail"]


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
