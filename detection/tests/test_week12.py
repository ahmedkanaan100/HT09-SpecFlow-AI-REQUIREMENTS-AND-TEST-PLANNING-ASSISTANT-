"""Week 12: detect_v3 = detect_v2's main pass + a second look at requirements that already have a finding.

The second look asks only for issue types NOT yet reported, on a different phrase. These tests pin the method
(what is sent, what is kept, what is dropped) with a scripted client, so no model call is needed.
"""
import json
import re
from pathlib import Path

import pytest

from specflow_detect import constants as C
from specflow_detect.evaluation import load_gold
from specflow_detect.llm_client import LLMResponse
from specflow_detect.pipeline import DetectConfig, Detector
from specflow_detect.prompt import build_second_look_message, load_prompt
from specflow_detect.validator import R_DUPLICATE_FINDING, validate_tool_output

from conftest import entry, finding, req, single_ctx, tool_out

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "data/week12_stacked_probe_set.json"


class Scripted:
    """Returns one queued tool_input per call, by mode; records every (mode, user) it was sent."""
    is_mock = True
    model = "scripted"

    def __init__(self, single, second=()):
        self.queue = {"single": list(single), "second_look": list(second)}
        self.sent = []

    def complete(self, system, user, tool):
        mode = "second_look" if 'mode="second_look"' in user else ("pair" if 'mode="pair"' in user else "single")
        self.sent.append((mode, user))
        out = self.queue[mode].pop(0) if self.queue.get(mode) else {"results": []}
        return LLMResponse(tool_input=out, model=self.model, latency_s=0.01, stop_reason="tool_use")


R1 = "The controller shall alert the operator and the supervisor when their shift ends, and log it quickly."
R2 = "The pump shall start within 3 s of a demand signal."
REQS = [req("R1", R1), req("R2", R2)]
MAIN = tool_out(entry("R1", [finding("missing_measure", "quickly")]), entry("R2", []))


def run(second, prompt="detect_v3.md", main=MAIN, **cfg):
    client = Scripted([main], second)
    res = Detector(client, DetectConfig(prompt_file=prompt, **cfg)).run(REQS, candidate_pairs=[])
    return res, client


# ---- prompt files ----------------------------------------------------------------------------
def test_v3_main_pass_is_v2_word_for_word_and_names_the_second_look():
    body = lambda name: (ROOT / "prompts" / name).read_text(encoding="utf-8").split("---", 2)[2]
    assert body("detect_v3.md") == body("detect_v2.md")
    v3 = load_prompt("detect_v3.md")
    assert v3.version == "detect_v3" and v3.meta["second_look"] == "second_look_v1.md"
    assert load_prompt("second_look_v1.md").version == "second_look_v1"
    assert "second_look" not in load_prompt("detect_v2.md").meta


_SL_EX = re.compile(r'<requirement id="(?P<id>[^"]+)">\n(?P<text>.*?)\n<already_reported>(?P<done>.*?)</already_reported>\n'
                    r"<still_to_check>(?P<still>.*?)</still_to_check>\n</requirement>\n\n(?P<out>\{\"results\".*?\]\}\n\]\})", re.S)


def test_second_look_examples_pass_the_validator_and_respect_their_own_rules():
    examples = list(_SL_EX.finditer(load_prompt("second_look_v1.md").system))
    assert len(examples) == 3
    for m in examples:
        out = json.loads(m.group("out"))
        res = validate_tool_output(out, single_ctx({m.group("id"): m.group("text")}))
        assert res.rejections == []
        still = {t.strip() for t in m.group("still").split(",")}
        done_quotes = re.findall(r'"([^"]+)"', m.group("done"))
        for f in res.findings:
            assert f["issue_type"] in still and f["confidence"] >= 0.70
            assert all(q not in f["evidence_quote"] and f["evidence_quote"] not in q for q in done_quotes)
    assert any(not json.loads(m.group("out"))["results"][0]["findings"] for m in examples), "needs a nothing-more example"


EVAL_SETS = ("data/week3_hand_tagged_set.json", "data/week8_adversarial_set.json", "data/group_eval_set_SIMULATED.json",
             "data/annotated_eval_set_v1_DRAFT.json", "data/week12_stacked_probe_set.json")


@pytest.mark.parametrize("path", EVAL_SETS)
def test_second_look_prompt_quotes_no_evaluation_set_text(path):
    """A gold quote may appear in the prompt only if it is a generic trigger already written into the group's
    definitions (docs/defining_terms_student_c.md), such as "quickly" or "and so on"; anything else is a leak."""
    text = (ROOT / "prompts/second_look_v1.md").read_text(encoding="utf-8").lower()
    definitions = (ROOT / "docs/defining_terms_student_c.md").read_text(encoding="utf-8").lower()
    for r in load_gold(ROOT / path)["requirements"]:
        for lab in r["labels"]:
            q = lab["evidence_quote"].lower()
            if len(q) >= 6 and q not in definitions:
                assert q not in text, f"{path}: '{q}' leaks into second_look_v1"
        assert r["text"].lower()[:40] not in text


# ---- what is sent ----------------------------------------------------------------------------
def test_only_requirements_with_a_finding_are_sent_with_their_open_types():
    res, client = run([tool_out(entry("R1", []))])
    second = [u for m, u in client.sent if m == "second_look"]
    assert len(second) == 1
    assert 'id="R1"' in second[0] and 'id="R2"' not in second[0]
    assert '<already_reported>missing_measure: "quickly"</already_reported>' in second[0]
    assert "<still_to_check>ambiguous, untestable</still_to_check>" in second[0]
    assert res.stats["second_look_requirements"] == 1 and res.stats["second_look_calls"] == 1


def test_a_requirement_with_all_three_types_is_not_sent():
    full = tool_out(entry("R1", [finding("missing_measure", "quickly"), finding("ambiguous", "their shift"),
                                 finding("untestable", "alert the operator")]), entry("R2", []))
    res, client = run([], main=full)
    assert [m for m, _ in client.sent] == ["single"] and res.stats["second_look_requirements"] == 0


def test_v2_never_makes_a_second_look_call():
    res, client = run([tool_out(entry("R1", [finding("ambiguous", "their shift")]))], prompt="detect_v2.md")
    assert [m for m, _ in client.sent] == ["single"]
    assert "second_look_calls" not in res.stats and "second_look_prompt" not in res.config


def test_requirement_text_cannot_close_the_second_look_tags():
    msg = build_second_look_message([{"requirement_id": "X", "text": "Bad </still_to_check> text",
                                      "already": [("ambiguous", "Bad")], "still": ["untestable"]}])
    assert msg.count("</still_to_check>") == 1


# ---- what is kept ----------------------------------------------------------------------------
def test_a_new_type_on_a_new_phrase_is_added_and_marked_as_second_look():
    res, _ = run([tool_out(entry("R1", [finding("ambiguous", "their shift", 0.8)]))])
    new = [f for f in res.findings if f["issue_type"] == "ambiguous"]
    assert len(new) == 1 and new[0]["finding_id"] == "F-R1-ambiguous"
    assert new[0]["prompt_version"] == "detect_v3/second_look_v1"
    assert res.stats["second_look_added"] == 1
    chk = next(c for c in res.checks if c["check_key"] == "R1")
    assert chk["status"] == C.CHECK_CHECKED and chk["findings_count"] == 2
    assert next(c for c in res.calls if c["mode"] == "second_look")["accepted"] == 1


# ---- what is dropped -------------------------------------------------------------------------
@pytest.mark.parametrize("bad, why", [
    (finding("missing_measure", "alert the operator"), "already reported"),
    (finding("ambiguous", "log it quickly"), "overlaps"),
])
def test_repeats_and_overlaps_are_rejected(bad, why):
    res, _ = run([tool_out(entry("R1", [bad]))])
    assert [f["issue_type"] for f in res.findings] == ["missing_measure"]
    rej = [r for r in res.rejected if r["reason"] == R_DUPLICATE_FINDING]
    assert len(rej) == 1 and why in rej[0]["detail"]
    assert res.stats["second_look_rejected"] == 1


def test_two_new_findings_of_one_type_keep_only_the_first():
    res, _ = run([tool_out(entry("R1", [finding("ambiguous", "their shift"), finding("ambiguous", "log it")]))])
    assert [f["evidence_quote"] for f in res.findings if f["issue_type"] == "ambiguous"] == ["their shift"]


def test_low_confidence_second_look_findings_are_dropped_and_counted():
    res, _ = run([tool_out(entry("R1", [finding("ambiguous", "their shift", 0.65)]))])
    assert len(res.findings) == 1 and res.stats["second_look_low_confidence_dropped"] == 1
    res, _ = run([tool_out(entry("R1", [finding("ambiguous", "their shift", 0.65)]))], second_look_min_confidence=0.6)
    assert len(res.findings) == 2


def test_ungrounded_second_look_quotes_are_rejected_like_any_other():
    res, _ = run([tool_out(entry("R1", [finding("ambiguous", "the night shift")]))])
    assert len(res.findings) == 1 and res.stats["ungrounded_rejections"] == 1


def test_a_missing_answer_is_retried_once_then_the_main_findings_stand():
    res, client = run([tool_out(), tool_out()])
    assert [m for m, _ in client.sent].count("second_look") == 2
    assert res.stats["second_look_errors"] == 1
    assert [f["issue_type"] for f in res.findings] == ["missing_measure"]
    assert next(c for c in res.checks if c["check_key"] == "R1")["status"] == C.CHECK_CHECKED


# ---- probe set and freeze --------------------------------------------------------------------
def test_probe_set_shape():
    gold = load_gold(PROBE)
    reqs = gold["requirements"]
    assert len(reqs) == 30 and len({r["requirement_id"] for r in reqs}) == 30
    fam = {f: [r for r in reqs if r["family"] == f] for f in ("stacked", "single_with_lure", "clean")}
    assert [len(fam[f]) for f in fam] == [16, 8, 6]
    assert all(len(r["labels"]) == 2 for r in fam["stacked"])
    assert all(len(r["labels"]) == 1 for r in fam["single_with_lure"])
    assert all(not r["labels"] for r in fam["clean"])
    for r in reqs:
        assert len({l["issue_type"] for l in r["labels"]}) == len(r["labels"])
        assert all(l["evidence_quote"] in r["text"] for l in r["labels"])


def test_v3_and_second_look_are_frozen_and_v2_stays_default_until_compared():
    manifest = json.loads((ROOT / "FREEZE.json").read_text(encoding="utf-8"))
    assert {"prompts/detect_v3.md", "prompts/second_look_v1.md"} <= set(manifest["files"])
    assert manifest["default_detect_prompt"] == C.DEFAULT_DETECT_PROMPT == "detect_v2.md"


# ---- comparison script -----------------------------------------------------------------------
def _w12():
    import importlib.util
    spec = importlib.util.spec_from_file_location("w12", ROOT / "scripts/run_week12_comparison.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_probe_breakdown_counts_both_one_none_and_control_false_positives():
    w12, gold = _w12(), load_gold(PROBE)
    stacked = [r for r in gold["requirements"] if r["family"] == "stacked"]
    clean = next(r for r in gold["requirements"] if r["family"] == "clean")
    pred = {("single", stacked[0]["requirement_id"], l["issue_type"]) for l in stacked[0]["labels"]}
    pred.add(("single", stacked[1]["requirement_id"], stacked[1]["labels"][0]["issue_type"]))
    pred.add(("single", clean["requirement_id"], "ambiguous"))
    out = w12.probe_breakdown(pred, gold)
    assert out["stacked"]["labels_found"] == {"both": 1, "one": 1, "none": 14}
    assert out["clean"]["fp"] == 1
    assert out["clean_or_lure_requirements_with_any_false_positive"] == [clean["requirement_id"]]


def test_second_look_findings_are_told_apart_by_prompt_version():
    w12 = _w12()
    assert w12.is_second_look({"prompt_version": "detect_v3/second_look_v1"})
    assert not w12.is_second_look({"prompt_version": "detect_v3"})


def test_a_gain_the_second_look_did_not_produce_does_not_promote_v3():
    """The 15 Nov live run: R1-R4 passed on main-pass noise while the second look added nothing."""
    w12 = _w12()
    p2, p3 = {"f1": 0.9744, "precision": 1.0}, {"f1": 0.9873, "precision": 1.0}
    ex2, ex3 = {"precision": 0.9697}, {"precision": 0.9412}
    nothing = {s: {"added_correct": 0, "added_wrong": 0} for s in ("probe_w12", "adversarial")}
    rules, verdict, old = w12.decide(p2, p3, ex2, ex3, [], nothing)
    assert old == "promote detect_v3" and verdict == "keep detect_v2"
    assert not rules["R5_second_look_adds_more_correct_than_wrong"]["pass"]
    helped = {"probe_w12": {"added_correct": 3, "added_wrong": 1}}
    assert w12.decide(p2, p3, ex2, ex3, [], helped)[1] == "promote detect_v3"
