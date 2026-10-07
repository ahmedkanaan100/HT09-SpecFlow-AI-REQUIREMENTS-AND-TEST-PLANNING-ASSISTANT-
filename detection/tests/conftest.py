"""Shared helpers for the detection test-suite."""
import pytest

from specflow_detect import constants as C
from specflow_detect.validator import ValidationContext, pair_key


def single_ctx(texts: dict, **kw) -> ValidationContext:
    return ValidationContext(mode=C.MODE_SINGLE, texts=dict(texts), batch_ids=set(texts), prompt_version="detect_v1", model="test", **kw)


def pair_ctx(texts: dict, pairs: list, **kw) -> ValidationContext:
    return ValidationContext(
        mode=C.MODE_PAIR, texts=dict(texts), batch_ids=set(texts),
        candidate_pairs={pair_key(a, b) for a, b in pairs}, prompt_version="detect_v1", model="test", **kw,
    )


def finding(issue_type="missing_measure", quote="quickly", confidence=0.9, explanation="No limit is given."):
    return {"issue_type": issue_type, "evidence_quote": quote, "confidence": confidence, "explanation": explanation}


def tool_out(*entries):
    return {"results": list(entries)}


def entry(rid, findings, related=None):
    return {"requirement_id": rid, "related_requirement_id": related, "findings": list(findings)}


def req(rid, text, **extra):
    return {"requirement_id": rid, "text": text, "source_doc": "t.txt", "version": "v1", "page_section": "1",
            "char_start": 0, "char_end": len(text) if isinstance(text, str) else 0, **extra}


@pytest.fixture
def store():
    from specflow_detect.storage import FindingStore
    s = FindingStore(":memory:")
    yield s
    s.close()
