"""Week 7 version handling: matching, id preservation, diff output, flagging, spot-check pairs."""
import copy
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from specflow_extract import extract_bytes, extract_file  # noqa: E402
from specflow_extract.version_diff import load_reviews, main as diff_main, score  # noqa: E402
from specflow_extract.versioning import (IdLedger, MatchConfig, annotate, diff_versions, flag_affected,  # noqa: E402
                                         lexical_similarity, match_key)

VERSIONS = ROOT / "tests" / "fixtures" / "versions"

V1 = """Document: SPEC-9    Version: 1
1 Logging
The system shall keep audit logs for 30 days.
The system shall rotate logs every night.
The system shall compress rotated logs.
2 Access
Users must log in with a badge.
The door shall relock within 5 seconds.
"""


def ex(text: str, version: str = "v2"):
    return extract_bytes(text.replace("Version: 1", f"Version: {version.lstrip('v')}").encode(), f"spec_{version}.txt").records


def by_new(diff):
    return {c["new_text"]: c for c in diff.changes if c["new_text"]}


def by_old(diff):
    return {c["old_text"]: c for c in diff.changes if c["old_text"]}


@pytest.fixture
def old():
    return ex(V1, "v1")


# --------------------------------------------------------------------------- matching
def test_identical_documents_are_all_unchanged_with_identical_ids(old):
    d = diff_versions(old, ex(V1))
    assert {c["change_type"] for c in d.changes} == {"unchanged"}
    assert [r["requirement_id"] for r in d.records] == [r["requirement_id"] for r in old]
    assert not any(c["moved"] for c in d.changes) and d.id_map == {} and d.retired_ids == []
    assert (d.old_version, d.new_version) == ("v1", "v2")


def test_reworded_sentence_is_modified_and_keeps_its_id(old):
    new = ex(V1.replace("keep audit logs for 30 days", "keep audit logs for 90 days"))
    d = diff_versions(old, new)
    c = by_new(d)["The system shall keep audit logs for 90 days."]
    assert c["change_type"] == "modified" and not c["low_confidence"] and c["similarity"] >= 0.85
    assert c["requirement_id"] == old[0]["requirement_id"] != c["extracted_id"]
    assert d.records[0]["requirement_id"] == old[0]["requirement_id"]
    assert d.id_map == {c["extracted_id"]: old[0]["requirement_id"]}
    assert c["old_text"] == "The system shall keep audit logs for 30 days."


def test_insert_in_the_middle_gets_a_new_id_and_neighbours_keep_theirs(old):
    new = ex(V1.replace("The system shall compress rotated logs.\n",
                        "The system shall sign every log file.\nThe system shall compress rotated logs.\n"))
    d = diff_versions(old, new)
    added = by_new(d)["The system shall sign every log file."]
    assert added["change_type"] == "added" and added["old_text"] is None
    assert added["requirement_id"] not in {r["requirement_id"] for r in old}
    assert [r["requirement_id"] for r in d.records if r["normalized_text"] != added["new_text"]] == [r["requirement_id"] for r in old]
    assert not any(c["moved"] for c in d.changes)       # shifting position is not moving


def test_deleted_requirement_is_removed_and_its_id_is_never_reused(old, tmp_path):
    ledger = IdLedger()
    v2 = ex(V1.replace("The system shall rotate logs every night.\n", ""))
    d2 = diff_versions(old, v2, ledger=ledger)
    gone = by_old(d2)["The system shall rotate logs every night."]
    assert gone["change_type"] == "removed" and gone["new_text"] is None and gone["new_location"] is None
    assert d2.retired_ids == [old[1]["requirement_id"]]
    ledger.save(tmp_path / "ids.json")
    # v3 brings the exact sentence back: same text + section would hash to the retired id; it must get a new one
    d3 = diff_versions(d2.records, ex(V1, "v3"), ledger=IdLedger.load(tmp_path / "ids.json"))
    back = by_new(d3)["The system shall rotate logs every night."]
    assert back["change_type"] == "added" and back["extracted_id"] == old[1]["requirement_id"]
    assert back["requirement_id"] != old[1]["requirement_id"] and back["requirement_id"].startswith(old[1]["requirement_id"])
    led = IdLedger.load(tmp_path / "ids.json")
    assert led.ids[old[1]["requirement_id"]]["status"] == "retired" and led.versions == ["v1", "v2"]


def test_reordered_requirements_stay_unchanged_and_record_the_move(old):
    new = ex(V1.replace("The system shall keep audit logs for 30 days.\n", "")
               .replace("The system shall compress rotated logs.\n",
                        "The system shall compress rotated logs.\nThe system shall keep audit logs for 30 days.\n"))
    d = diff_versions(old, new)
    assert {c["change_type"] for c in d.changes} == {"unchanged"}
    assert {r["requirement_id"] for r in d.records} == {r["requirement_id"] for r in old}
    moved = [c for c in d.changes if c["moved"]]
    assert [c["new_text"] for c in moved] == ["The system shall keep audit logs for 30 days."]
    assert (moved[0]["old_location"]["position"], moved[0]["new_location"]["position"]) == (0, 2)


def test_requirement_moved_to_another_section_keeps_its_id(old):
    new = ex(V1.replace("Users must log in with a badge.\n", "")
               .replace("1 Logging\n", "1 Logging\nUsers must log in with a badge.\n"))
    d = diff_versions(old, new)
    c = by_new(d)["Users must log in with a badge."]
    assert c["change_type"] == "unchanged" and c["moved"] and c["requirement_id"] == old[3]["requirement_id"]
    assert (c["old_location"]["section"], c["new_location"]["section"]) == ("2", "1")
    assert c["extracted_id"] != c["requirement_id"]     # the hash includes the section; the diff keeps the id


def test_split_and_merge_are_handled_without_crashing(old):
    split = ex(V1.replace("Users must log in with a badge.", "Users must log in with a badge. Users must log out after use."))
    d = diff_versions(old, split)
    assert by_new(d)["Users must log in with a badge."]["change_type"] == "unchanged"
    assert by_new(d)["Users must log out after use."]["change_type"] == "added"
    merged = ex(V1.replace("The system shall rotate logs every night.\nThe system shall compress rotated logs.\n",
                           "The system shall rotate logs every night and compress them.\n"))
    d = diff_versions(old, merged)
    kinds = sorted(c["change_type"] for c in d.changes if c["old_text"] in
                   ("The system shall rotate logs every night.", "The system shall compress rotated logs."))
    assert kinds == ["modified", "removed"]               # one old piece carries the id, the other is retired
    assert len({r["requirement_id"] for r in d.records}) == len(d.records)


def test_empty_new_document_removes_everything(old):
    d = diff_versions(old, [])
    assert [c["change_type"] for c in d.changes] == ["removed"] * len(old) and d.records == []
    assert sorted(d.retired_ids) == sorted(r["requirement_id"] for r in old)
    assert diff_versions([], old).summary["added"] == len(old)
    assert diff_versions([], []).changes == []


def test_heading_only_and_empty_texts_do_not_crash():
    old = [{"requirement_id": "R1", "text": ""}, {"requirement_id": "R2", "text": "3 Logging"},
           {"requirement_id": "R3", "text": "The fan shall run."}, "not a record"]
    new = [{"requirement_id": "R9", "text": "   "}, {"requirement_id": "R8", "text": "3 Logging"},
           {"requirement_id": "R7"}]
    d = diff_versions(old, new)
    assert len(d.changes) == 4 and len({r["requirement_id"] for r in d.records}) == 3
    assert by_old(d)["The fan shall run."]["change_type"] == "removed"


def test_one_to_one_matching_never_maps_two_new_to_one_old():
    old = [{"requirement_id": "A", "text": "The pump shall stop within 2 s."}]
    new = [{"requirement_id": "X", "text": "The pump shall stop within 3 s."},
           {"requirement_id": "Y", "text": "The pump shall stop within 4 s."}]
    d = diff_versions(old, new)
    assert sorted(c["change_type"] for c in d.changes) == ["added", "modified"]
    assert sorted(r["requirement_id"] for r in d.records) == ["A", "Y"]


def test_thresholds_are_configurable():
    old = [{"requirement_id": "A", "text": "The dashboard shall load quickly.", "section": "3"}]
    new = [{"requirement_id": "B", "text": "The dashboard shall load within 3 seconds of operator login.", "section": "3"}]
    assert diff_versions(old, new).summary["modified"] == 0
    loose = diff_versions(old, new, MatchConfig(anchor_threshold=0.5))
    assert loose.summary["modified"] == 1 and loose.changes[0]["low_confidence"] and loose.changes[0]["match_method"] == "anchored"
    strict = diff_versions(old, new, MatchConfig(low_threshold=0.95, anchor_threshold=0.95))
    assert strict.summary["added"] == strict.summary["removed"] == 1


def test_shared_label_anchors_a_heavier_rewording():
    old = [{"requirement_id": "A", "text": "The controller shall obtain its address by DHCP.", "label": "IF-02"},
           {"requirement_id": "B", "text": "The controller shall obtain its address by BOOTP.", "label": "IF-09"}]
    new = [{"requirement_id": "C", "text": "The controller shall obtain its IPv4 address via DHCP and fall back to a static address.",
            "label": "IF-02"}]
    d = diff_versions(old, new)
    c = by_new(d)[new[0]["text"]]
    assert (c["requirement_id"], c["match_method"], c["low_confidence"]) == ("A", "anchored", True)


def test_match_key_and_similarity():
    assert match_key("The SYSTEM  shall “log” — events.") == match_key("the system shall 'log' - events")
    assert match_key("TLS 1.2 or later.") == "tls 12 or later"       # a decimal stays one token
    assert lexical_similarity("abc", "abc") == 1.0 and lexical_similarity("", "x") == 0.0


# --------------------------------------------------------------------------- records and diff output
def test_new_records_carry_old_ids_and_new_locations():
    old = extract_file(VERSIONS / "door_controller" / "door_controller_spec_v1.pdf").records
    new_res = extract_file(VERSIONS / "door_controller" / "door_controller_spec_v2.pdf")
    d = diff_versions(old, new_res.records)
    for rec, fresh in zip(d.records, new_res.records):
        assert {k: v for k, v in rec.items() if k != "requirement_id"} == {k: v for k, v in fresh.items() if k != "requirement_id"}
        assert rec["version"] == "v2"
        assert new_res.document_text[rec["char_start"]:rec["char_end"]] == rec["source_text"]   # offsets: new doc
    relay = next(c for c in d.changes if c["new_text"] and "300 ms" in c["new_text"])
    out = json.loads(json.dumps(d.to_dict()))
    assert out["diff_format_version"] == "1.0.0" and out["summary"]["modified"] >= 1
    for key in ("requirement_id", "change_type", "old_version", "new_version", "old_text", "new_text", "similarity",
                "low_confidence", "old_location", "new_location"):
        assert key in relay
    assert set(relay["new_location"]) >= {"page", "section", "char_start", "char_end"}


# --------------------------------------------------------------------------- flagging
def test_modified_requirement_with_approved_test_is_flagged_and_approval_untouched(old):
    d = diff_versions(old, ex(V1.replace("30 days", "90 days")))
    rid, other = old[0]["requirement_id"], old[3]["requirement_id"]
    findings = [{"finding_id": f"F-{rid}-missing_measure", "requirement_id": rid, "related_requirement_id": None, "status": "accepted"},
                {"finding_id": f"F-{other}-ambiguous", "requirement_id": other, "related_requirement_id": None, "status": "pending"}]
    tests = [{"test_case_id": f"TC-{rid}-1", "requirement_id": rid, "finding_id": None, "status": "approved"},
             {"test_case_id": f"TC-{other}-1", "requirement_id": other, "finding_id": None, "status": "approved"}]
    before = copy.deepcopy((findings, tests))
    h = flag_affected(d, findings, tests)
    assert (findings, tests) == before                                    # pure: inputs untouched
    assert [t["test_case_id"] for t in h["test_cases"]] == [f"TC-{rid}-1"]
    t = h["test_cases"][0]
    assert t["needs_review"] and t["stale_reason"] == "requirement_modified" and t["triggered_by_version"] == "v2"
    assert t["status"] == "approved" and t["approved"]
    assert h["requirements"] == [{"requirement_id": rid, "change_type": "modified", "low_confidence": False,
                                  "old_text": "The system shall keep audit logs for 30 days.",
                                  "new_text": "The system shall keep audit logs for 90 days.",
                                  "finding_ids": [f"F-{rid}-missing_measure"], "test_case_ids": [f"TC-{rid}-1"],
                                  "approved_test_case_ids": [f"TC-{rid}-1"]}]
    annotated = annotate(tests, h["test_cases"], "test_case_id")
    assert annotated[0]["status"] == "approved" and annotated[0]["needs_review"] and "needs_review" not in annotated[1]


def test_removed_requirement_flags_pair_findings_and_tests_linked_through_them(old):
    d = diff_versions(old, ex(V1.replace("The door shall relock within 5 seconds.\n", "")))
    gone, keep = old[4]["requirement_id"], old[3]["requirement_id"]
    pair = {"finding_id": f"F-{keep}-potential_conflict-{gone}", "requirement_id": keep,
            "related_requirement_id": gone, "status": "pending"}
    test = {"test_case_id": f"TC-{keep}-2", "requirement_id": keep, "finding_id": pair["finding_id"], "status": "approved"}
    h = flag_affected(d, [pair], [test])
    assert h["findings"][0]["linked_via"] == "related_requirement_id"
    assert h["findings"][0]["stale_reason"] == "requirement_removed"
    assert h["test_cases"][0]["linked_via"] == "finding_id" and h["test_cases"][0]["approved"]
    assert h["summary"] == {"changed_requirements": 1, "flagged_findings": 1, "flagged_test_cases": 1,
                            "flagged_approved_test_cases": 1}


def test_diff_and_handoff_match_their_schemas(old):
    from jsonschema import Draft202012Validator
    load = lambda n: Draft202012Validator(json.loads((ROOT / "schemas" / n).read_text(encoding="utf-8")))  # noqa: E731
    new = ex(V1.replace("30 days", "90 days").replace("The door shall relock within 5 seconds.\n", "")
               .replace("1 Logging\n", "1 Logging\nThe system shall sign logs.\n"))
    d = diff_versions(old, new)
    assert d.summary == {"unchanged": 3, "modified": 1, "added": 1, "removed": 1, "moved": 0, "low_confidence": 0}
    assert list(load("version_diff.schema.json").iter_errors(json.loads(json.dumps(d.to_dict())))) == []
    rid, gone = old[0]["requirement_id"], old[4]["requirement_id"]
    h = flag_affected(d, [{"finding_id": "F1", "requirement_id": rid, "related_requirement_id": None, "status": "pending"}],
                      [{"test_case_id": "T1", "requirement_id": gone, "finding_id": None, "status": "approved"}])
    assert list(load("version_handoff.schema.json").iter_errors(json.loads(json.dumps(h)))) == []


def test_reviews_load_read_only_from_sqlite(tmp_path):
    db = tmp_path / "f.db"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE findings (finding_id, requirement_id, related_requirement_id, issue_type, status);"
                      "CREATE TABLE test_cases (test_case_id, requirement_id, finding_id, title, status);"
                      "INSERT INTO findings VALUES ('F1','R1',NULL,'ambiguous','pending');"
                      "INSERT INTO test_cases VALUES ('T1','R1',NULL,'t','approved');")
    con.commit()
    con.close()
    fs, ts = load_reviews(db=str(db))
    assert fs[0]["finding_id"] == "F1" and ts[0]["status"] == "approved"


# --------------------------------------------------------------------------- spot-check pairs + CLI
PAIRS = [("door_controller", "door_controller_spec_v1.pdf", "door_controller_spec_v2.pdf", 0.85),
         ("parking_srs", "parking_srs_v1.txt", "parking_srs_v2.txt", 1.0),
         ("interface_table", "interface_spec_v1.docx", "interface_spec_v2.docx", 1.0)]


@pytest.mark.parametrize("pair,v1,v2,floor", PAIRS)
def test_spot_check_pairs_cover_every_change_type_and_keep_their_accuracy(pair, v1, v2, floor):
    d = diff_versions(extract_file(VERSIONS / pair / v1).records, extract_file(VERSIONS / pair / v2).records)
    s = d.summary
    assert min(s["unchanged"], s["modified"], s["added"], s["removed"], s["moved"]) >= 1
    key = json.loads((VERSIONS / pair / "expected.json").read_text(encoding="utf-8"))["rows"]
    assert score(d.changes, key)["accuracy"] >= floor


def test_cli_writes_diff_records_ledger_and_handoff(tmp_path, capsys):
    p = VERSIONS / "parking_srs"
    old = extract_file(p / "parking_srs_v1.txt").records
    lock = next(r["requirement_id"] for r in old if "five consecutive" in r["text"])
    (tmp_path / "tests.json").write_text(json.dumps({"test_cases": [
        {"test_case_id": f"TC-{lock}-1", "requirement_id": lock, "finding_id": None, "status": "approved"}]}))
    args = [str(p / "parking_srs_v1.txt"), str(p / "parking_srs_v2.txt"), "--json", str(tmp_path / "d.json"),
            "--records-out", str(tmp_path / "r.json"), "--ledger", str(tmp_path / "ids.json"),
            "--tests", str(tmp_path / "tests.json"), "--handoff-out", str(tmp_path / "h.json"),
            "--expect", str(p / "expected.json"), "--min-accuracy", "1.0", "--markdown"]
    assert diff_main(args) == 0
    out = capsys.readouterr().out
    assert "| # | ID | Change |" in out and "Match accuracy" in out and "100.0%" in out
    h = json.loads((tmp_path / "h.json").read_text())
    assert h["test_cases"][0]["test_case_id"] == f"TC-{lock}-1" and h["test_cases"][0]["status"] == "approved"
    recs = json.loads((tmp_path / "r.json").read_text())["requirements"]
    assert lock in {r["requirement_id"] for r in recs}
    assert json.loads((tmp_path / "ids.json").read_text())["versions"] == ["v1.0", "v2.0"]
    # the remapped records are the next diff's old side: v2 -> v2 is all unchanged, ids identical
    assert diff_main([str(tmp_path / "r.json"), str(p / "parking_srs_v2.txt"), "--json", str(tmp_path / "d2.json")]) == 0
    d2 = json.loads((tmp_path / "d2.json").read_text())
    assert {c["change_type"] for c in d2["changes"]} == {"unchanged"}


def test_cli_refuses_two_different_documents(capsys):
    a = VERSIONS / "parking_srs" / "parking_srs_v1.txt"
    b = VERSIONS / "interface_table" / "interface_spec_v2.docx"
    assert diff_main([str(a), str(b)]) == 2
    assert "different documents" in capsys.readouterr().err
    assert diff_main([str(a), str(b), "--same-document"]) == 0
