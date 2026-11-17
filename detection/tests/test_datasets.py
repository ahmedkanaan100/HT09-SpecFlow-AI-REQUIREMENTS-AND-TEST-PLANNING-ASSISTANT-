"""Integrity of the three evaluation sets, and proof that the MCRs describe them truthfully.

If a set is malformed, every number measured on it is wrong, so these are the tests that make the
reported precision and recall mean anything.

Replaces the former test_gold_set.py and test_evaluation_sets.py, which asserted the same invariants
over the Week 3 set twice. The shared invariants are now stated once and applied to every set by
looping inside the test; the per-set tests below cover only what is specific to that set's design.
"""
import json
from collections import Counter
from pathlib import Path

from specflow_detect import constants as C
from specflow_detect.evaluation import gold_keys, load_gold, requirement_records, source_text
from specflow_detect.validator import locate_quote

ROOT = Path(__file__).resolve().parents[1]
PATHS = {
    "week3": ROOT / "data/week3_hand_tagged_set.json",
    "adversarial": ROOT / "data/week8_adversarial_set.json",
    "group_sim": ROOT / "data/group_eval_set_SIMULATED.json",
    "student_b_draft": ROOT / "data/annotated_eval_set_v1_DRAFT.json",
    "probe_w12": ROOT / "data/week12_stacked_probe_set.json",
}
SETS = {name: load_gold(path) for name, path in PATHS.items()}


# ---- invariants that must hold for every set -------------------------------------------------
def test_every_evidence_quote_is_verbatim_in_its_requirement():
    """A gold quote that is not in the text would make the matching rule untestable."""
    bad = [(name, r["requirement_id"], lab["evidence_quote"])
           for name, gold in SETS.items() for r in gold["requirements"] for lab in r["labels"]
           if locate_quote(lab["evidence_quote"], r["text"]) is None]
    assert bad == []


def test_ids_are_unique_and_labels_are_well_formed():
    for name, gold in SETS.items():
        ids = [r["requirement_id"] for r in gold["requirements"]]
        assert len(ids) == len(set(ids)), f"{name} repeats a requirement id"
        for r in gold["requirements"]:
            where = f"{name}/{r['requirement_id']}"
            assert r["text"].strip(), where
            types = [lab["issue_type"] for lab in r["labels"]]
            assert len(types) == len(set(types)), f"{where} repeats an issue type"
            for lab in r["labels"]:
                assert lab["issue_type"] in C.ISSUE_TYPES, where
                if lab["issue_type"] in C.PAIR_ISSUE_TYPES:
                    assert lab["related_requirement_id"] in set(ids), where
                else:
                    assert lab.get("related_requirement_id") is None, where


def test_candidate_pairs_point_at_real_requirements_and_are_not_repeated():
    for name, gold in SETS.items():
        ids = {r["requirement_id"] for r in gold["requirements"]}
        seen = set()
        for p in gold["candidate_pairs"]:
            assert p["id_a"] in ids and p["id_b"] in ids, name
            assert p["id_a"] != p["id_b"], name
            key = frozenset((p["id_a"], p["id_b"]))
            assert key not in seen, f"{name} lists the pair {sorted(key)} twice"
            seen.add(key)


def test_every_pair_label_is_backed_by_a_candidate_pair():
    """The validator rejects a pair finding that is not in the candidate list, so a pair label with
    no candidate pair could never be found: it would be an automatic false negative."""
    for name, gold in SETS.items():
        candidates = {frozenset((p["id_a"], p["id_b"])) for p in gold["candidate_pairs"]}
        for r in gold["requirements"]:
            for lab in r["labels"]:
                if lab.get("related_requirement_id"):
                    key = frozenset((r["requirement_id"], lab["related_requirement_id"]))
                    assert key in candidates, f"{name}: {sorted(key)} is labelled but never offered"


def test_requirement_records_offsets_slice_back_to_the_text():
    for name, gold in SETS.items():
        src = source_text(gold)
        for rec in requirement_records(gold):
            assert src[rec["char_start"]:rec["char_end"]] == rec["text"], name
            assert set(rec) == {"requirement_id", "text", "source_doc", "version",
                                "page_section", "char_start", "char_end"}, name


# ---- the Week 3 development set --------------------------------------------------------------
def test_week3_composition_and_borderline_notes_match_the_mcr():
    gold = SETS["week3"]
    reqs = gold["requirements"]
    assert len(reqs) == 19
    assert Counter(r["category"] for r in reqs) == {
        "clean": 4, "ambiguous": 3, "missing_measure": 3, "untestable": 3,
        "stacked": 2, "conflict_pair": 2, "duplicate_pair": 2,
    }
    assert all(i.startswith("T") for i in (r["requirement_id"] for r in reqs))
    for r in reqs:                                      # the categories have to mean what they say
        if r["category"] == "stacked":
            assert len(r["labels"]) >= 2, r["requirement_id"]
        if r["category"] == "clean":
            assert r["labels"] == [], r["requirement_id"]
    notes = {r["requirement_id"]: r["notes"] for r in reqs}
    assert "BORDERLINE" in notes["T10"] and "BORDERLINE" in notes["T14"]


def test_week3_pairs_include_the_real_relationships_and_the_decoy():
    gold = SETS["week3"]
    pairs = {frozenset((p["id_a"], p["id_b"])) for p in gold["candidate_pairs"]}
    assert {frozenset(("T16", "T17")), frozenset(("T18", "T19"))} <= pairs   # the conflict + the duplicate
    assert frozenset(("T08", "T11")) in pairs                                # the decoy
    assert len(gold_keys(gold)) == 15


# ---- the Week 8 adversarial set --------------------------------------------------------------
def test_adversarial_families_and_decoys_are_built_as_described():
    gold = SETS["adversarial"]
    fams = Counter(r["family"] for r in gold["requirements"])
    assert set(fams) == {"perfect", "stacked", "near_duplicate_true", "near_duplicate_decoy"}
    assert all(not r["labels"] for r in gold["requirements"] if r["family"] == "perfect"), \
        "a 'perfect' requirement carrying a label is a contradiction"
    assert all(not r["labels"] for r in gold["requirements"] if r["family"] == "near_duplicate_decoy"), \
        "a decoy must have no gold label: the correct answer is silence"
    stacked = [r for r in gold["requirements"] if r["family"] == "stacked"]
    assert stacked and all(len(r["labels"]) >= 2 for r in stacked), "stacked requirements need 2+ issues"
    assert any(len(r["labels"]) >= 3 for r in stacked), "keep at least one 3-issue case"

    # the decoys only test anything if they are actually sent to the model
    decoy_ids = {r["requirement_id"] for r in gold["requirements"] if r["family"] == "near_duplicate_decoy"}
    decoy_pairs = [p for p in gold["candidate_pairs"] if {p["id_a"], p["id_b"]} <= decoy_ids]
    assert len(decoy_pairs) >= 3
    assert all(p["similarity"] >= 0.8 for p in decoy_pairs), "a low-similarity decoy is not a hard case"
    labelled = {k[1] for k in gold_keys(gold) if k[0] == "pair"}
    assert not any(f"{p['id_a']}~{p['id_b']}" in labelled for p in decoy_pairs)


# ---- the simulated group set -----------------------------------------------------------------
def test_simulated_group_set_is_loudly_marked_and_shaped_like_a_real_specification():
    meta = json.loads(PATHS["group_sim"].read_text(encoding="utf-8"))["meta"]
    assert "SIMULATED" in meta["status"]
    assert "NOT THE OFFICIAL" in meta["status"].upper()
    assert meta["warning"]
    assert "SIMULATED" in PATHS["group_sim"].name, "the filename itself must carry the warning"

    reqs = SETS["group_sim"]["requirements"]
    with_issue = sum(1 for r in reqs if r["labels"])
    assert len(reqs) >= 40, "too small to say anything about precision"
    assert 0.15 <= with_issue / len(reqs) <= 0.45, "issue density should look like a real document"
    assert len({r["source_doc"] for r in reqs}) >= 3, "a group set spans several documents"


# ---- the Student B annotated set (DRAFT) -----------------------------------------------------
def test_student_b_draft_is_marked_and_matches_the_segmentation_gold():
    """Same requirement ids and verbatim texts as Ali's segmentation gold, so one set scores every module."""
    gold = SETS["student_b_draft"]
    meta = gold["meta"]
    assert "DRAFT" in meta["status"] and "DRAFT" in PATHS["student_b_draft"].name
    seg = {}
    for doc in meta["documents"]:
        g = json.loads((ROOT.parent / "data/eval_set" / f"{Path(doc).stem}.gold.json").read_text(encoding="utf-8"))
        seg.update({r["gold_id"]: r["text"] for r in g["requirements"]})
    assert {r["requirement_id"]: r["text"] for r in gold["requirements"]} == seg


def test_student_b_draft_pair_design_is_true_to_the_detector():
    """Similarities are Khalid's real scores, decoys are silent and hard, and real pairs straddle the threshold."""
    from specflow_detect.candidate_detection import similarity_score
    gold = SETS["student_b_draft"]
    text = {r["requirement_id"]: r["text"] for r in gold["requirements"]}
    for p in gold["candidate_pairs"]:
        assert p["similarity"] == similarity_score(text[p["id_a"]], text[p["id_b"]])
    design = gold["meta"]["pair_design"]
    labelled = {k[1] for k in gold_keys(gold) if k[0] == "pair"}
    decoys = [d for d in design if d["relation"] == "none"]
    real = [d for d in design if d["relation"] != "none"]
    assert len(decoys) >= 3 and all(d["similarity"] >= 0.8 for d in decoys)
    assert not any(d["pair"] in labelled for d in decoys)
    assert {d["pair"] for d in real} == labelled
    assert any(d["similarity"] >= 0.65 for d in real) and any(d["similarity"] < 0.65 for d in real)
    assert Counter(d["relation"] for d in real) == {"duplicate": 3, "conflict": 3}
