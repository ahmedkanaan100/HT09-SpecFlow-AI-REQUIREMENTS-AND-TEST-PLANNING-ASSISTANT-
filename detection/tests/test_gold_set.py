"""Integrity of the Week 3 hand-tagged set - and proof that the MCR's description of it is true."""
from collections import Counter
from pathlib import Path

import pytest

from specflow_detect import constants as C
from specflow_detect.evaluation import gold_keys, load_gold, requirement_records, source_text

GOLD_PATH = Path(__file__).resolve().parents[1] / "data" / "week3_hand_tagged_set.json"


@pytest.fixture(scope="module")
def gold():
    return load_gold(GOLD_PATH)


def test_set_composition_matches_the_mcr(gold):
    reqs = gold["requirements"]
    assert len(reqs) == 19
    assert Counter(r["category"] for r in reqs) == {
        "clean": 4, "ambiguous": 3, "missing_measure": 3, "untestable": 3, "stacked": 2, "conflict_pair": 2, "duplicate_pair": 2,
    }


def test_ids_are_unique_and_safe(gold):
    ids = [r["requirement_id"] for r in gold["requirements"]]
    assert len(ids) == len(set(ids)) and all(i.startswith("T") for i in ids)


def test_every_label_is_valid_and_its_quote_is_verbatim(gold):
    ids = {r["requirement_id"] for r in gold["requirements"]}
    for r in gold["requirements"]:
        seen = set()
        for lab in r["labels"]:
            assert lab["issue_type"] in C.ISSUE_TYPES
            assert lab["issue_type"] not in seen, "at most one label per issue type per requirement"
            seen.add(lab["issue_type"])
            assert lab["evidence_quote"] in r["text"], r["requirement_id"]
            if lab["issue_type"] in C.PAIR_ISSUE_TYPES:
                assert lab["related_requirement_id"] in ids
            else:
                assert lab["related_requirement_id"] is None


def test_stacked_requirements_carry_two_labels_and_clean_ones_none(gold):
    for r in gold["requirements"]:
        if r["category"] == "stacked":
            assert len(r["labels"]) >= 2
        if r["category"] == "clean":
            assert r["labels"] == []


def test_borderline_calls_are_recorded_in_notes(gold):
    notes = {r["requirement_id"]: r["notes"] for r in gold["requirements"]}
    assert "BORDERLINE" in notes["T10"] and "BORDERLINE" in notes["T14"]


def test_candidate_pairs_stub_matches_the_gold_pairs(gold):
    ids = {r["requirement_id"] for r in gold["requirements"]}
    pairs = {frozenset((p["id_a"], p["id_b"])) for p in gold["candidate_pairs"]}
    assert all(set(p) <= ids for p in pairs)
    assert {frozenset(("T16", "T17")), frozenset(("T18", "T19"))} <= pairs      # the real conflict + duplicate
    assert frozenset(("T08", "T11")) in pairs                                    # the decoy
    assert len(gold_keys(gold)) == 15


def test_requirement_records_have_correct_offsets_into_the_source_document(gold):
    src = source_text(gold)
    for rec in requirement_records(gold):
        assert src[rec["char_start"]:rec["char_end"]] == rec["text"]
        assert set(rec) == {"requirement_id", "text", "source_doc", "version", "page_section", "char_start", "char_end"}
