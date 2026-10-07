"""Cheap pre-checks that run before any LLM call (no tokens spent on empty or heading-only input)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Modal verbs that mark real requirement statements (Ali Aljasim's extraction rule: shall/must/should).
_MODAL = re.compile(r"\b(shall|must|should|will|may|is required to|are required to)\b", re.I)
# requirement_id goes into prompt tags, so it must not contain whitespace, quotes, <, > or &.
_BAD_ID = re.compile(r"[\s<>\"'&]")
_HEADING_MAX_WORDS = 12


@dataclass(frozen=True)
class Precheck:
    status: str  # ok | empty | heading | invalid
    detail: str = ""


def classify_text(text: Any) -> Precheck:
    if not isinstance(text, str):
        return Precheck("invalid", "text is missing or not a string")
    stripped = text.strip()
    if not stripped:
        return Precheck("empty", "requirement text is empty")
    if _MODAL.search(stripped):
        return Precheck("ok")
    # No modal verb: a short line with no sentence-final punctuation is a heading, not a requirement.
    if len(stripped.split()) <= _HEADING_MAX_WORDS and not stripped.endswith((".", "!", "?", ";")):
        return Precheck("heading", "heading-only text (no modal verb, no sentence punctuation)")
    return Precheck("ok")


def check_requirement_record(rec: Any) -> tuple[str | None, str | None, Precheck]:
    """Return (requirement_id, text, precheck). requirement_id is None when the record is unusable."""
    if not isinstance(rec, dict):
        return None, None, Precheck("invalid", "record is not an object")
    rid = rec.get("requirement_id")
    if not isinstance(rid, str) or not rid:
        return None, None, Precheck("invalid", "requirement_id is missing or not a non-empty string")
    if _BAD_ID.search(rid):
        return None, None, Precheck("invalid", f"requirement_id {rid!r} contains whitespace, quote, <, > or &")
    return rid, rec.get("text"), classify_text(rec.get("text"))
