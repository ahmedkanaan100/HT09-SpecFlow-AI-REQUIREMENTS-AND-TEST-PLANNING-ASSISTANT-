"""Guided demo (Week 12): one click analyses a pre-loaded specification through the same path as an upload, so
the tour can show every stage, including the requirement highlighted on the original PDF."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from specflow_detect import api
from specflow_detect.llm_client import MockClient

DEMO = Path(__file__).resolve().parents[2] / "extraction" / "samples" / "door_controller_spec_v1.pdf"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.delenv("SPECFLOW_DEMO_DOC", raising=False)
    yield monkeypatch
    api.set_client_for_tests(None)


@pytest.fixture
def client(env):
    api.set_client_for_tests(MockClient())
    return TestClient(api.app)


def test_demo_info_describes_the_preloaded_document(client):
    if not DEMO.exists():
        pytest.skip("demo PDF not present")
    info = client.get("/api/demo").json()
    assert info["available"] and info["filename"] == DEMO.name and info["bytes"] == DEMO.stat().st_size
    assert info["default_mode"] == "mock" and info["live_available"] is False


def test_demo_runs_the_full_upload_path_including_the_pdf(client):
    if not DEMO.exists():
        pytest.skip("demo PDF not present")
    out = client.post("/api/analyze/demo", json={"mode": "auto"}).json()
    assert out["mode"] == "full" and len(out["workspace"]["requirements"]) == 16
    assert out["workspace"]["findings"] and out["workspace"]["test_cases"]
    assert out["input_note"].startswith("Guided demo: pre-loaded door_controller_spec_v1.pdf")
    doc = out["document"]
    assert doc["available"] and doc["has_file"] and doc["matches_workspace"] and len(doc["pages"]) == 2
    assert client.get("/api/document/file").content == DEMO.read_bytes()
    run = client.get(f"/api/runs/{out['history_id']}").json()
    assert run["label"] == "demo:door_controller_spec_v1.pdf" and run["status"] == "ok"
    assert run["stages"][0]["detail"]["demo"] is True


def test_demo_without_a_body_uses_the_server_mode(client):
    if not DEMO.exists():
        pytest.skip("demo PDF not present")
    assert client.post("/api/analyze/demo").status_code == 200


def test_quick_mode_never_calls_the_model_even_on_a_live_server(env):
    """A presenter can run the tour instantly; the run is recorded as mock, so it is never mistaken for model output."""
    if not DEMO.exists():
        pytest.skip("demo PDF not present")
    env.setenv("SPECFLOW_CLIENT", "anthropic")
    env.delenv("ANTHROPIC_API_KEY", raising=False)   # a model call would fail with 503
    api.set_client_for_tests(None)
    c = TestClient(api.app)
    info = c.get("/api/demo").json()
    assert info["default_mode"] == "live" and info["live_available"] is True
    out = c.post("/api/analyze/demo", json={"mode": "mock"})
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["summary"]["detection"]["is_mock"] is True
    assert c.get(f"/api/runs/{body['history_id']}").json()["is_mock"] is True


def test_bad_mode_and_missing_document(client, env, tmp_path):
    assert client.post("/api/analyze/demo", json={"mode": "fast"}).status_code == 422
    env.setenv("SPECFLOW_DEMO_DOC", str(tmp_path / "nope.pdf"))
    assert client.get("/api/demo").json()["available"] is False
    r = client.post("/api/analyze/demo")
    assert r.status_code == 404 and "nope.pdf" in r.json()["detail"]
