"""Ali Aljasim's real extraction output through the detection chain (replaces the old .txt stand-in)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from specflow_detect import api
from specflow_detect.llm_client import MockClient
from specflow_detect.pipeline import DetectConfig, Detector, load_requirements_file
from specflow_detect.schemas import load_schema
from specflow_extract import extract_file
from conftest import store  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT.parent / "extraction/samples"
REAL_OUTPUT = SAMPLES / "door_controller_spec_v1.requirements.json"


def test_real_extraction_file_loads_and_matches_the_upstream_schema():
    reqs = load_requirements_file(REAL_OUTPUT)          # envelope {..., "requirements": [...]} is accepted
    v = Draft202012Validator(load_schema("upstream/requirement.schema.json"))
    assert len(reqs) == 16 and all(list(v.iter_errors(r)) == [] for r in reqs)


def test_every_extracted_requirement_is_checked_none_rejected(store):
    """All three formats of the same spec: no record is lost to detection's pre-checks
    (empty / heading / invalid id), including split pieces, and every quote is grounded."""
    for ext in ("txt", "pdf", "docx"):
        reqs = extract_file(SAMPLES / f"door_controller_spec_v1.{ext}").records
        res = Detector(MockClient(), DetectConfig(), store=store).run(reqs, [], input_label=ext)
        assert res.rejected_inputs == [], ext
        assert res.stats["requirements_checked"] == len(reqs), ext
        assert res.stats["rejected_findings"] == 0, ext
        texts = {r["requirement_id"]: r["text"] for r in reqs}
        for f in res.findings:
            assert texts[f["requirement_id"]][f["evidence_char_start"]:f["evidence_char_end"]] == f["evidence_quote"], ext


def test_stable_ids_keep_reviewer_decisions_across_formats(store):
    """Same spec as .txt then .pdf: same ids, so a reviewer decision survives the re-run."""
    txt = extract_file(SAMPLES / "door_controller_spec_v1.txt").records
    Detector(MockClient(), DetectConfig(), store=store).run(txt, [])
    fid = store.get_findings()[0]["finding_id"]
    store.update_finding(fid, status="accepted")
    pdf = extract_file(SAMPLES / "door_controller_spec_v1.pdf").records
    Detector(MockClient(), DetectConfig(), store=store).run(pdf, [])
    assert {f["finding_id"]: f["status"] for f in store.get_findings()}[fid] == "accepted"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    api.set_client_for_tests(MockClient())
    yield TestClient(api.app)
    api.set_client_for_tests(None)


def test_api_accepts_pdf_and_docx_uploads(client):
    for ext, mime in (("pdf", "application/pdf"),
                      ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")):
        name = f"door_controller_spec_v1.{ext}"
        out = client.post("/api/analyze", files={"file": (name, (SAMPLES / name).read_bytes(), mime)})
        assert out.status_code == 200, out.text
        ws = out.json()["workspace"]
        assert len(ws["requirements"]) >= 16 and all(r["source_doc"] == name for r in ws["requirements"])
        assert all(r["requirement_id"].startswith("REQ-") for r in ws["requirements"])
        assert all(s["detection"]["status"] == "checked" for s in ws["requirement_status"].values())
        assert "Ali Aljasim extraction" in out.json()["input_note"]


def test_api_accepts_the_real_extraction_json(client):
    out = client.post("/api/analyze", files={"file": (REAL_OUTPUT.name, REAL_OUTPUT.read_bytes(), "application/json")})
    assert out.status_code == 200 and len(out.json()["workspace"]["requirements"]) == 16
