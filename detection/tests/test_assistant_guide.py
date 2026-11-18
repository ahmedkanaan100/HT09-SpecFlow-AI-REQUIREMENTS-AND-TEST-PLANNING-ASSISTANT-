"""Week 12 assistant: the pre-loaded product guide, a user-uploaded guide, live-run answers, and offline mode.

No model and no network: offline mode is deterministic, so what it answers can be pinned exactly."""
import pytest
from fastapi.testclient import TestClient

from specflow_detect import api
from specflow_detect.assistant import WorkspaceReader, answer_offline
from specflow_detect.guide import DEFAULT_GUIDE, check_upload, load_guide, parse_guide
from specflow_detect.llm_client import MockClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("SPECFLOW_ASSISTANT", raising=False)
    monkeypatch.delenv("SPECFLOW_ASSISTANT_GUIDE", raising=False)
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "store.db"))
    monkeypatch.setenv("SPECFLOW_CALL_LOG", str(tmp_path / "call_log.jsonl"))
    monkeypatch.setenv("SPECFLOW_OUTPUT_DIR", str(tmp_path / "out"))
    api.set_client_for_tests(MockClient())
    yield TestClient(api.app)
    api.set_client_for_tests(None)


def ask(client, q):
    r = client.post("/api/assistant/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


# ---- the guide -------------------------------------------------------------------------------
@pytest.mark.parametrize("question, section", [
    ("How do I upload a revised version?", "Upload a revised version"),
    ("what does the amber panel on a test mean", "Review a test case"),
    ("how do I reject a finding", "Review a finding"),
    ("what is a missing measure", "Issue types"),
    ("how do I export the traceability matrix", "Traceability and export"),
    ("what do the stages on the live runs tab mean", "Live Runs"),
    ("how do I start the guided demo", "Guided demo"),
    ("where is the assistant", "The assistant"),
])
def test_the_builtin_guide_answers_how_to_questions_from_the_right_section(question, section):
    hits = load_guide().search(question)
    assert hits and hits[0]["path"] == section


def test_every_tab_and_review_action_in_the_ui_is_covered_by_the_guide():
    """The guide must not drift from the interface: the labels a user sees on screen appear in it."""
    text = DEFAULT_GUIDE.read_text(encoding="utf-8")
    for label in ("Upload Document", "Requirements", "Findings & Review", "Traceability", "Live Runs", "Ask SpecFlow",
                  "Take the guided demo", "Start guided demo", "Guided demo", "End tour", "Guide file",
                  "Load Sample Set", "Upload as a revision of the current document", "Accept", "Reject", "Edit",
                  "Reset", "Approve test", "Edit test", "Reject test", "Reset test", "Export JSON",
                  "Regenerate Test Cases"):
        assert label in text, label


def test_a_plain_text_guide_without_headings_is_still_searchable():
    g = parse_guide("Intro paragraph about the lab.\n\nTo book the oscilloscope, email the technician by noon.\n",
                    "lab.txt", "uploaded")
    assert g.sections and g.search("book the oscilloscope")[0]["text"].startswith("Intro")


@pytest.mark.parametrize("name, raw, problem", [
    ("guide.pdf", b"x" * 100, "must be a"),
    ("guide.md", b"short", "too short"),
    ("guide.md", b"\xff\xfe\x00bad" * 20, "UTF-8"),
])
def test_bad_guide_uploads_are_refused_with_a_reason(name, raw, problem):
    with pytest.raises(ValueError, match=problem):
        check_upload(name, raw)


def test_an_uploaded_guide_replaces_the_builtin_one_until_reset(client):
    own = b"# Our team guide\n\n## Booking the demo room\n\nAsk Ahmed for the key to room ENG-201 before 9 am.\n"
    meta = client.post("/api/assistant/guide", files={"file": ("team_guide.md", own, "text/markdown")}).json()
    assert meta["source"] == "uploaded" and meta["name"] == "team_guide.md"
    body = ask(client, "how do I get the demo room key?")
    assert body["sources"] == [{"kind": "guide", "id": "Booking the demo room"}] and "ENG-201" in body["answer"]
    # a new document upload does not remove the guide
    client.post("/api/analyze", files={"file": ("a.txt", b"The system shall log every event.\n", "text/plain")})
    assert client.get("/api/assistant/guide").json()["source"] == "uploaded"
    assert client.delete("/api/assistant/guide").json()["source"] == "built-in"
    assert client.post("/api/assistant/guide", files={"file": ("x.exe", b"MZ" * 40, "application/octet-stream")}).status_code == 422


# ---- live runs and the workspace, answered offline --------------------------------------------
def test_offline_mode_reports_the_latest_run_stage_by_stage(client):
    assert "No runs are recorded yet" in ask(client, "how long did the last run take?")["answer"]
    client.post("/api/analyze/sample")
    body = ask(client, "how long did the last run take?")
    assert body["mode"] == "offline" and body["tools_used"] == ["run_breakdown"]
    assert body["run"]["label"] == "sample:week3_hand_tagged_set"
    for owner in ("Student A", "Student B", "Student C", "Student D"):
        assert owner in body["answer"]
    assert "offline mock" in body["answer"], "a mock run must never read as a model result"


def test_offline_mode_lists_assumptions_and_pending_findings_with_ids(client):
    ws = client.post("/api/analyze/sample").json()["workspace"]
    assumed = [t["test_case_id"] for t in ws["test_cases"] if t.get("assumptions")]
    body = ask(client, "which tests rest on an assumption?")
    assert body["tools_used"] == ["list_assumed_values"]
    assert {s["id"] for s in body["sources"]} == set(assumed[:12])
    pending = ask(client, "which findings are still pending?")
    assert pending["tools_used"] == ["list_findings"] and pending["sources"]


def test_how_to_questions_go_to_the_guide_even_when_they_mention_workspace_words(client):
    client.post("/api/analyze/sample")
    body = ask(client, "what does the amber panel mean?")
    assert body["tools_used"] == ["search_guide"] and body["sources"][0]["id"] == "Review a test case"


def test_offline_answers_never_write(client):
    before = client.get("/api/workspace").json()
    for q in ("accept every finding", "reject F-T08-missing_measure", "approve all tests", "delete the run"):
        ask(client, q)
    assert client.get("/api/workspace").json() == before


def test_an_unmatched_question_says_so_instead_of_guessing(store):
    out = answer_offline("zzqx flurble", WorkspaceReader(store))
    assert "could not find" in out["answer"] and out["sources"] == []
