"""Sentences, requirement detection (shall / must / should) and compound-requirement splitting.

Every piece returned here is a span of the document text, so the requirement `text` is always a verbatim
slice of the source. When a split leaves a fragment without its subject ("shall alert the operator"),
`normalized_text` restores it ("The system shall alert the operator."); that is what the id is hashed on.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .layout import MODAL_RE, modal_matches, trim

_BOUNDARY = re.compile(r"[.!?]+[\"')\]”’]*\s+(?=[\"'(\[“‘]?[A-Z0-9])")
_ABBREV = {"e.g", "i.e", "vs", "approx", "fig", "no", "nos", "sec", "cf", "incl", "ref", "eq", "dr", "mr", "ms", "st", "al", "resp"}
# Informative text that happens to contain a modal verb.
_INFORMATIVE = re.compile(r"^(?:note|notes|example|e\.g\.|rationale|comment)\b\s*[:\-–\d]", re.I)
# Clause separators before a second modal: "; and", ", and", " and ", ", but", ", while".
_CLAUSE_SEP = re.compile(r"\s*;\s*(?:and\s+|but\s+)?|,\s*(?:and|but|while|whereas)\s+(?:also\s+)?|\s+(?:and|but)\s+(?:also\s+)?")
_ENUM_MARK = re.compile(r"(?:(?<=\s)|^)\(?([a-z]|[ivx]{1,4}|\d{1,2})\)\s+")
_ITEM_TAIL = re.compile(r"(?:\s*[;,]\s*(?:and|or)?|\s+(?:and|or))\s*$")
_MAX_SUBJECT_WORDS = 8
# A word broken across a line (or page) end: "require-\nment". Not applied before a capital ("ISO-\n9001").
_LINE_HYPHEN = re.compile(r"(?<=[A-Za-z])-[ \t]*(?:\r\n|\r|\n|\f)[\s]*(?=[a-z])")


@dataclass
class Piece:
    start: int
    end: int
    normalized: str
    split_reason: str | None = None   # None | multiple_modals | enumeration | list_items
    parent: int | None = None         # start offset of the sentence / lead-in a split piece came from


def sentence_spans(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans, pos = [], start
    for m in _BOUNDARY.finditer(text, start, end):
        before = text[pos:m.start()]
        raw_token = before.rsplit(None, 1)[-1].lstrip("(\"'[") if before.split() else ""
        token = raw_token.lower()
        # A single capital is an initial ("J. Smith"); a lower-case unit ends the sentence ("100 m. Low").
        if token in _ABBREV or (len(raw_token) == 1 and raw_token.isupper()):
            continue
        spans.append(trim(text, pos, m.start() + len(m.group(0).rstrip())))
        pos = m.end()
    spans.append(trim(text, pos, end))
    return [s for s in spans if s[0] < s[1]]


def is_requirement(sentence: str) -> bool:
    # A question ("Should the system log events?", an open issue in a review draft) states no obligation.
    return bool(modal_matches(sentence)) and not _INFORMATIVE.match(sentence) and not sentence.rstrip().endswith("?")


def first_modal(sentence: str) -> str | None:
    ms = modal_matches(sentence)
    return ms[0].group(1).lower() if ms else None


def normalize(sentence: str) -> str:
    """Line-break hyphenation undone ('require-\\nment' -> 'requirement'), whitespace collapsed, first letter
    capitalised, ends with a period."""
    s = _LINE_HYPHEN.sub("", sentence.replace("­", ""))
    s = re.sub(r"\s+", " ", s).strip().rstrip(",;:")
    if not s:
        return s
    s = s[0].upper() + s[1:]
    return s if s.endswith((".", "!", "?")) else s + "."


def subject_of(sentence: str) -> str:
    ms = modal_matches(sentence)
    return sentence[:ms[0].start()].strip() if ms else ""


def _with_subject(fragment: str, subject: str) -> str:
    if subject and MODAL_RE.match(fragment):
        return normalize(f"{subject} {fragment}")
    return normalize(fragment)


def split_compound(text: str, s: int, e: int) -> list[Piece]:
    """Split one requirement sentence into atomic requirements (or return it whole)."""
    sentence = text[s:e]
    subject = subject_of(sentence)
    pieces = _split_enumeration(text, s, e)
    if pieces:
        return pieces
    cuts = _modal_cuts(sentence)
    if not cuts:
        return [Piece(s, e, normalize(sentence))]
    out, pos = [], s
    for cut_start, cut_end in cuts:
        a, b = trim(text, pos, s + cut_start)
        out.append((a, b))
        pos = s + cut_end
    out.append(trim(text, pos, e))
    return [Piece(a, b, _with_subject(text[a:b], subject), "multiple_modals", s) for a, b in out if a < b]


def _modal_cuts(sentence: str) -> list[tuple[int, int]]:
    """Separator spans in front of the 2nd, 3rd ... modal verb that start a new main clause."""
    modals = modal_matches(sentence)
    cuts = []
    for prev, cur in zip(modals, modals[1:]):
        gap_start, gap_end = prev.end(), cur.start()
        seps = [m for m in _CLAUSE_SEP.finditer(sentence, gap_start, gap_end)]
        if not seps:
            continue          # e.g. "shall ensure that users who must ..." (subordinate clause)
        sep = seps[-1]
        clause_subject = sentence[sep.end():gap_end].split()
        if len(clause_subject) > _MAX_SUBJECT_WORDS:
            continue
        if sentence[prev.end():sep.start()].strip() == "":
            continue          # "shall and must" - nothing to split
        cuts.append((sep.start(), sep.end()))
    return cuts


def _split_enumeration(text: str, s: int, e: int) -> list[Piece]:
    """'The system shall: (a) log X; (b) alert Y; and (c) ...' -> one piece per item, lead-in restored."""
    sentence = text[s:e]
    marks = list(_ENUM_MARK.finditer(sentence))
    first = next(iter(modal_matches(sentence)), None)
    if len(marks) < 2 or not first or marks[0].start() < first.end():
        return []
    labels = [m.group(1) for m in marks]
    if not _is_sequence(labels):
        return []
    lead = sentence[:marks[0].start()].strip()
    pieces = []
    for i, m in enumerate(marks):
        seg_end = marks[i + 1].start() if i + 1 < len(marks) else len(sentence)
        seg = sentence[m.end():seg_end]
        tail = _ITEM_TAIL.search(seg)
        if tail and re.search(r"\bor\s*$", tail.group(0)):
            return []         # "(a) X; or (b) Y" is one requirement with alternatives
        a, b = trim(text, s + m.end(), s + seg_end - (len(tail.group(0)) if tail else 0))
        if a < b:
            pieces.append(Piece(a, b, normalize(f"{lead.rstrip(':').strip()} {text[a:b]}"), "enumeration", s))
    return pieces if len(pieces) >= 2 else []


def _is_sequence(labels: list[str]) -> bool:
    if all(lb.isdigit() for lb in labels):
        return [int(x) for x in labels] == list(range(int(labels[0]), int(labels[0]) + len(labels)))
    if all(len(lb) == 1 and lb.isalpha() for lb in labels):
        return [ord(x) for x in labels] == list(range(ord(labels[0]), ord(labels[0]) + len(labels)))
    roman = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"]
    return labels == roman[:len(labels)]
