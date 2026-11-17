"""End-to-end chain on the stubs + failure injection (retries, API errors, truncation, wrong ids)."""
import json
from pathlib import Path

from specflow_detect import constants as C
from specflow_detect.evaluation import evaluate, load_gold, requirement_records
from specflow_detect.llm_client import LLMResponse, MockClient, ScriptedClient
from specflow_detect.pipeline import DetectConfig, Detector, load_pairs_file, load_requirements_file
from specflow_detect.schemas import errors_for_finding
from conftest import entry, finding, req, store, tool_out  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def statuses(res):
    return {c["check_key"]: c["status"] for c in res.checks}


# ---- the real chain on Ali Aljasim / Khalid Kanaan stubs ---------------------------------------
def test_full_chain_on_stub_inputs_with_storage_and_call_log(store, tmp_path):
    reqs = load_requirements_file(ROOT / "stubs/extraction_output_stub.json")
    pairs = load_pairs_file(ROOT / "stubs/candidate_pairs_stub.json")
    log = tmp_path / "call_log.jsonl"
    res = Detector(MockClient(), DetectConfig(), store=store, call_log_path=log).run(reqs, pairs, input_label="stubs")

    assert res.stats["requirements_checked"] == 19 and res.stats["pairs_checked"] == 3
    assert res.stats["llm_calls"] == 4 and res.stats["rejected_findings"] == 0 and res.is_mock
    assert all(errors_for_finding(f) == [] for f in res.findings)

    pair_ids = {f["finding_id"] for f in res.findings if f["related_requirement_id"]}
    assert pair_ids == {"F-T16-potential_conflict-T17", "F-T18-duplicate_meaning-T19"}   # decoy T08~T11 -> nothing

    stored = store.get_findings()
    assert len(stored) == len(res.findings) and all(x["status"] == "pending" for x in stored)
    assert {c["check_key"] for c in store.get_checks()} >= {"T01", "T04", "T08~T11"}      # "checked, no issues" is stored too

    lines = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 4
    for rec in lines:
        assert {"input", "output", "latency_s", "input_tokens", "output_tokens", "batch_id", "prompt_version"} <= set(rec)


def test_evaluation_runs_on_a_run_and_counts_correctly():
    gold = load_gold(ROOT / "data/week3_hand_tagged_set.json")
    reqs = requirement_records(gold)
    res = Detector(MockClient()).run(reqs, gold["candidate_pairs"])
    rows, summary = evaluate(res.to_dict(), gold)
    assert summary["n_gold_rows"] == 15 and summary["is_mock"] is True
    assert {r["outcome"] for r in rows} <= {"TP", "FP", "FN"}
    # a deliberately wrong run: nothing detected -> recall 0, all FN
    empty = Detector(ScriptedClient([tool_out(*[entry(r["requirement_id"], []) for r in reqs[:8]]),
                                     tool_out(*[entry(r["requirement_id"], []) for r in reqs[8:16]]),
                                     tool_out(*[entry(r["requirement_id"], []) for r in reqs[16:]]),
                                     tool_out(*[entry(p["id_a"], [], related=p["id_b"]) for p in gold["candidate_pairs"]])])).run(reqs, gold["candidate_pairs"])
    _, s2 = evaluate(empty.to_dict(), gold)
    assert s2["overall"]["recall"] == 0.0 and s2["overall"]["fn"] == 15


# ---- failure injection ----------------------------------------------------------------------
REQS = [req("R1", "The dashboard shall load quickly."), req("R2", "The relay shall close within 1 s."), req("R3", "The UI shall be user-friendly.")]


def ok_entry(rid, findings=()):
    return entry(rid, list(findings))


def test_model_omits_a_requirement_then_the_missing_one_is_retried():
    scripted = ScriptedClient([
        tool_out(ok_entry("R1", [finding(quote="quickly")]), ok_entry("R2")),                 # R3 forgotten
        tool_out(ok_entry("R3", [finding("untestable", "user-friendly")])),
    ])
    res = Detector(scripted, DetectConfig()).run(REQS)
    assert len(scripted.calls) == 2 and res.stats["retries"] == 1
    assert "R3" in scripted.calls[1]["user"] and "R1" not in scripted.calls[1]["user"]       # only the missing one resent
    assert set(statuses(res).values()) == {C.CHECK_CHECKED} and len(res.findings) == 2


def test_api_errors_are_retried_and_a_persistent_one_is_recorded_not_crashed_on():
    """A transient error is retried and disappears; one that never clears leaves every requirement
    marked as an error carrying the reason, which is what the reviewer has to be able to see."""
    transient = ScriptedClient([
        LLMResponse(None, "scripted", 0.1, error="RateLimitError: slow down"),
        tool_out(ok_entry("R1"), ok_entry("R2"), ok_entry("R3")),
    ])
    res = Detector(transient, DetectConfig()).run(REQS)
    assert res.calls[0]["error"].startswith("RateLimitError") and res.stats["retries"] == 1
    assert set(statuses(res).values()) == {C.CHECK_CHECKED}

    persistent = ScriptedClient([LLMResponse(None, "scripted", error="boom"),
                                 LLMResponse(None, "scripted", error="boom")])
    res = Detector(persistent, DetectConfig(max_attempts=2)).run(REQS)
    assert set(statuses(res).values()) == {C.CHECK_ERROR} and res.stats["requirements_error"] == 3
    assert all("boom" in c["detail"] for c in res.checks)


def test_truncated_output_is_split_in_half_and_retried():
    two = REQS[:2]
    scripted = ScriptedClient([
        LLMResponse({"results": [ok_entry("R1")]}, "scripted", stop_reason="max_tokens"),   # cut off mid-answer: not trusted
        tool_out(ok_entry("R1", [finding(quote="quickly")])),
        tool_out(ok_entry("R2")),
    ])
    res = Detector(scripted, DetectConfig()).run(two)
    assert len(scripted.calls) == 3 and set(statuses(res).values()) == {C.CHECK_CHECKED} and len(res.findings) == 1


def test_wrong_requirement_id_is_rejected_and_the_real_one_is_retried():
    scripted = ScriptedClient([
        tool_out(ok_entry("R1"), ok_entry("R2"), ok_entry("R3 "),                              # typo'd id
                 ok_entry("R99", [finding()])),
        tool_out(ok_entry("R3")),
    ])
    res = Detector(scripted, DetectConfig()).run(REQS)
    assert {r["reason"] for r in res.rejected} == {"id_not_in_batch"} and set(statuses(res).values()) == {C.CHECK_CHECKED}


def test_all_findings_rejected_still_counts_as_checked_but_records_the_rejection():
    scripted = ScriptedClient([tool_out(ok_entry("R1", [finding(quote="a fabricated phrase")]), ok_entry("R2"), ok_entry("R3"))])
    res = Detector(scripted, DetectConfig()).run(REQS)
    c = next(c for c in res.checks if c["check_key"] == "R1")
    assert c["status"] == C.CHECK_CHECKED and c["findings_count"] == 0 and c["rejected_count"] == 1
    assert res.stats["ungrounded_evidence_rate"] == 1.0


def test_pairs_with_unknown_skipped_or_duplicate_ids_are_skipped_not_sent():
    reqs = [req("R1", "The relay shall close within 1 s."), req("R2", "The relay shall close in under 1 s."), req("H", "3.2 Heading")]
    pairs = [{"id_a": "R1", "id_b": "R2", "similarity": 0.9, "suspected_type": "duplicate"},
             {"id_a": "R2", "id_b": "R1"}, {"id_a": "R1", "id_b": "NOPE"}, {"id_a": "R1", "id_b": "H"}, {"id_a": "R1", "id_b": "R1"}]
    scripted = ScriptedClient([tool_out(ok_entry("R1"), ok_entry("R2")), tool_out(entry("R1", [], related="R2"))])
    res = Detector(scripted, DetectConfig()).run(reqs, pairs)
    assert res.stats["pairs_checked"] == 1 and res.stats["pairs_skipped"] == 4
    assert len(scripted.calls) == 2


def test_min_confidence_filter_drops_but_counts_low_confidence_findings():
    scripted = ScriptedClient([tool_out(ok_entry("R1", [finding(confidence=0.4)]), ok_entry("R2"), ok_entry("R3"))])
    res = Detector(scripted, DetectConfig(min_confidence=0.5)).run(REQS)
    assert res.findings == [] and res.stats["low_confidence_dropped"] == 1


def test_rerun_keeps_reviewer_decisions_and_prunes_stale_pending_findings(store):
    reqs = REQS[:2]
    first = ScriptedClient([tool_out(ok_entry("R1", [finding(quote="quickly")]), ok_entry("R2", [finding("untestable", "within 1 s", 0.6)]))])
    Detector(first, DetectConfig(), store=store).run(reqs, run_id="run-1")
    store.set_status("F-R1-missing_measure", "accepted")
    second = ScriptedClient([tool_out(ok_entry("R1", [finding(quote="quickly", confidence=0.99)]), ok_entry("R2"))])
    Detector(second, DetectConfig(), store=store).run(reqs, run_id="run-2")
    rows = {r["finding_id"]: r for r in store.get_findings()}
    assert rows["F-R1-missing_measure"]["status"] == "accepted" and rows["F-R1-missing_measure"]["confidence"] == 0.99
    assert "F-R2-untestable" not in rows            # stale pending finding pruned
