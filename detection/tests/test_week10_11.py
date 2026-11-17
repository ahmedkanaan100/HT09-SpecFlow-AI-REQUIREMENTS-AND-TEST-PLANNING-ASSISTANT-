"""Weeks 10-11: measurement, rubric pass, the targeted prompt change, the validator exception and the freeze.

The first test pins the MCR III headline to the evidence files, so the Week 10 tables can only ever report
numbers that the saved live runs actually produce.
"""
import csv
import json
import re
from pathlib import Path

import pytest

from specflow_detect import constants as C
from specflow_detect import metrics as M
from specflow_detect.evaluation import load_gold
from specflow_detect.prompt import load_prompt
from specflow_detect.rubric import clause_of, signals_for
from specflow_detect.rubric_pass import WORKED_EXAMPLES, blind_rows, compare_raters, draw_sample, rows_from_files
from specflow_detect.validator import R_DUPLICATE_FINDING, validate_tool_output
from conftest import entry, finding, pair_ctx, single_ctx, tool_out
from test_prompt import _PAIR_RE, _REQ_RE, examples

ROOT = Path(__file__).resolve().parents[1]
E9 = ROOT / "results/evidence_week9"
ld = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
HELD_OUT = [("adversarial", E9 / "adversarial_detection.json", ROOT / "data/week8_adversarial_set.json"),
            ("groupsim", E9 / "groupsim_detection.json", ROOT / "data/group_eval_set_SIMULATED.json")]


# ---- measurement ------------------------------------------------------------------------------
def test_pooled_live_figures_reproduce_mcr_iii_and_carry_an_interval():
    counts = {}
    for name, run, gold in HELD_OUT:
        counts.update(M.unit_counts(ld(run), load_gold(gold), tag=name))
    p = M.bootstrap_prf(counts, n_boot=500)
    assert (p["tp"], p["fp"], p["fn"]) == (29, 3, 2)
    assert (round(p["precision"], 2), round(p["recall"], 2)) == (0.91, 0.94)
    for k in ("precision", "recall"):
        lo, hi = p[f"{k}_ci95"]
        assert lo <= p[k] <= hi <= 1.0
    assert M.bootstrap_prf(counts, n_boot=500) == p, "fixed seed: same interval every time"


def test_kappa_values_are_right_on_small_known_cases():
    assert M.cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert M.cohen_kappa([1, 0, 1, 0], [0, 1, 0, 1]) == -1.0
    assert M.cohen_kappa([0, 0, 0], [0, 0, 0]) is None              # no variation: undefined, not 1
    assert M.cohen_kappa([1, 1, 0, 0, 1, 0], [1, 0, 0, 0, 1, 0]) == pytest.approx(0.6667, abs=1e-4)
    assert M.weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0
    assert M.weighted_kappa([5, 5, 4, 4], [4, 5, 4, 3]) < 1.0


def test_agreement_grid_counts_every_requirement_and_candidate_pair_per_type():
    _name, run, gold = HELD_OUT[0]
    grid = M.label_grid(ld(run), load_gold(gold))
    assert all(len(grid[t]) == 25 for t in C.SINGLE_ISSUE_TYPES)
    assert all(len(grid[t]) == 5 for t in C.PAIR_ISSUE_TYPES)


def test_latency_uses_live_calls_only():
    calls = [json.loads(l) for l in (E9 / "call_log.jsonl").read_text(encoding="utf-8").splitlines()]
    lat = M.latency_distribution(calls)
    assert lat["all"]["calls"] == 38 and lat["excluded_mock_calls"] == 10
    assert lat["all"]["p50"] <= lat["all"]["p90"] <= lat["all"]["p95"] <= lat["all"]["max"]
    assert M._pct([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5


def test_batch_audit_passes_on_the_live_runs_and_catches_a_lost_unit():
    for _n, run, _g in HELD_OUT:
        assert M.audit_batches(ld(run))["complete"]
    broken = ld(HELD_OUT[0][1])
    broken["calls"][1]["units"] = broken["calls"][1]["units"][:-1]
    audit = M.audit_batches(broken)
    assert not audit["complete"] and audit["units_in_no_successful_call"] == ["AD16"]


def test_unsupported_claims_count_ungrounded_rejections_not_duplicates():
    run = {"stats": {"raw_findings": 10, "accepted_findings": 7},
           "rejected": [{"reason": "quote_not_verbatim", "count": 2}, {"reason": "duplicate_finding", "count": 1}]}
    u = M.unsupported_claims(run)
    assert u["unsupported"] == 2 and u["rate_proposed"] == 0.2 and u["other_rejections"] == {"duplicate_finding": 1}


# ---- rubric pass -----------------------------------------------------------------------------
def _rows(fix=True):
    out = []
    for name, sheet in (("adversarial", "adversarial"), ("groupsim", "groupsim")):
        gold = "data/week8_adversarial_set.json" if name == "adversarial" else "data/group_eval_set_SIMULATED.json"
        out += rows_from_files(ld(E9 / f"{sheet}_testgen.json"), ld(E9 / f"{sheet}_detection.json"),
                               ld(ROOT / gold), sheet=name, stacked_fix=fix)
    return out


def test_rebuilt_rows_reproduce_the_saved_sheets_before_the_fix():
    before = {r["test_case_id"]: r["suggested_total"] for r in _rows(fix=False)}
    for sheet in ("adversarial_rubric.csv", "groupsim_rubric.csv"):
        for r in csv.DictReader((E9 / sheet).open(encoding="utf-8-sig")):
            assert before[r["test_case_id"]] == int(r["suggested_total"]), r["test_case_id"]


def test_stacked_fix_scores_a_clause_not_the_whole_sentence():
    text = "The system shall keep audit logs for an appropriate period and ensure the configuration screen is intuitive."
    assert clause_of(text, "an appropriate period") == "The system shall keep audit logs for an appropriate period"
    assert clause_of(text, "not in the text") == text
    after = {r["test_case_id"]: r for r in _rows(fix=True)}
    assert after["TC-AD13-1"]["suggested_verifies"] > 2 and after["TC-AD13-2"]["suggested_verifies"] > 2
    test = {"title": "x", "steps": ["a b c d e"] * 3, "preconditions": ["p"], "expected_result": "y"}
    assert signals_for(test, text, None, stacked=True).term_overlap == signals_for(test, text, None).term_overlap


def test_blind_sample_is_reproducible_meets_its_quotas_and_hides_the_suggestions():
    rows = _rows()
    s1, s2 = draw_sample(rows, seed=10), draw_sample(rows, seed=10)
    assert [r["test_case_id"] for r in s1] == [r["test_case_id"] for r in s2]
    assert len(s1) == 30 and len({r["test_case_id"] for r in s1}) == 30
    assert not set(WORKED_EXAMPLES) & {r["test_case_id"] for r in s1}
    assert sum(r["stacked"] for r in s1) >= 4 and sum(r["assumption_marked"] for r in s1) >= 4
    blind = blind_rows(s1)
    assert not any(k.startswith(("suggested", "term_overlap", "n_steps")) for k in blind[0])
    assert all(r["steps"] for r in blind), "a rater cannot judge 'concrete' without the steps"


def test_rater_comparison_reports_kappa_and_the_items_to_adjudicate():
    a = [{"test_case_id": f"T{i}", "rater_verifies": v, "rater_concrete": 4, "rater_measurable": 5}
         for i, v in enumerate([5, 4, 3, 5, 2])]
    b = [{"test_case_id": f"T{i}", "rater_verifies": v, "rater_concrete": 4, "rater_measurable": 5}
         for i, v in enumerate([5, 4, 3, 2, 2])]
    out = compare_raters(a, b)
    assert out["items_scored_by_both"] == 5
    assert out["dimensions"]["verifies"]["exact"] == 0.8
    assert out["to_adjudicate"] == [{"test_case_id": "T3", "verifies": (5, 2)}]


# ---- detect_v2 -------------------------------------------------------------------------------
def test_v2_keeps_every_line_of_v1_and_only_adds():
    v1 = (ROOT / "prompts/detect_v1.md").read_text(encoding="utf-8").split("---", 2)[2].splitlines()
    v2 = (ROOT / "prompts/detect_v2.md").read_text(encoding="utf-8").split("---", 2)[2].splitlines()
    it = iter(v2)
    assert all(any(line == other for other in it) for line in v1), "v1 lines must appear in v2, in order"
    assert load_prompt("detect_v2.md").version == "detect_v2"


def test_v2_examples_pass_the_validator():
    for ex in examples(load_prompt("detect_v2.md")):
        out = json.loads(ex[ex.index('{"results"'):].strip())
        if "<pairs>" in ex:
            pairs = list(_PAIR_RE.finditer(ex))
            texts = {}
            for m in pairs:
                texts[m.group("ida")], texts[m.group("idb")] = m.group("ta"), m.group("tb")
            ctx = pair_ctx(texts, [(m.group("ida"), m.group("idb")) for m in pairs])
        else:
            ctx = single_ctx({m.group("id"): m.group("text") for m in _REQ_RE.finditer(ex)})
        assert validate_tool_output(out, ctx).rejections == []


def test_v2_additions_quote_no_evaluation_set_text():
    v1 = set((ROOT / "prompts/detect_v1.md").read_text(encoding="utf-8").splitlines())
    added = "\n".join(l for l in (ROOT / "prompts/detect_v2.md").read_text(encoding="utf-8").splitlines()
                      if l not in v1).lower()
    for path in ("data/week3_hand_tagged_set.json", "data/week8_adversarial_set.json",
                 "data/group_eval_set_SIMULATED.json", "data/annotated_eval_set_v1_DRAFT.json"):
        gold = load_gold(ROOT / path)
        for r in gold["requirements"]:
            for lab in r["labels"]:
                q = lab["evidence_quote"].lower()
                if len(q) >= 6:
                    assert q not in added, f"{path}: '{q}' leaks into detect_v2"
            assert r["text"].lower()[:40] not in added


# ---- validator exception (G39) ---------------------------------------------------------------
TEXT = {"R1": "The gateway shall compress payloads larger than the configured limit, buffer them, etc."}


def test_two_ambiguities_on_separate_phrases_are_both_kept():
    out = tool_out(entry("R1", [finding("ambiguous", "the configured limit"), finding("ambiguous", "etc.")]))
    res = validate_tool_output(out, single_ctx(TEXT))
    assert [f["finding_id"] for f in res.findings] == ["F-R1-ambiguous", "F-R1-ambiguous-2"]
    assert res.rejections == []


def test_overlapping_third_and_pair_mode_repeats_are_still_rejected():
    overlap = tool_out(entry("R1", [finding("ambiguous", "the configured limit"), finding("ambiguous", "configured limit")]))
    res = validate_tool_output(overlap, single_ctx(TEXT))
    assert len(res.findings) == 1 and [r.reason for r in res.rejections] == [R_DUPLICATE_FINDING]
    three = tool_out(entry("R1", [finding("ambiguous", q) for q in ("the configured limit", "etc.", "buffer them")]))
    assert len(validate_tool_output(three, single_ctx(TEXT)).findings) == 2
    texts = {"A": "The pump shall start within 3 seconds.", "B": "The pump shall start within 5 seconds."}
    pair = tool_out(entry("A", [finding("potential_conflict", "within 3 seconds"), finding("potential_conflict", "The pump")], related="B"))
    res = validate_tool_output(pair, pair_ctx(texts, [("A", "B")]))
    assert len(res.findings) == 1 and res.rejections[0].reason == R_DUPLICATE_FINDING


# ---- freeze ----------------------------------------------------------------------------------
def test_frozen_files_are_unchanged_and_the_default_prompt_matches():
    import importlib.util
    spec = importlib.util.spec_from_file_location("freeze", ROOT / "scripts/freeze.py")
    freeze = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(freeze)
    manifest = ld(ROOT / "FREEZE.json")
    assert freeze.check(manifest) == [], "a frozen file changed: add a new version instead of editing it"
    assert {"prompts/detect_v1.md", "prompts/detect_v2.md", "prompts/testgen_v1.md",
            "schemas/finding.schema.json", "schemas/test_case.schema.json"} <= set(manifest["files"])
    assert re.fullmatch(r"[0-9a-f]{64}", manifest["files"]["prompts/detect_v1.md"])


def test_v2_is_the_default_and_v1_is_archived_but_still_loadable():
    assert C.DEFAULT_DETECT_PROMPT == "detect_v2.md"
    assert "detect_v1.md" in C.ARCHIVED_DETECT_PROMPTS
    assert load_prompt().version == "detect_v2"
    assert load_prompt("detect_v1.md").version == "detect_v1"   # earlier results stay reproducible
    assert ld(ROOT / "FREEZE.json")["archived_prompts"] == ["detect_v1.md"]
