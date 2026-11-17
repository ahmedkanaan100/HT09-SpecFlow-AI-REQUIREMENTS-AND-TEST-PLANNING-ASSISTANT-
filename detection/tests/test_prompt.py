"""The few-shot examples in prompts/detect_v1.md must themselves be acceptable to the validator,
otherwise the prompt teaches the model to produce output we would reject."""
import json
import re

import pytest

from specflow_detect import constants as C
from specflow_detect.llm_client import _PAIR_RE, _REQ_RE
from specflow_detect.prompt import build_pair_message, build_single_message, load_prompt
from specflow_detect.validator import validate_tool_output
from conftest import pair_ctx, single_ctx


@pytest.fixture(scope="module")
def prompt():
    return load_prompt("detect_v1.md")


def examples(prompt):
    body = prompt.system.split("# Examples", 1)[1]
    return [s for s in re.split(r"\n## Example \d+[^\n]*\n", body)[1:]]


def test_prompt_states_its_version_the_closed_issue_list_and_four_examples(prompt):
    assert prompt.version == "detect_v1"
    for it in C.ISSUE_TYPES:
        assert it in prompt.system, it
    ex = examples(prompt)
    assert len(ex) == 4
    assert any('"findings": []' in e for e in ex), "one example must show the correct answer being silence"


def test_every_few_shot_example_passes_the_validator(prompt):
    for ex in examples(prompt):
        out = json.loads(ex[ex.index('{"results"'):].strip())
        if "<pairs>" in ex:
            pairs = list(_PAIR_RE.finditer(ex))
            texts = {}
            for m in pairs:
                texts[m.group("ida")], texts[m.group("idb")] = m.group("ta"), m.group("tb")
            ctx = pair_ctx(texts, [(m.group("ida"), m.group("idb")) for m in pairs])
        else:
            texts = {m.group("id"): m.group("text") for m in _REQ_RE.finditer(ex)}
            ctx = single_ctx(texts)
        res = validate_tool_output(out, ctx)
        assert res.rejections == [], res.rejections
        assert len(res.returned_keys) == len(out["results"])


def test_few_shot_domain_does_not_leak_the_gold_set(prompt):
    gold_text = open("data/week3_hand_tagged_set.json", encoding="utf-8").read().lower()
    for phrase in ("minimal delay", "pleasant to use", "relevant librarian", "promptly"):
        assert phrase in prompt.system and phrase not in gold_text


def test_message_builders_wrap_each_unit_with_its_id():
    msg = build_single_message([{"requirement_id": "A1", "text": "The X shall Y."}])
    assert '<requirement id="A1">\nThe X shall Y.\n</requirement>' in msg and 'mode="single"' in msg
    pmsg = build_pair_message([{"id_a": "A", "id_b": "B", "similarity": 0.9, "suspected_type": "duplicate", "text_a": "T1", "text_b": "T2"}])
    assert '<requirement_a id="A">' in pmsg and '<requirement_b id="B">' in pmsg and 'mode="pair"' in pmsg
