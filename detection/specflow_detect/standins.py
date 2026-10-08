"""STAND-IN for Khalid Kanaan (candidate pairs) - integration only.

This exists so the reviewer UI can be demoed end-to-end from a document upload before the real
module is merged. It is deliberately simple and is NOT part of Amyn Jiwani's deliverable:

  * lexical_candidate_pairs  -> replace with Khalid Kanaan's embedding-similarity candidate pairs

It produces exactly the agreed upstream shape (schemas/upstream/candidate_pair.schema.json), so swapping
it out is a one-line change in specflow_detect/api.py. (Text extraction is Ali Aljasim's real module,
extraction/specflow_extract.)
"""
from __future__ import annotations

import re
from itertools import combinations

_STOP = frozenset(
    "a an the and or of to for in on at by with be is are shall must should will may system user users all "
    "any each this that it its from as their they after before within".split()
)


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
