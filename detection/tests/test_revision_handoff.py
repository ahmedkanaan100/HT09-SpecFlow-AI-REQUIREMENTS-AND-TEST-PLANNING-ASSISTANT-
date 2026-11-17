"""Matching edited requirements across versions: Student A's diff feeding Student C's incremental revision.

The agreed contract (carried over from MCR II/III): Ali Aljasim's extractor gives every requirement a
content-hash id, so on its own an edited requirement looks like one removal plus one addition and every reviewed
decision on it is orphaned. specflow_extract.version_diff matches the two versions by text and carries the old id
onto the edited requirement (`diff.records`). Those records go straight into detection's run_revision, which
compares by id and text, so the edit arrives as `modified` and its reviewed findings and tests follow it.

Uses the realistic v1.2 -> v1.3 revision of the Student B charging specification
(data/eval_set/revisions/charging_srs/, answer key in Ali's expected.json format).
"""
import json
from pathlib import Path

import pytest

from specflow_detect.llm_client import MockClient
from specflow_detect.service import run_full_pipeline, run_revision
from specflow_detect.versioning import (CH_ADDED, CH_MODIFIED, CH_REMOVED, CH_UNCHANGED, FLAG_EVIDENCE_MISSING,
                                        FLAG_REQUIREMENT_MODIFIED, FLAG_REQUIREMENT_REMOVED, classify_changes)
from specflow_extract import extract_file
from specflow_extract.version_diff import score
from specflow_extract.versioning import diff_versions
from conftest import store  # noqa: F401

PAIR = Path(__file__).resolve().parents[2] / "data/eval_set/revisions/charging_srs"
V1 = extract_file(PAIR / "charging_srs_v1.txt").records
V2 = extract_file(PAIR / "charging_srs_v2.txt").records
DIFF = diff_versions(V1, V2)
KEY = json.loads((PAIR / "expected.json").read_text(encoding="utf-8"))["rows"]


def by_text(records, start):
    return next(r["requirement_id"] for r in records if r["text"].startswith(start))


def reviewed_v1(store):
    """v1 analysed, then reviewed: the ambiguity on the faults requirement accepted, tests approved on a
    requirement that will be edited (idle fees), one that will move (operator lockout) and one that will go."""
    run_full_pipeline(V1, [], MockClient(), store)
    faults = by_text(V1, "Faults shall")
    store.update_finding(f"F-{faults}-ambiguous", status="accepted")
    approved = {}
    for start in ("Idle fees", "The system shall lock out an operator", "While charging"):
        tc = store.get_test_cases(requirement_id=by_text(V1, start))[0]["test_case_id"]
        store.update_test_case(tc, status="approved")
        approved[start] = tc
    return faults, approved


def test_the_answer_key_covers_every_kind_of_change_and_records_the_matchers_real_accuracy():
    kinds = {r["change"] for r in KEY} | ({"moved"} if any(r.get("moved") for r in KEY) else set())
    assert kinds == {"unchanged", "modified", "added", "removed", "moved"}
    sc = score(DIFF.changes, KEY)
    # 14/20 on 15 Nov 2026. The two misses are real limits, both on low-confidence or unmatched rows:
    # the withdrawn charging-time report is paired with the unrelated idle heartbeat (0.76, low confidence), and
    # the heavily reworded display requirement reads as removed + added. A drop below this is a regression.
    assert sc["accuracy"] >= 0.70
    wrong = [r for r in sc["rows"] if not r["ok"]]
    assert all(r["change"] in ("added", "removed", "modified") for r in wrong)


def test_without_the_diff_an_edit_orphans_its_reviewed_items(store):
    faults, approved = reviewed_v1(store)
    d = classify_changes(store.get_requirements(), V2)          # raw v2 extraction: new content-hash ids
    assert faults in d.ids(CH_REMOVED) and by_text(V1, "Idle fees") in d.ids(CH_REMOVED)


def test_with_the_diff_edits_arrive_as_modified_and_reviewed_items_follow_them(store):
    faults, approved = reviewed_v1(store)
    client = MockClient()
    res = run_revision(DIFF.records, [], client, store)

    # detection reaches the same verdict as Ali's diff for every requirement id
    ali = {c["requirement_id"]: c["change_type"] for c in DIFF.changes}
    ours = {c["requirement_id"]: c["change_type"] for c in res.diff.changes}
    assert ours == ali
    assert res.diff.counts == {CH_UNCHANGED: 8, CH_MODIFIED: 5, CH_ADDED: 3, CH_REMOVED: 1}
    assert res.detection.stats["requirements_total"] == 8          # only modified + added went to the model

    flags = {(f["item_id"], f["reason"]) for f in store.get_trace_flags()}
    assert (f"F-{faults}-ambiguous", FLAG_EVIDENCE_MISSING) in flags        # "appropriate" is gone: re-review
    assert (approved["Idle fees"], FLAG_REQUIREMENT_MODIFIED) in flags       # 15 -> 30 minutes: re-review
    assert not any(i == approved["The system shall lock out an operator"] for i, _ in flags)   # moved, unchanged

    # same id, same decision, new text: the trace survived the edit
    assert store.get_finding(f"F-{faults}-ambiguous")["status"] == "accepted"
    assert store.get_test_case(approved["Idle fees"])["status"] == "approved"
    new_text = {r["requirement_id"]: r["text"] for r in store.get_requirements()}
    assert new_text[by_text(V1, "Idle fees")].endswith("30 minutes after charging has finished.")


@pytest.mark.parametrize("wrong_row", ["While charging"])
def test_a_low_confidence_match_is_where_the_reviewer_should_look(wrong_row):
    """The matcher's one false pairing is marked low confidence, so it can be surfaced rather than trusted."""
    row = next(c for c in DIFF.changes if (c["old_text"] or "").startswith(wrong_row))
    assert row["change_type"] == CH_MODIFIED and row["low_confidence"] is True
