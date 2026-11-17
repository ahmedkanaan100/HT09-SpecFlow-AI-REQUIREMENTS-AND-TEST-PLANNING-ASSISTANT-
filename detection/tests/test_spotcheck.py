"""Week 7: relationship checks and the manual spot-check sheet."""
import subprocess
import sys
from pathlib import Path

from specflow_detect.spotcheck import (
    F_EXPLANATION_OMITS_RELATED, F_LOW_CONFIDENCE, F_NO_CONTRADICTION_CUE, F_NO_SHARED_TERMS, F_NUMBERS_DIFFER,
    build_sheet, read_sheet, relationship_flags, score_sheet, write_sheet,
)

ROOT = Path(__file__).resolve().parents[1]


def pf(it="duplicate_meaning", rid="A", rel="B", conf=0.9, expl="Same as B."):
    return {"finding_id": f"F-{rid}-{it}-{rel}", "requirement_id": rid, "related_requirement_id": rel, "issue_type": it,
            "evidence_quote": "x", "confidence": conf, "explanation": expl}


def test_each_flag_fires_on_the_case_it_is_meant_to_catch():
    differing = ("The system shall lock an account after 5 failed sign-in attempts.",
                 "The system shall lock an account after 3 failed sign-in attempts.")
    assert F_NUMBERS_DIFFER in relationship_flags(pf(), *differing)

    no_cue = ("The dashboard shall show alarm status.", "The dashboard shall show door status.")
    assert F_NO_CONTRADICTION_CUE in relationship_flags(pf("potential_conflict"), *no_cue)

    flags = relationship_flags(pf(conf=0.55, expl="They overlap."), "The relay shall close within 1 s.",
                               "Reports shall be exported as PDF files.")
    assert {F_NO_SHARED_TERMS, F_EXPLANATION_OMITS_RELATED, F_LOW_CONFIDENCE} <= set(flags)


def test_nothing_is_flagged_when_the_relationship_is_sound():
    """The other half of the rule: a spot-check that flags good findings is noise, not a check."""
    same = ("The system shall lock a member account after 5 consecutive failed sign-in attempts.",
            "A member account must be locked after 5 failed sign-in attempts in a row.")
    assert relationship_flags(pf(expl="B states the same lock-out."), *same) == []

    real_conflict = ("Logs shall be kept for 365 days.", "Logs shall be deleted after 90 days.")
    assert F_NO_CONTRADICTION_CUE not in relationship_flags(pf("potential_conflict"), *real_conflict)

    # a single-requirement finding has no relationship to check at all
    assert relationship_flags({"issue_type": "ambiguous", "confidence": 0.1}, "a", "b") == []


REQS = [{"requirement_id": r, "text": t} for r, t in [
    ("A", "Logs shall be kept for 365 days."), ("B", "Logs shall be deleted after 90 days."),
    ("C", "The relay shall close within 1 s."), ("D", "Reports shall be exported as PDF files."),
    ("E", "Users shall reset passwords by email."), ("F", "The system shall provide email password reset."),
]]
FINDINGS = [pf("potential_conflict", "A", "B", expl="B deletes logs kept by A."),
            pf("duplicate_meaning", "C", "D", conf=0.6, expl="Overlap."),
            pf("duplicate_meaning", "E", "F", expl="F restates E."),
            {"finding_id": "F-A-ambiguous", "requirement_id": "A", "related_requirement_id": None, "issue_type": "ambiguous",
             "confidence": 0.9, "explanation": "x", "evidence_quote": "x"}]


def test_sheet_puts_flagged_first_skips_single_findings_and_round_trips(tmp_path):
    rows = build_sheet(FINDINGS, REQS, sample_unflagged=10)
    assert [r["finding_id"] for r in rows][0] == "F-C-duplicate_meaning-D" and len(rows) == 3
    assert rows[0]["requirement_text"].startswith("The relay") and rows[0]["related_text"].startswith("Reports")
    back = read_sheet(write_sheet(rows, tmp_path / "s.csv"))
    assert [r["finding_id"] for r in back] == [r["finding_id"] for r in rows]


def test_sampling_is_deterministic_and_keeps_all_flagged():
    many = [pf("duplicate_meaning", "E", "F", expl=f"F restates E {i}.") | {"finding_id": f"F-{i}"} for i in range(30)]
    a = build_sheet(many + FINDINGS[:2], REQS, sample_unflagged=5, seed=1)
    b = build_sheet(many + FINDINGS[:2], REQS, sample_unflagged=5, seed=1)
    assert a == b and len(a) == 6 and a[0]["auto_flags"]


def test_score_computes_precision_and_flag_usefulness():
    rows = [
        {"finding_id": "1", "issue_type": "duplicate_meaning", "auto_flags": "numbers_differ", "verdict": "does_not_hold"},
        {"finding_id": "2", "issue_type": "duplicate_meaning", "auto_flags": "", "verdict": "holds"},
        {"finding_id": "3", "issue_type": "potential_conflict", "auto_flags": "", "verdict": "Holds"},
        {"finding_id": "4", "issue_type": "potential_conflict", "auto_flags": "low_confidence", "verdict": "unsure"},
        {"finding_id": "5", "issue_type": "potential_conflict", "auto_flags": "", "verdict": ""},
        {"finding_id": "6", "issue_type": "potential_conflict", "auto_flags": "", "verdict": "maybe"},
    ]
    s = score_sheet(rows)
    assert s["reviewed"] == 4 and s["relationship_precision"] == round(2 / 3, 4)
    assert s["flagged_failure_rate"] == 1.0 and s["unflagged_failure_rate"] == 0.0
    assert s["by_issue_type"]["potential_conflict"]["relationship_precision"] == 1.0
    assert s["invalid_verdicts"] == [{"finding_id": "6", "verdict": "maybe"}]


def test_cli_make_and_score_on_the_store(tmp_path):
    db = tmp_path / "s.db"
    py = [sys.executable, str(ROOT / "scripts")]
    subprocess.run([sys.executable, str(ROOT / "scripts/run_pipeline.py"), "--requirements", str(ROOT / "stubs/extraction_output_stub.json"),
                    "--pairs", str(ROOT / "stubs/candidate_pairs_stub.json"), "--client", "mock", "--db", str(db),
                    "--findings-json", str(tmp_path / "f.json"), "--test-cases-json", str(tmp_path / "t.json"),
                    "--call-log", str(tmp_path / "c.jsonl"), "--out", str(tmp_path / "r.json"), "--tests-out", str(tmp_path / "tr.json")],
                   check=True, capture_output=True)
    sheet = tmp_path / "sheet.csv"
    out = subprocess.run([py[0], str(ROOT / "scripts/spotcheck_pairs.py"), "make", "--db", str(db), "--out", str(sheet)],
                         check=True, capture_output=True, text=True).stdout
    rows = read_sheet(sheet)
    assert len(rows) == 2 and "2 pair findings" in out
    for r in rows:
        r["verdict"] = "holds"
    write_sheet(rows, sheet)
    out = subprocess.run([py[0], str(ROOT / "scripts/spotcheck_pairs.py"), "score", "--sheet", str(sheet), "--out", str(tmp_path / "s.json")],
                         check=True, capture_output=True, text=True).stdout
    assert "relationship precision 1.0" in out
