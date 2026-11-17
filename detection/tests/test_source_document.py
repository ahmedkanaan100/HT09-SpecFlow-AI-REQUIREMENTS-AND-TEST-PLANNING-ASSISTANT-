"""Source document for highlighting (reported by the frontend tester, Week 12): after an upload the API must
return what the UI needs to draw each requirement's `highlight` boxes on the original PDF - the extracted
document text, the page sizes, and the original file itself."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from specflow_detect import api
from specflow_detect.llm_client import MockClient
from specflow_detect.storage import FindingStore

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT.parent / "extraction" / "samples"
DOOR = SAMPLES / "door_controller_spec_v1.pdf"
DOOR_V2 = ROOT / "samples" / "door_controller_spec_v2.txt"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    api.set_client_for_tests(MockClient())
    yield TestClient(api.app)
    api.set_client_for_tests(None)


def upload(client, path, **form):
    media = "application/pdf" if path.suffix == ".pdf" else "text/plain"
    r = client.post("/api/analyze", files={"file": (path.name, path.read_bytes(), media)}, data=form)
    assert r.status_code == 200, r.text
    return r.json()


def need(path):
    if not path.exists():
        pytest.skip(f"{path.name} not present")


def test_pdf_upload_returns_text_pages_and_file_for_highlighting(client):
    need(DOOR)
    out = upload(client, DOOR)
    meta = out["document"]
    assert meta["available"] and meta["has_text"] and meta["has_file"] and meta["matches_workspace"]
    assert meta["file_url"] == "/api/document/file" and meta["text_url"] == "/api/document"
    assert "document_text" not in meta            # the analyze response stays small; text comes from /api/document

    doc = client.get("/api/document").json()
    text, pages = doc["document_text"], doc["pages"]
    assert len(text) == doc["document_length"] > 0
    assert pages and all(p["width"] > 0 and p["height"] > 0 for p in pages)
    by_page = {p["page"]: p for p in pages}
    reqs = out["workspace"]["requirements"]
    assert len(reqs) == 16
    for r in reqs:
        assert text[r["char_start"]:r["char_end"]] == r["source_text"]
        spans = r["highlight"]
        assert "".join(text[h["char_start"]:h["char_end"]] for h in spans) == r["source_text"]
        for h in spans:
            page = by_page[h["page"]]
            assert page["char_start"] <= h["char_start"] <= h["char_end"] <= page["char_end"]
            assert h["boxes"], r["requirement_id"]
            for x0, top, x1, bottom in h["boxes"]:  # PDF points, top-left origin, inside the page
                assert 0 <= x0 < x1 <= page["width"] and 0 <= top < bottom <= page["height"]

    f = client.get("/api/document/file")
    assert f.status_code == 200 and f.content == DOOR.read_bytes()
    assert f.headers["content-type"] == "application/pdf"
    assert f.headers["content-disposition"].startswith("inline;") and DOOR.name in f.headers["content-disposition"]
    assert doc["file_sha256"] in f.headers["etag"]


def test_include_text_false_omits_the_text(client):
    need(DOOR)
    upload(client, DOOR)
    doc = client.get("/api/document", params={"include_text": "false"}).json()
    assert doc["available"] and doc["has_text"] and "document_text" not in doc


def test_revision_upload_replaces_the_document(client):
    need(DOOR), need(DOOR_V2)
    upload(client, DOOR)
    out = upload(client, DOOR_V2, as_revision="true")
    assert out["mode"] == "revision"
    doc = client.get("/api/document").json()
    assert doc["filename"] == DOOR_V2.name and doc["version"] == "v2" and doc["matches_workspace"]
    assert doc["pages"] == [] and doc["media_type"].startswith("text/plain")
    for r in out["workspace"]["requirements"]:
        assert doc["document_text"][r["char_start"]:r["char_end"]] == r["source_text"]
    assert client.get("/api/document/file").content == DOOR_V2.read_bytes()


def test_inputs_without_a_document_clear_it(client):
    need(DOOR)
    upload(client, DOOR)
    client.post("/api/analyze/sample")
    assert client.get("/api/document").json() == {
        "available": False, "has_text": False, "has_file": False, "matches_workspace": False,
        "text_url": None, "file_url": None}
    r = client.get("/api/document/file")
    assert r.status_code == 404 and "no original file" in r.json()["detail"]


def test_json_bundle_with_text_gives_text_but_no_file(client):
    need(DOOR)
    from specflow_extract import extract_bytes
    import json
    bundle = extract_bytes(DOOR.read_bytes(), DOOR.name).to_dict(include_text=True)
    out = client.post("/api/analyze", files={"file": ("door.json", json.dumps(bundle).encode(), "application/json")})
    assert out.status_code == 200, out.text
    meta = out.json()["document"]
    assert meta["available"] and meta["has_text"] and not meta["has_file"] and meta["file_url"] is None
    assert meta["matches_workspace"] and len(meta["pages"]) == len(bundle["pages"])
    assert client.get("/api/document/file").status_code == 404


def test_document_reads_wait_for_a_running_analysis(client):
    api._run_lock.acquire()
    try:
        assert client.get("/api/document").status_code == 409
        assert client.get("/api/document/file").status_code == 409
    finally:
        api._run_lock.release()


def test_store_clear_wipes_the_document(tmp_path):
    st = FindingStore(tmp_path / "s.db")
    st.set_document("a.pdf", "application/pdf", {"doc_id": "a", "version": "v1"}, "text", b"%PDF-1.4")
    assert st.get_document()["has_file"] and st.get_document_file()[2] == b"%PDF-1.4"
    st.clear()
    assert st.get_document() is None and st.get_document_file() is None
    st.close()
