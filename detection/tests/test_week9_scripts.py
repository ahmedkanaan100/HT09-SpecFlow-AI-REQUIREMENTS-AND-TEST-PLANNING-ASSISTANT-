"""Week 8/9 scripts run end to end offline: the adversarial evaluation and the demo readiness check.

Both are run as subprocesses with the mock client, because they set environment variables and open their
own stores. These tests prove the plumbing works; the numbers that go in the compliance report come from
the real-model runs.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXTRACTION = ROOT.parent / "extraction"


def run(script: str, *args, cwd=ROOT):
    env = {"PYTHONPATH": str(EXTRACTION), "PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(Path.home())}
    return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *args],
                          capture_output=True, text=True, cwd=cwd, env=env)


@pytest.fixture(scope="module")
def adversarial(tmp_path_factory):
    out = tmp_path_factory.mktemp("adv")
    r = run("run_adversarial.py", "--client", "mock", "--work", str(out / "work"), "--out", str(out / "out"))
    assert r.returncode == 0, r.stdout + r.stderr
    return out / "out", r.stdout


def test_adversarial_run_writes_the_evidence_and_the_three_required_rates(adversarial):
    """Week 8 asks for a false-positive rate, a false-negative rate and an ungrounded-evidence rate,
    plus the per-set artefacts the MCR cites."""
    out, _ = adversarial
    assert (out / "adversarial_detection.json").exists()
    assert (out / "adversarial_eval.csv").exists()
    summary = json.loads((out / "adversarial_eval_summary.json").read_text(encoding="utf-8"))
    assert summary["n_requirements"] == 25
    assert summary["n_gold_rows"] == 13

    adv = summary["adversarial"]
    over = adv["over_flagging"]
    assert 0.0 <= over["false_positive_rate_requirements"] <= 1.0
    assert 0.0 <= over["false_positive_rate_pairs"] <= 1.0
    assert summary["ungrounded_evidence_rate"] is not None
    for fam in ("perfect", "stacked", "near_duplicate_true", "near_duplicate_decoy"):
        assert fam in adv["by_family"]
    assert adv["by_family"]["stacked"]["false_negative_rate"] is not None
    assert len(adv["stacked_drop_merge_check"]) == 5


def test_adversarial_runs_on_the_simulated_group_set_without_families(tmp_path):
    """One script serves both sets: the group set has no 'family' field and must still be measurable."""
    r = run("run_adversarial.py", "--client", "mock", "--set", "data/group_eval_set_SIMULATED.json",
            "--name", "groupsim", "--no-tests", "--work", str(tmp_path / "w"), "--out", str(tmp_path / "o"))
    assert r.returncode == 0, r.stdout + r.stderr
    summary = json.loads((tmp_path / "o" / "groupsim_eval_summary.json").read_text(encoding="utf-8"))
    assert summary["n_requirements"] == 44
    over = summary["adversarial"]["over_flagging"]
    assert over["clean_requirements"] > 20, "clean requirements derived from the labels"
    assert len(over["decoy_pairs"]) == 2
    assert summary["adversarial"]["by_family"] == {}, "no families in this set, so no family rollup"


def test_demo_readiness_passes_every_stage_and_exports_the_traceability_matrix(tmp_path):
    """One run of the script, both assertions: the six stages pass, and the CSV export that Student
    D's traceability matrix is built from is written with the agreed columns."""
    r = run("demo_readiness.py", "--client", "mock", "--work", str(tmp_path / "w"), "--out", str(tmp_path / "o"))
    assert r.returncode == 0, r.stdout + r.stderr

    summary = json.loads((tmp_path / "o" / "demo_readiness.json").read_text(encoding="utf-8"))
    assert summary["demo_ready"] is True
    assert summary["stages_passed"] == summary["stages_total"] == 6
    assert [s["name"] for s in summary["stages"]] == [
        "ingest", "detect", "propose tests", "reviewer decision", "traceability", "schema drift"]
    assert all(c["pass"] for s in summary["stages"] for c in s["checks"])

    rows = (tmp_path / "o" / "traceability_matrix.csv").read_text(encoding="utf-8-sig").splitlines()
    header = rows[0].split(",")
    for col in ("requirement_id", "finding_ids", "test_case_ids", "finding_statuses", "test_statuses"):
        assert col in header
    assert len(rows) > 10, "one row per requirement"


def test_rubric_sheet_builds_from_a_run_and_leaves_reviewer_columns_empty(tmp_path):
    adv = run("run_adversarial.py", "--client", "mock", "--work", str(tmp_path / "w"), "--out", str(tmp_path / "o"))
    assert adv.returncode == 0, adv.stdout + adv.stderr
    sheet = tmp_path / "o" / "rubric.csv"
    r = run("make_rubric_sheet.py", "--db", str(tmp_path / "w" / "adversarial.db"), "--out", str(sheet))
    assert r.returncode == 0, r.stdout + r.stderr
    lines = sheet.read_text(encoding="utf-8-sig").splitlines()
    assert len(lines) > 5
    assert lines[0].rstrip().endswith("reviewer_verifies,reviewer_concrete,reviewer_measurable,reviewer_comment")
    assert lines[1].rstrip().endswith(",,,"), "reviewer columns start empty"
    scored = run("make_rubric_sheet.py", "--score", str(sheet))
    assert scored.returncode == 0
    assert "No reviewer scores yet" in scored.stdout
