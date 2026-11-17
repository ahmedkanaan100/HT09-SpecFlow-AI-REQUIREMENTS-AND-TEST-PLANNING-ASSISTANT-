"""Week 7: keep findings and test cases traceable when a document is revised.

Student A owns version handling: matching requirements across versions and keeping the same IDs
(milestone Week 7). This module is the Student C side of that contract. Given the previous and the new
requirement records (same stable IDs), it

  1. classifies every requirement as unchanged / modified / added / removed
     (trusting a `change_type` field when Student A's records carry one, otherwise comparing text by ID);
  2. lets the pipeline re-run detection and test generation ONLY for added and modified requirements
     (unchanged ones keep their findings, tests and reviewer decisions exactly as they were);
  3. retires what belongs to removed requirements (pending items deleted; reviewed items kept for the
     audit trail and flagged), and flags reviewed findings/tests of modified requirements for re-review.

Reviewer statuses are never changed here: the contract says only the reviewer changes `status`.
Instead a `trace_flags` row tells the UI "this decision was made on text that has since changed".
A reviewer action on the item (accept, reject, edit) clears its flag.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

CH_UNCHANGED = "unchanged"
CH_MODIFIED = "modified"
CH_ADDED = "added"
CH_REMOVED = "removed"
CHANGE_TYPES = (CH_UNCHANGED, CH_MODIFIED, CH_ADDED, CH_REMOVED)

# trace_flags reasons, most specific first
FLAG_REQUIREMENT_REMOVED = "requirement_removed"
FLAG_RELATED_REMOVED = "related_requirement_removed"
FLAG_EVIDENCE_MISSING = "evidence_no_longer_in_text"
FLAG_NOT_REPRODUCED = "not_reproduced_after_change"
FLAG_REQUIREMENT_MODIFIED = "requirement_modified"
FLAG_REASONS = (FLAG_REQUIREMENT_REMOVED, FLAG_RELATED_REMOVED, FLAG_EVIDENCE_MISSING, FLAG_NOT_REPRODUCED, FLAG_REQUIREMENT_MODIFIED)


def _norm(text) -> str:
    return re.sub(r"\s+", " ", text).strip() if isinstance(text, str) else ""


@dataclass
class VersionDiff:
    changes: list = field(default_factory=list)  # one row per requirement, removed ones included
    new_requirements: list = field(default_factory=list)  # the new version's records (removed rows excluded)

    def ids(self, change_type: str) -> set:
        return {c["requirement_id"] for c in self.changes if c["change_type"] == change_type}

    @property
    def counts(self) -> dict:
        return {t: len(self.ids(t)) for t in CHANGE_TYPES}


def classify_changes(old: list[dict], new: list[dict]) -> VersionDiff:
    """Compare two versions by requirement_id. A record's own `change_type` (Student A, Week 7) wins when present."""
    old_by_id = {r["requirement_id"]: r for r in old if isinstance(r, dict) and isinstance(r.get("requirement_id"), str)}
    diff = VersionDiff()
    seen = set()
    for rec in new:
        if not isinstance(rec, dict) or not isinstance(rec.get("requirement_id"), str) or rec["requirement_id"] in seen:
            continue
        rid = rec["requirement_id"]
        seen.add(rid)
        prev = old_by_id.get(rid)
        declared = rec.get("change_type")
        if declared == CH_REMOVED:
            diff.changes.append(_row(rid, CH_REMOVED, prev or rec, None))
            continue
        if declared in (CH_UNCHANGED, CH_MODIFIED, CH_ADDED):
            ctype = declared
        elif prev is None:
            ctype = CH_ADDED
        elif _norm(prev.get("text")) == _norm(rec.get("text")):
            ctype = CH_UNCHANGED
        else:
            ctype = CH_MODIFIED
        diff.changes.append(_row(rid, ctype, prev, rec))
        diff.new_requirements.append(rec)
    for rid, prev in old_by_id.items():
        if rid not in seen:
            diff.changes.append(_row(rid, CH_REMOVED, prev, None))
    return diff


def _row(rid: str, ctype: str, prev: dict | None, new: dict | None) -> dict:
    return {
        "requirement_id": rid,
        "change_type": ctype,
        "from_version": (prev or {}).get("version"),
        "to_version": (new or {}).get("version"),
        "old_text": (prev or {}).get("text"),
        "new_text": (new or {}).get("text"),
    }


def filter_pairs_for_revision(pairs: list[dict], changed_ids: set, live_ids: set) -> list[dict]:
    """Only pairs that touch a changed requirement need a new LLM judgement; both ends must still exist."""
    out = []
    for p in pairs or []:
        if not isinstance(p, dict):
            continue
        a, b = p.get("id_a"), p.get("id_b")
        if a in live_ids and b in live_ids and (a in changed_ids or b in changed_ids):
            out.append(p)
    return out


def flag_reason_for_finding(finding: dict, diff: VersionDiff, reproduced_ids: set, new_texts: dict) -> str | None:
    """Why a REVIEWED finding needs re-review after this revision (None = still valid)."""
    removed, modified = diff.ids(CH_REMOVED), diff.ids(CH_MODIFIED)
    rid, rel = finding["requirement_id"], finding.get("related_requirement_id")
    if rid in removed:
        return FLAG_REQUIREMENT_REMOVED
    if rel and rel in removed:
        return FLAG_RELATED_REMOVED
    if rid in modified or (rel and rel in modified):
        if rid in modified and finding.get("evidence_quote") and _norm(finding["evidence_quote"]) not in _norm(new_texts.get(rid, "")):
            return FLAG_EVIDENCE_MISSING
        if finding["finding_id"] not in reproduced_ids:
            return FLAG_NOT_REPRODUCED
        return FLAG_REQUIREMENT_MODIFIED
    return None


def flag_reason_for_test(test: dict, diff: VersionDiff) -> str | None:
    if test["requirement_id"] in diff.ids(CH_REMOVED):
        return FLAG_REQUIREMENT_REMOVED
    if test["requirement_id"] in diff.ids(CH_MODIFIED):
        return FLAG_REQUIREMENT_MODIFIED
    return None
