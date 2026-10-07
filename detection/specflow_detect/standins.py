"""STAND-INS for Ali Aljasim (extraction) and Khalid Kanaan (candidate pairs) - integration only.

These exist so the reviewer UI can be demoed end-to-end from a plain-text upload before the real
modules are merged. They are deliberately simple and are NOT part of Amyn Jiwani's deliverable:

  * extract_requirements_from_text  -> replace with Ali Aljasim's ingestion/extraction module
  * lexical_candidate_pairs         -> replace with Khalid Kanaan's embedding-similarity candidate pairs

Both produce exactly the agreed upstream shapes (schemas/upstream/*.schema.json), so swapping them
out is a one-line change in specflow_detect/api.py.
"""
from __future__ import annotations

import re
from itertools import combinations

_MODAL = re.compile(r"\b(shall|must|should|will|is required to|are required to)\b", re.I)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")
_LIST_PREFIX = re.compile(r"^\s*(?:[-*•]|\(?[0-9]+(?:\.[0-9]+)*[.)]?|\(?[a-z][.)])\s+")
_STOP = frozenset(
    "a an the and or of to for in on at by with be is are shall must should will may system user users all "
    "any each this that it its from as their they after before within".split()
)


def extract_requirements_from_text(text: str, source_doc: str, version: str = "v1") -> list[dict]:
    """STAND-IN for Ali Aljasim: one record per sentence that contains a modal verb."""
    # Preserve source offsets while stripping list markers so evidence can be
    # mapped back to the uploaded document.
    records, n = [], 0
    line_start = 0
    for line_no, line in enumerate(text.splitlines(keepends=True), start=1):
        body = line.rstrip("\r\n")
        prefix = _LIST_PREFIX.match(body)
        offset = prefix.end() if prefix else 0
        pos = offset
        for sent in _SENT_SPLIT.split(body[offset:]):
            start = body.find(sent, pos)
            pos = start + len(sent)
            s = sent.strip()
            if not s or not _MODAL.search(s):
                continue
            n += 1
            lead = len(sent) - len(sent.lstrip())
            doc_start = line_start + start + lead
            records.append({
                "requirement_id": f"REQ-{n:03d}",
                "text": s,
                "source_doc": source_doc,
                "version": version,
                "page_section": f"line {line_no}",
                "char_start": doc_start,
                "char_end": doc_start + len(s),
            })
        line_start += len(line)
    return records


def _content_words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and (len(w) > 1 or w.isdigit())}


def lexical_candidate_pairs(requirements: list[dict], min_similarity: float = 0.3, max_pairs: int = 50) -> list[dict]:
    """STAND-IN for Khalid Kanaan: Jaccard overlap of content words. suspected_type is a rough hint only:
    'conflict' when both mention different numbers, otherwise 'duplicate'."""
    # Candidate generation is intentionally conservative: the real embedding
    # implementation can replace this helper without changing the contract.
    words = {r["requirement_id"]: _content_words(r.get("text") or "") for r in requirements}
    nums = {rid: {w for w in ws if w.isdigit()} for rid, ws in words.items()}
    pairs = []
    for a, b in combinations(words, 2):
        wa, wb = words[a], words[b]
        if not wa or not wb:
            continue
        sim = len(wa & wb) / len(wa | wb)
        if sim < min_similarity:
            continue
        conflict = nums[a] and nums[b] and nums[a] != nums[b]
        pairs.append({"id_a": a, "id_b": b, "similarity": round(sim, 2),
                      "suspected_type": "conflict" if conflict else "duplicate"})
    pairs.sort(key=lambda p: -p["similarity"])
    return pairs[:max_pairs]
