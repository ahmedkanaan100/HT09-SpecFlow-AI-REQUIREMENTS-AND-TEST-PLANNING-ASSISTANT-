"""Turn a document's text into blocks: headings, paragraphs and list items, each with a page number.

Every reader (txt, docx, pdf) produces one `document text` string and a list of `Block`s whose
`start`/`end` are offsets into that string. All character offsets in the output are taken from these
spans, so `document_text[char_start:char_end] == text` holds for every requirement.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MODAL_RE = re.compile(r"\b(shall|must|should)\b", re.I)

# A modal verb used as a word, not as a verb: 'use "shall" for mandatory', 'shall and should', 'shall.'
_MENTION_AFTER = re.compile(r"\s*(?:[\"'\u201d\u2019.;)/]|(?:for|and|or|is|are|was|means|denotes|indicates|statements?|verbs?|keywords?)\b)", re.I)


def modal_matches(sentence: str) -> list[re.Match]:
    """Modal verbs that are used as verbs (mentions such as 'shall for mandatory behaviour' are left out)."""
    out = []
    for m in MODAL_RE.finditer(sentence):
        before = sentence[m.start() - 1:m.start()]
        if before in ("\"", "'", "\u201c", "\u2018") or _MENTION_AFTER.match(sentence, m.end()):
            continue
        out.append(m)
    return out


# "3.2 Logging", "1. Performance", "A.1 Glossary" (no modal, short, no sentence punctuation).
_NUMBERED_HEADING = re.compile(r"^((?:\d{1,3}|[A-Z])(?:\.\d{1,3})*)\.?\s+(\S.*)$")
# "Section 4: Security", "Appendix B - Glossary"
_NAMED_HEADING = re.compile(r"^(?:section|chapter|appendix|part)\s+([A-Z0-9]{1,3}(?:\.\d{1,3})*)\b[\s:.\-–—]*(.*)$", re.I)
# "- item", "* item", "• item", "1) item", "(a) item", "a. item", "iv) item"
LIST_MARKER = re.compile(r"^(?:[-*•▪◦‣–⁃]|\(?(?:\d{1,2}|[a-zA-Z]|[ivxIVX]{1,4})[.)])\s+")
_TERMINAL = (".", "!", "?", ";", ":")
_HEADING_MAX_WORDS = 12


@dataclass
class Block:
    kind: str                  # heading | para | item
    start: int                 # content span in the document text (list marker excluded)
    end: int
    page: int | None = None
    number: str | None = None  # headings: "3.2"
    title: str | None = None   # headings: "Logging"
    level: int | None = None   # headings: 1 for "3", 2 for "3.2"


@dataclass
class Line:
    """One physical/logical line before grouping. `style` is a reader hint: 'heading:<level>', 'list', 'cell' or None."""
    start: int
    end: int
    page: int | None = None
    style: str | None = None


def _heading_ok(title: str) -> bool:
    words = title.split()
    # "4 Shall Statements Summary" is a heading: the modal is mentioned, not used as a verb.
    return (0 < len(words) <= _HEADING_MAX_WORDS and not modal_matches(title)
            and not title.rstrip().endswith((".", "!", "?", ";", ",")) and title[0].isupper())


def classify(text: str, after_colon: bool = False) -> tuple:
    """('heading', number, title) | ('item', marker_len) | ('para',). `text` is already stripped."""
    m = _NAMED_HEADING.match(text)
    if m and not modal_matches(text):
        return ("heading", m.group(1), m.group(2).strip() or None)
    m = _NUMBERED_HEADING.match(text)
    # Right after "...the following:" a numbered line is a list item, not a heading.
    if m and not after_colon and _heading_ok(m.group(2)):
        return ("heading", m.group(1), m.group(2).strip())
    m = LIST_MARKER.match(text)
    if m:
        return ("item", m.end())
    if not after_colon and _heading_ok(text) and not text.endswith(":"):
        return ("heading", None, text)
    return ("para",)


def heading_level(number: str | None) -> int | None:
    return number.count(".") + 1 if number else None


def trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def build_blocks(text: str, lines: list[Line], merge_soft_wraps: bool = False) -> list[Block]:
    """Classify lines into blocks. With `merge_soft_wraps` (plain text), a paragraph line that does not end
    a sentence continues onto the next line when that line starts in lower case or the first ends with ','."""
    blocks: list[Block] = []
    after_colon = False
    open_para: Block | None = None
    for ln in lines:
        s, e = trim(text, ln.start, ln.end)
        if s == e:
            open_para, after_colon = None, False
            continue
        body = text[s:e]
        if open_para is not None and merge_soft_wraps and ln.style is None:
            prev = text[open_para.start:open_para.end]
            if (not prev.endswith(_TERMINAL) and not LIST_MARKER.match(body) and not _NUMBERED_HEADING.match(body)
                    and (body[0].islower() or prev.endswith((",", "(", "-")))):
                open_para.end = e
                continue
        if ln.style and ln.style.startswith("heading"):
            num_m = _NUMBERED_HEADING.match(body)
            lvl = ln.style.split(":", 1)[1] if ":" in ln.style else ""
            if num_m:
                number, title = num_m.group(1), num_m.group(2).strip()
            else:
                number, title = None, body
            b = Block("heading", s, e, ln.page, number, title, heading_level(number) or (int(lvl) if lvl.isdigit() else None))
        elif ln.style == "list":
            b = Block("item", s, e, ln.page)
        elif ln.style == "cell":
            b = Block("para", s, e, ln.page)
        else:
            kind = classify(body, after_colon)
            if kind[0] == "heading":
                b = Block("heading", s, e, ln.page, kind[1], kind[2], heading_level(kind[1]))
            elif kind[0] == "item":
                ms, me = trim(text, s + kind[1], e)
                b = Block("item", ms, me, ln.page)
            else:
                b = Block("para", s, e, ln.page)
        blocks.append(b)
        open_para = b if b.kind in ("para", "item") else None
        if b.kind == "heading":
            after_colon = False
        elif text[b.start:b.end].endswith(":"):
            after_colon = True
        elif b.kind == "para":
            after_colon = False
    return blocks
