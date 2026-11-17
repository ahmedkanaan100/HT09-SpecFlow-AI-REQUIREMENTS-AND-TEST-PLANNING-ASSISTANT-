"""Week 10 reviewer assistant: the gating, the read-only guarantee and the workspace views.

No network and no API key. The LLM itself is not under test here; what is under test is that the
assistant is off unless asked for, that it cannot reach anything that writes, and that the views it
offers describe the stored records faithfully.
"""
import pytest

from specflow_detect import api
from specflow_detect.assistant import (ENV_FLAG, Assistant, WorkspaceReader, assistant_enabled,
                                       langchain_available, status)
from specflow_detect.llm_client import MockClient
from specflow_detect.service import run_full_pipeline, run_revision
from conftest import req, store  # noqa: F401


@pytest.fixture
def reviewed(store):
    """A workspace with a decision made, then a revision that removes the requirement it was made on."""
    v1 = [req("A", "The dashboard shall load quickly."),
          req("B", "The controller shall log every badge read with a timestamp accurate to 1 second.")]
    run_full_pipeline(v1, [], MockClient(), store)
    store.update_finding("F-A-missing_measure", status="accepted")
    run_revision([req("B", "The controller shall log every badge read with a timestamp accurate to 1 second.")],
                 [], MockClient(), store, generate_tests=False)
    return store


# ---- gating -----------------------------------------------------------------------------------
def test_assistant_is_off_unless_explicitly_enabled(monkeypatch):
    """Default off, and only the documented affirmative values switch it on."""
    monkeypatch.delenv(ENV_FLAG, raising=False)
    assert assistant_enabled() is False
    s = status()
    assert s["enabled"] is False and s["ready"] is False and "disabled" in s["detail"]

    for value, expected in (("on", True), ("1", True), ("true", True), ("yes", True),
                            ("off", False), ("0", False), ("", False)):
        monkeypatch.setenv(ENV_FLAG, value)
        assert assistant_enabled() is expected, value

    monkeypatch.setenv(ENV_FLAG, "on")
    assert status()["read_only"] is True, "the status must state the read-only guarantee even when on"


def test_api_answers_offline_when_the_model_is_off(monkeypatch, tmp_path):
    """Week 12: with the model switched off the UI is told so, and still gets an answer from offline mode (no
    model call) instead of a 503. The answer says which mode produced it. An empty question is still a 422."""
    from fastapi.testclient import TestClient
    monkeypatch.delenv(ENV_FLAG, raising=False)
    monkeypatch.setenv("SPECFLOW_DB", str(tmp_path / "s.db"))
    client = TestClient(api.app)
    st = client.get("/api/assistant").json()
    assert st["ready"] is False and st["mode"] == "offline" and st["offline_available"] is True
    assert st["guide"]["source"] == "built-in" and "Review a finding" in st["guide"]["sections"]
    r = client.post("/api/assistant/ask", json={"question": "how do I reject a finding?"})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "offline" and body["read_only"] is True and "disabled" in body["note"]
    assert body["sources"][0] == {"kind": "guide", "id": "Review a finding"}
    assert client.post("/api/assistant/ask", json={"question": ""}).status_code == 422


# ---- the read-only guarantee ------------------------------------------------------------------
def test_the_reader_exposes_nothing_that_writes(reviewed):
    """If a method that mutates ever appears here, the assistant could call it."""
    reader = WorkspaceReader(reviewed)
    public = [n for n in dir(reader) if not n.startswith("_")]
    forbidden = ("update", "set", "delete", "insert", "upsert", "replace", "clear", "retire",
                 "flag", "record", "export", "prune", "archive", "run")
    assert not [n for n in public if any(n.startswith(f) for f in forbidden)], public


def test_the_reader_snapshots_instead_of_holding_the_store(reviewed):
    """It snapshots, so the agent's worker threads never touch the SQLite connection - which is
    both the read-only guarantee and the fix for SQLite's thread binding. Still answering after the
    store is closed is the observable proof that no live reference survived."""
    reader = WorkspaceReader(reviewed)
    assert not [v for v in vars(reader).values() if hasattr(v, "execute") or hasattr(v, "get_findings")]
    reviewed.close()
    assert reader.overview()["requirements"] >= 1
    assert isinstance(reader.list_stale_decisions(), list)


@pytest.mark.skipif(not langchain_available(), reason="langchain not installed (optional extra)")
def test_every_exposed_tool_is_a_read(reviewed):
    from specflow_detect.assistant import build_tools
    tools = build_tools(WorkspaceReader(reviewed))
    names = {t.name for t in tools}
    assert names == {"workspace_overview", "list_findings", "explain_finding", "list_assumed_values",
                     "list_stale_decisions", "describe_revision", "list_test_cases",
                     "search_guide", "list_runs", "run_breakdown"}
    assert all(t.description for t in tools), "a tool with no description cannot be used safely"


# ---- the views -------------------------------------------------------------------------------
def test_overview_counts_match_the_store(reviewed):
    reader = WorkspaceReader(reviewed)
    o = reader.overview()
    assert o["requirements"] == len(reviewed.get_requirements())
    assert o["findings"] == len(reviewed.get_findings())
    assert o["test_cases"] == len(reviewed.get_test_cases())
    assert o["decisions_flagged_for_re_review"] == len(reviewed.get_trace_flags())


def test_stale_decisions_carry_the_reason_and_the_old_text(reviewed):
    stale = WorkspaceReader(reviewed).list_stale_decisions()
    assert stale, "the revision removed a requirement a decision had been made on"
    row = stale[0]
    assert row["item_id"] == "F-A-missing_measure"
    assert row["reason"] == "requirement_removed"
    assert row["current_status"] == "accepted", "the assistant reports the decision; it never changes it"


def test_explain_finding_returns_the_record_or_an_error_for_an_unknown_id(reviewed):
    reader = WorkspaceReader(reviewed)
    out = reader.explain_finding("F-A-missing_measure")
    assert out["finding"]["issue_type"] == "missing_measure"
    assert out["finding"]["evidence_quote"]
    assert out["flagged_for_re_review"]

    missing = reader.explain_finding("F-does-not-exist")
    assert "error" in missing and "no finding" in missing["error"], \
        "an invented id must come back as an error the agent can report, not an empty record"


def test_list_assumed_values_reports_only_tests_with_an_assumption(store):
    run_full_pipeline([req("A", "The dashboard shall load quickly.")], [], MockClient(), store)
    rows = WorkspaceReader(store).list_assumptions()
    for row in rows:
        assert row["assumptions"], "a row with no assumption does not belong in this list"
        assert all(a["kind"] in ("threshold", "interpretation") for a in row["assumptions"])


def test_describe_revision_reports_counts_and_what_was_archived(reviewed):
    out = WorkspaceReader(reviewed).describe_revision()
    assert out["change_counts"].get("removed") == 1
    assert any(c["change_type"] == "removed" for c in out["changes"])
    assert "never changed automatically" in out["note"]


def test_filters_narrow_the_lists(reviewed):
    reader = WorkspaceReader(reviewed)
    assert all(f["status"] == "accepted" for f in reader.list_findings(status="accepted"))
    assert all(f["issue_type"] == "missing_measure"
               for f in reader.list_findings(issue_type="missing_measure"))


def test_ask_rejects_an_empty_question(reviewed):
    """Guard runs before any model is constructed, so this needs no LLM."""
    out = Assistant(reviewed).ask("   ")
    assert out["error"] and out["read_only"] is True
