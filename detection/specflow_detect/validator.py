"""Validator: nothing the model says is counted until it passes these checks.

For every finding the validator checks that
  * issue_type is in the closed enum (and allowed in this mode),
  * the evidence quote appears VERBATIM in the finding's OWN requirement text,
  * confidence is a number in [0, 1],
  * duplicate/conflict entries refer to a pair that is in the candidate list for this batch,
  * non-pair findings carry no related_requirement_id,
  * every returned requirement id is inside the batch.

Character offsets are computed HERE from the quote - the model never generates them (language
models are poor at counting characters). The accepted finding is then re-validated against
schemas/finding.schema.json so code and contract cannot drift apart.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from . import constants as C
from .schemas import errors_for_finding
from .util import utc_now_iso

MIN_QUOTE_CHARS = 3
MAX_SAME_TYPE = 2   # single mode: at most two findings of one type per requirement, on non-overlapping quotes

# Rejection reasons (stable strings - they appear in run JSON, call logs and tests).
R_MALFORMED_OUTPUT = "malformed_output"
R_MALFORMED_ENTRY = "malformed_entry"
R_MALFORMED_FINDING = "malformed_finding"
R_ID_NOT_IN_BATCH = "id_not_in_batch"
R_UNEXPECTED_RELATED = "unexpected_related_id"
R_MISSING_RELATED = "missing_related_id"
R_SELF_PAIR = "self_pair"
R_PAIR_NOT_IN_CANDIDATES = "pair_not_in_candidates"
R_DUPLICATE_ENTRY = "duplicate_entry"
R_INVALID_ISSUE_TYPE = "invalid_issue_type"
R_TYPE_NOT_ALLOWED = "issue_type_not_allowed_in_mode"
R_MISSING_EXPLANATION = "missing_explanation"
R_CONFIDENCE = "confidence_out_of_range"
R_QUOTE_EMPTY = "quote_empty"
R_QUOTE_TOO_SHORT = "quote_too_short"
R_QUOTE_NOT_VERBATIM = "quote_not_verbatim"
R_QUOTE_FROM_OTHER = "quote_from_other_requirement"
R_DUPLICATE_FINDING = "duplicate_finding"
R_SCHEMA_VIOLATION = "schema_violation"

# Reasons that mean "the evidence was not grounded in the source text" -> ungrounded-evidence rate.
UNGROUNDED_REASONS = frozenset({R_QUOTE_EMPTY, R_QUOTE_TOO_SHORT, R_QUOTE_NOT_VERBATIM, R_QUOTE_FROM_OTHER})


def pair_key(a: str, b: str) -> frozenset:
    return frozenset((a, b))


def pair_label(a: str, b: str) -> str:
    lo, hi = sorted((a, b))
    return f"{lo}~{hi}"


def make_finding_id(requirement_id: str, issue_type: str, related: str | None = None) -> str:
    if related is None:
        return f"F-{requirement_id}-{issue_type}"
    lo, hi = sorted((requirement_id, related))
    return f"F-{lo}-{issue_type}-{hi}"


def locate_quote(quote: str, text: str) -> tuple[int, int] | None:
    """Find `quote` in `text`. Exact match first; then a match that tolerates differing whitespace
    (line breaks / double spaces) but nothing else. Paraphrases never match."""
    if not quote or not quote.strip():
        return None
    i = text.find(quote)
    if i >= 0:
        return i, i + len(quote)
    tokens = quote.split()
    if not tokens:
        return None
    m = re.search(r"\s+".join(re.escape(t) for t in tokens), text)
    return (m.start(), m.end()) if m else None


@dataclass
class Rejection:
    reason: str
    detail: str
    requirement_id: str | None = None
    related_requirement_id: str | None = None
    count: int = 1  # how many raw findings this rejection covers (0 for structural problems)
    raw: Any = None

    def to_dict(self) -> dict:
        return {
            "reason": self.reason,
            "detail": self.detail,
            "requirement_id": self.requirement_id,
            "related_requirement_id": self.related_requirement_id,
            "count": self.count,
            "raw": self.raw,
        }


@dataclass
class ValidationContext:
    mode: str
    texts: dict  # requirement_id -> original text for every requirement visible in this batch
    batch_ids: set
    candidate_pairs: set = field(default_factory=set)  # set[frozenset]; pair mode only
    prompt_version: str = "unknown"
    model: str = "unknown"
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class ValidationResult:
    findings: list = field(default_factory=list)
    rejections: list = field(default_factory=list)
    returned_keys: set = field(default_factory=set)  # rid (single) or frozenset pair (pair)
    raw_finding_count: int = 0
    malformed: bool = False

    @property
    def ungrounded_count(self) -> int:
        return sum(r.count for r in self.rejections if r.reason in UNGROUNDED_REASONS)

    @property
    def rejected_finding_count(self) -> int:
        return sum(r.count for r in self.rejections)


def validate_tool_output(tool_input: Any, ctx: ValidationContext) -> ValidationResult:
    res = ValidationResult()
    if not isinstance(tool_input, dict) or not isinstance(tool_input.get("results"), list):
        res.malformed = True
        res.rejections.append(
            Rejection(R_MALFORMED_OUTPUT, "tool input must be an object with a 'results' array", count=0, raw=tool_input)
        )
        return res
    seen_units: set = set()
    for entry in tool_input["results"]:
        _validate_entry(entry, ctx, res, seen_units)
    return res


def _validate_entry(entry: Any, ctx: ValidationContext, res: ValidationResult, seen_units: set) -> None:
    if not isinstance(entry, dict):
        res.rejections.append(Rejection(R_MALFORMED_ENTRY, "entry is not an object", count=0, raw=entry))
        return

    rid = entry.get("requirement_id")
    rel = entry.get("related_requirement_id")
    if rel == "":
        rel = None
    raw_findings = entry.get("findings")
    n = len(raw_findings) if isinstance(raw_findings, list) else 0
    res.raw_finding_count += n

    def reject_entry(reason: str, detail: str) -> None:
        res.rejections.append(
            Rejection(
                reason,
                detail,
                rid if isinstance(rid, str) else None,
                rel if isinstance(rel, str) else None,
                count=n,
                raw=entry,
            )
        )

    if not isinstance(rid, str) or rid not in ctx.batch_ids:
        reject_entry(R_ID_NOT_IN_BATCH, f"requirement_id {rid!r} is not in this batch")
        return
    if rel is not None and not isinstance(rel, str):
        reject_entry(R_MALFORMED_ENTRY, "related_requirement_id must be a string or null")
        return
    if not isinstance(raw_findings, list):
        reject_entry(R_MALFORMED_ENTRY, "'findings' must be an array")
        return

    if ctx.mode == C.MODE_SINGLE:
        if rel is not None:
            reject_entry(R_UNEXPECTED_RELATED, "single-requirement findings must not carry related_requirement_id")
            return
        unit: Any = rid
    else:
        if rel is None:
            reject_entry(R_MISSING_RELATED, "pair findings need related_requirement_id")
            return
        if rel == rid:
            reject_entry(R_SELF_PAIR, "a requirement cannot be paired with itself")
            return
        if rel not in ctx.batch_ids:
            reject_entry(R_ID_NOT_IN_BATCH, f"related_requirement_id {rel!r} is not in this batch")
            return
        unit = pair_key(rid, rel)
        if unit not in ctx.candidate_pairs:
            reject_entry(R_PAIR_NOT_IN_CANDIDATES, f"({rid}, {rel}) is not in the candidate pair list for this batch")
            return

    if unit in seen_units:
        reject_entry(R_DUPLICATE_ENTRY, "the model returned this requirement/pair more than once; first entry kept")
        return
    seen_units.add(unit)
    res.returned_keys.add(unit)

    seen_types: set = set()
    for raw in raw_findings:
        finding, rejection = _validate_finding(raw, rid, rel, ctx, seen_types)
        if rejection is not None:
            res.rejections.append(rejection)
        else:
            res.findings.append(finding)


def _validate_finding(raw: Any, rid: str, rel: str | None, ctx: ValidationContext, seen_types: set):
    def rej(reason: str, detail: str):
        return None, Rejection(reason, detail, rid, rel, 1, raw)

    if not isinstance(raw, dict):
        return rej(R_MALFORMED_FINDING, "finding is not an object")

    issue_type = raw.get("issue_type")
    if not isinstance(issue_type, str) or issue_type not in C.ISSUE_TYPES:
        return rej(R_INVALID_ISSUE_TYPE, f"issue_type {issue_type!r} is not in the closed list {list(C.ISSUE_TYPES)}")
    if issue_type not in C.ALLOWED_TYPES_BY_MODE[ctx.mode]:
        return rej(R_TYPE_NOT_ALLOWED, f"{issue_type} is not allowed in {ctx.mode} mode")

    explanation = raw.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        return rej(R_MISSING_EXPLANATION, "explanation is missing or empty")

    conf = raw.get("confidence")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not math.isfinite(conf) or not 0 <= conf <= 1:
        return rej(R_CONFIDENCE, f"confidence {conf!r} is not a number in [0, 1]")

    quote = raw.get("evidence_quote")
    if not isinstance(quote, str) or not quote.strip():
        return rej(R_QUOTE_EMPTY, "evidence_quote is missing or empty")
    if len(quote.strip()) < MIN_QUOTE_CHARS:
        return rej(R_QUOTE_TOO_SHORT, f"evidence_quote shorter than {MIN_QUOTE_CHARS} characters")

    text = ctx.texts[rid]
    loc = locate_quote(quote, text)
    if loc is None:
        for other_id, other_text in ctx.texts.items():
            if other_id != rid and locate_quote(quote, other_text) is not None:
                return rej(R_QUOTE_FROM_OTHER, f"quote appears in {other_id!r}, not in the finding's own requirement {rid!r}")
        return rej(R_QUOTE_NOT_VERBATIM, "quote does not appear verbatim in the requirement text")
    start, end = loc

    # One finding per issue type, with one exception (Week 11, G39): in single mode a SECOND finding of the same
    # type is kept when its quote does not overlap the first, so two different ambiguities in one requirement
    # both reach the reviewer. It gets the id suffix "-2". Pairs, a third finding, or an overlap stay rejected.
    prior = [s for s in seen_types if isinstance(s, tuple) and s[0] == issue_type]
    if prior:
        overlaps = any(start < e and end > s for _t, s, e in prior)
        if ctx.mode != C.MODE_SINGLE or len(prior) >= MAX_SAME_TYPE or overlaps:
            why = "overlapping evidence" if overlaps else ("pair mode" if ctx.mode != C.MODE_SINGLE else "limit reached")
            return rej(R_DUPLICATE_FINDING, f"more than one {issue_type} finding for the same requirement/pair ({why})")
    seen_types.add((issue_type, start, end))
    finding_id = make_finding_id(rid, issue_type, rel) + (f"-{len(prior) + 1}" if prior else "")

    finding = {
        "finding_id": finding_id,
        "requirement_id": rid,
        "issue_type": issue_type,
        "evidence_quote": text[start:end],  # canonical verbatim slice, not the model's string
        "evidence_char_start": start,
        "evidence_char_end": end,
        "confidence": float(conf),
        "explanation": explanation.strip(),
        "related_requirement_id": rel,
        "status": "pending",
        "prompt_version": ctx.prompt_version,
        "model": ctx.model,
        "created_at": ctx.created_at,
    }
    errors = errors_for_finding(finding)
    if errors:
        seen_types.discard((issue_type, start, end))
        return rej(R_SCHEMA_VIOLATION, "; ".join(errors))
    return finding, None
