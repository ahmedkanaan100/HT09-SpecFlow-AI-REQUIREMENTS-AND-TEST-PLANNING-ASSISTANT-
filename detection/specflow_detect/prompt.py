"""Prompt loading and user-message construction."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import constants as C

PROMPT_DIR = Path(__file__).resolve().parent.parent / "prompts"
_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.S)


@dataclass(frozen=True)
class PromptTemplate:
    version: str
    system: str
    path: Path
    meta: dict = field(default_factory=dict, compare=False)  # front-matter keys, e.g. second_look (detect_v3)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.system.encode("utf-8")).hexdigest()[:12]


def load_prompt(filename: str = C.DEFAULT_DETECT_PROMPT) -> PromptTemplate:
    path = PROMPT_DIR / filename
    raw = path.read_text(encoding="utf-8")
    m = _FRONT_MATTER.match(raw)
    if not m:
        raise ValueError(f"{path} must start with a '---' front-matter block containing prompt_version")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    if "prompt_version" not in meta:
        raise ValueError(f"{path} front matter has no prompt_version")
    return PromptTemplate(version=meta["prompt_version"], system=m.group(2).strip(), path=path, meta=meta)


_WRAPPER_TAGS = re.compile(
    r"<(/?)(requirements?|pairs?|requirement_[ab]|related_requirement|findings?|text|similarity|suspected_type|task"
    r"|already_reported|still_to_check)\b", re.I
)


def safe_text(text: str) -> str:
    """Stop requirement text from opening or closing our wrapper tags (prompt-structure injection).
    Only affects pathological input. The validator still compares quotes against the ORIGINAL text,
    so a quote that includes an altered span is simply rejected as not verbatim."""
    return _WRAPPER_TAGS.sub(r"<\1 \2", text)


def build_single_message(batch: list[dict]) -> str:
    parts = [
        '<task mode="single">',
        "Assess each requirement below for ambiguous, missing_measure and untestable issues only. "
        "Call report_findings once with exactly one entry per requirement id "
        "(use an empty findings array when there is nothing to report).",
        "</task>",
        "<requirements>",
    ]
    for r in batch:
        parts += [f'<requirement id="{r["requirement_id"]}">', safe_text(r["text"]), "</requirement>"]
    parts.append("</requirements>")
    return "\n".join(parts)


def build_second_look_message(batch: list[dict]) -> str:
    """detect_v3 second look. Each unit: requirement_id, text, already [(issue_type, quote)], still [issue_type]."""
    parts = [
        '<task mode="second_look">',
        "Each requirement below already has the findings listed under already_reported. For each one, report only "
        "NEW findings of the types under still_to_check, on a different phrase. Call report_findings once with exactly "
        "one entry per requirement id (use an empty findings array when there is nothing more to report).",
        "</task>",
        "<requirements>",
    ]
    for r in batch:
        done = "; ".join(f'{t}: "{safe_text(q)}"' for t, q in r["already"])
        parts += [
            f'<requirement id="{r["requirement_id"]}">',
            safe_text(r["text"]),
            f"<already_reported>{done}</already_reported>",
            f"<still_to_check>{', '.join(r['still'])}</still_to_check>",
            "</requirement>",
        ]
    parts.append("</requirements>")
    return "\n".join(parts)


def build_pair_message(batch: list[dict]) -> str:
    parts = [
        '<task mode="pair">',
        "For each candidate pair below decide whether it is a duplicate_meaning or a potential_conflict. "
        "Call report_findings once with exactly one entry per pair: requirement_id = id of requirement_a, "
        "related_requirement_id = id of requirement_b, evidence_quote copied from requirement_a. "
        "Use an empty findings array when the pair is neither.",
        "</task>",
        "<pairs>",
    ]
    for p in batch:
        sim = "unknown" if p.get("similarity") is None else f'{p["similarity"]}'
        st = p.get("suspected_type") or "unknown"
        parts += [
            "<pair>",
            f"<similarity>{sim}</similarity>",
            f"<suspected_type>{st}</suspected_type>",
            f'<requirement_a id="{p["id_a"]}">',
            safe_text(p["text_a"]),
            "</requirement_a>",
            f'<requirement_b id="{p["id_b"]}">',
            safe_text(p["text_b"]),
            "</requirement_b>",
            "</pair>",
        ]
    parts.append("</pairs>")
    return "\n".join(parts)


# Backwards-compatible alias (pre-Week 6 name).
_safe = safe_text
