"""Shared constants. The enums here MUST match schemas/*.json (tests/test_schemas.py checks this)."""
from __future__ import annotations

SCHEMA_VERSION = "1.0.0"

ISSUE_TYPES = (
    "ambiguous",
    "missing_measure",
    "untestable",
    "duplicate_meaning",
    "potential_conflict",
)
SINGLE_ISSUE_TYPES = ("ambiguous", "missing_measure", "untestable")
PAIR_ISSUE_TYPES = ("duplicate_meaning", "potential_conflict")

# Reviewer workflow states shared with Ahmed Kanaan's UI.
STATUSES = ("pending", "accepted", "not_accepted", "changed", "approved")

# Detection modes: single-requirement checks vs. candidate-pair confirmation.
MODE_SINGLE = "single"
MODE_PAIR = "pair"
ALLOWED_TYPES_BY_MODE = {
    MODE_SINGLE: SINGLE_ISSUE_TYPES,
    MODE_PAIR: PAIR_ISSUE_TYPES,
}

# Candidate-pair suspected_type (Khalid Kanaan) -> issue_type (ours).
SUSPECTED_TO_ISSUE = {"duplicate": "duplicate_meaning", "conflict": "potential_conflict"}

# Per-requirement / per-pair check outcomes (stored in the `checks` table).
CHECK_CHECKED = "checked"
CHECK_SKIPPED_EMPTY = "skipped_empty"
CHECK_SKIPPED_HEADING = "skipped_heading"
CHECK_INVALID = "invalid_input"
CHECK_ERROR = "error"

DEFAULT_MODEL = "claude-sonnet-5-5"  # override with SPECFLOW_MODEL or --model

# The detection prompt used when none is named. Recorded in FREEZE.json; scripts/freeze.py --check keeps them equal.
# detect_v2 became the default on 2026-11-15 after the Week 11 live comparison (docs/prompt_versions.md).
DEFAULT_DETECT_PROMPT = "detect_v2.md"
# Superseded prompts: still frozen and loadable by name (to reproduce earlier results), never the default.
ARCHIVED_DETECT_PROMPTS = ("detect_v1.md",)
