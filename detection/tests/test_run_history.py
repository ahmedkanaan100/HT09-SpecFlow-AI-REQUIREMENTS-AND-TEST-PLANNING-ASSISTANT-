"""Week 12: every analysis through the API leaves an end-to-end record (all four modules + the browser),
which re-runs never wipe and which the UI can poll while a run is in progress."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from specflow_detect import api
from specflow_detect.llm_client import MockClient
from specflow_detect.run_history import STAGES, RunTracker, build_record, with_client_timing

ROOT = Path(__file__).resolve().parents[1]
DOOR = ROOT.parent / "extraction" / "samples" / "door_controller_spec_v1.pdf"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    api.set_client_for_tests(MockClient())
    yield TestClient(api.app)
    api.set_client_for_tests(None)


def stage_keys(record):
    return [s["key"] for s in record["stages"]]


def test_an_upload_records_every_module_in_order(client):
    if not DOOR.exists():
        pytest.skip("Ali's sample PDF not present")
    out = client.post("/api/analyze", files={"file": (DOOR.name, DOOR.read_bytes(), "application/pdf")}).json()
    rec = client.get(f"/api/runs/{out['history_id']}").json()
    assert stage_keys(rec) == [k for k, _, _ in STAGES]
    owners = {s["key"]: s["owner"] for s in rec["stages"]}
    assert owners["extract"].startswith("Student A") and owners["candidate_pairs"].startswith("Student B")
    assert owners["detection"].startswith("Student C") and owners["frontend"].startswith("Student D")
    ext = rec["stages"][0]
    assert ext["seconds"] > 0 and ext["detail"]["format"] == ".pdf" and ext["detail"]["requirements"] == 16
    assert rec["status"] == "ok" and rec["is_mock"] is True and rec["counts"]["requirements"] == 16
    assert rec["counts"]["test_cases"] == len(out["workspace"]["test_cases"]) > 0
    # the candidate stage is split out of detection, and the browser stage waits for the UI's report
    assert next(s for s in rec["stages"] if s["key"] == "candidate_pairs")["detail"]["source"] == "automatic"
    assert rec["stages"][-1]["state"] == "waiting for the browser" and rec["client_timing"] is None


def test_history_survives_a_rerun_and_a_new_document(client):
    client.post("/api/analyze/sample")
    client.post("/api/analyze/sample")
    client.post("/api/analyze", files={"file": ("a.txt", b"The system shall log every event.\n", "text/plain")})
    runs = client.get("/api/runs").json()
    assert [r["label"] for r in runs["history"]] == ["upload:a.txt", "sample:week3_hand_tagged_set",
                                                     "sample:week3_hand_tagged_set"]
    assert runs["active"] is None and [s["key"] for s in runs["stages"]] == [k for k, _, _ in STAGES]
    assert client.get("/api/runs?limit=1").json()["history"][0]["label"] == "upload:a.txt"


def test_the_browser_reports_its_timing_into_the_same_record(client):
    hid = client.post("/api/analyze/sample").json()["history_id"]
    r = client.post(f"/api/runs/{hid}/client-timing", json={"round_trip_ms": 1250.0, "render_ms": 85.0})
    assert r.status_code == 200
    rec = client.get(f"/api/runs/{hid}").json()
    fe = rec["stages"][-1]
    assert fe["key"] == "frontend" and fe["seconds"] == 0.085 and fe["detail"]["round_trip_s"] == 1.25
    assert rec["end_to_end_s"] == 1.335 and rec["client_timing"]["render_ms"] == 85.0
    assert client.post("/api/runs/9999/client-timing", json={"round_trip_ms": 1, "render_ms": 1}).status_code == 404
    assert client.post(f"/api/runs/{hid}/client-timing", json={"round_trip_ms": -1, "render_ms": 1}).status_code == 422


def test_a_failed_run_is_recorded_as_a_failure(client):
    class Broken(MockClient):
        def complete(self, *a, **k):
            raise RuntimeError("model unreachable")
    api.set_client_for_tests(Broken())
    with pytest.raises(RuntimeError):
        client.post("/api/analyze/sample")
    rec = client.get("/api/runs").json()["history"][0]
    assert rec["status"] == "error" and "model unreachable" in rec["error"]
    assert client.get("/api/runs").json()["active"] is None          # the tracker is released


def test_the_tracker_shows_finished_stages_while_running():
    t = RunTracker()
    assert t.snapshot() is None
    t.start("upload:x.pdf", "full", "mock", "m", 0.4, {"requirements": 3})
    t.progress("detection", "started", None, {})
    snap = t.snapshot()
    assert snap["status"] == "running" and snap["current"] == "detection" and [s["key"] for s in snap["stages"]] == ["extract"]
    t.progress("detection", "finished", 2.0, {"findings": 1})
    assert [s["key"] for s in t.snapshot()["stages"]] == ["extract", "detection"]
    t.finish()
    assert t.snapshot() is None


def test_candidate_time_is_subtracted_from_detection():
    summary = {"detection": {"run_id": "r1", "model": "m", "is_mock": False, "prompt_version": "detect_v2",
                             "stats": {"candidate_detection_s": 0.25, "candidate_pairs_source": "automatic",
                                       "pairs_total": 4, "llm_calls": 3, "accepted_findings": 2,
                                       "input_tokens": 100, "output_tokens": 20}},
               "testgen": {"run_id": "r2", "prompt_version": "testgen_v1", "stats": {"llm_calls": 2,
                                                                                    "input_tokens": 50, "output_tokens": 30}}}
    rec = build_record(label="l", mode="full", client="anthropic", model=None, started_at="t", backend_s=5.0,
                       extract_s=0.5, extract_detail={}, summary=summary,
                       timings={"detection_and_pairs": 3.25, "test_generation": 1.0, "store_export": 0.05},
                       workspace_counts={"requirements": 5, "findings": 2, "test_cases": 5})
    sec = {s["key"]: s["seconds"] for s in rec["stages"]}
    assert sec == {"extract": 0.5, "candidate_pairs": 0.25, "detection": 3.0, "test_generation": 1.0,
                   "store_export": 0.05, "frontend": None}
    assert rec["counts"]["llm_calls"] == 5 and rec["counts"]["input_tokens"] == 150 and rec["is_mock"] is False
    assert with_client_timing(rec, 6000, 120)["end_to_end_s"] == 6.12
