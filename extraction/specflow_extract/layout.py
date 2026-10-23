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
# The document's own requirement id at the start of a line or table row: "SR-01 The ...", "REQ_12: The ...".
# It needs a '-' or '_' and must be followed by a capitalised word, so "IEC-61508 compliance shall" is not one.
ROW_LABEL = re.compile(r"^([A-Z][A-Z0-9]{0,7}[-_](?:[A-Z]{1,6}[-_])?\d{1,4}(?:[.\-]\d{1,4})*[a-z]?)[\s:|.\-–—]*\s(?=[\"'(“]?[A-Z])")
# A whole table cell that is an id: "SR-01", "REQ-012", "FR 3.2", "3.1.2".
ID_CELL = re.compile(r"^(?:[A-Za-z]{1,8}[-_ ]?(?:[A-Za-z]{1,6}[-_])?\d{1,4}(?:[.\-]\d{1,4})*[a-z]?|\d{1,3}(?:\.\d{1,3})+\.?)$")
# A numbered clause that is not a heading: "3.1.2 The controller shall ...", "3.1.3 a) The ...".
_CLAUSE = re.compile(r"^(\d{1,3}(?:\.\d{1,3})+)\.?(?:\s+(\(?(?:[a-z]|[ivx]{1,4}|\d{1,2})\)|[a-z]\.))?\s+(?=[\"'(“]?[A-Z])")
_MD_HEADING = re.compile(r"^#{1,6}\s+")
# "Figure 3: ...", "Fig. 2 - ...", "Table 4.1: ..." - a caption describes a figure; it is never a requirement.
CAPTION = re.compile(r"^(?:figure|fig\.?|table|tbl\.?|diagram|image|illustration|photo|chart)\s*[A-Z]?\d*(?:[.\-]\d+)*\s*[:.\-–—]\s", re.I)


@dataclass
class Block:
    kind: str                  # heading | para | item | caption
    start: int                 # content span in the document text (list marker / row label excluded)
    end: int
    page: int | None = None
    number: str | None = None  # headings: "3.2"
    title: str | None = None   # headings: "Logging"
    level: int | None = None   # headings: 1 for "3", 2 for "3.2"
    label: str | None = None   # the document's own label: "SR-01" (id column / prefix), "3.1.2 a)" (clause)


@dataclass
class Line:
    """One physical/logical line before grouping. `style` is a reader hint: 'heading:<level>', 'list', 'cell',
    'caption' or None. `label` is a row label from a table's id column. `page_start` marks the first line of a
    new page, which may continue a sentence from the previous page."""
    start: int
    end: int
    page: int | None = None
    style: str | None = None
    label: str | None = None
    page_start: bool = False


def _heading_ok(title: str) -> bool:
    words = title.split()
    # "4 Shall Statements Summary" is a heading: the modal is mentioned, not used as a verb.
    return (0 < len(words) <= _HEADING_MAX_WORDS and not modal_matches(title)
            and not title.rstrip().endswith((".", "!", "?", ";", ",")) and title[0].isupper())


def classify(text: str, after_colon: bool = False) -> tuple:
    """('heading', number, title) | ('item', marker_len) | ('para',). `text` is already stripped."""
    md = _MD_HEADING.match(text)
    if md and not modal_matches(text):           # markdown "## 4 Interfaces"
        kind = classify(text[md.end():])
        return kind if kind[0] == "heading" else ("heading", None, text[md.end():].strip())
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


def starts_new_unit(line: str) -> bool:
    """A line that always begins a new block: list item, numbered clause, row label or numbered heading."""
    return bool(LIST_MARKER.match(line) or _NUMBERED_HEADING.match(line) or ROW_LABEL.match(line)
                or _CLAUSE.match(line) or CAPTION.match(line) or _MD_HEADING.match(line))


def strip_label(text: str, s: int, e: int) -> tuple[int, str | None]:
    """'SR-01 The ...' / '3.1.2 a) The ...' -> (start of the statement, label)."""
    body = text[s:e]
    m = ROW_LABEL.match(body)
    if m:
        return s + m.end(), m.group(1)
    m = _CLAUSE.match(body)
    if m:
        return s + m.end(), " ".join(g for g in m.groups() if g)
    return s, None


def build_blocks(text: str, lines: list[Line], merge_soft_wraps: bool = False) -> list[Block]:
    """Classify lines into blocks. With `merge_soft_wraps` (plain text), a paragraph line that does not end
    a sentence continues onto the next line when that line starts in lower case or the first ends with ','.
    A line flagged `page_start` continues an unfinished sentence from the previous page even when capitalised."""
    blocks: list[Block] = []
    after_colon = False
    open_para: Block | None = None
    clause: str | None = None          # number of the last numbered clause ("3.1.3"), prefix for its a), b) items
    for ln in lines:
        s, e = trim(text, ln.start, ln.end)
        if s == e:
            open_para, after_colon = None, False
            continue
        body = text[s:e]
        if open_para is not None and ln.style is None and (merge_soft_wraps or ln.page_start):
            prev = text[open_para.start:open_para.end]
            if (not prev.endswith(_TERMINAL) and not starts_new_unit(body) and not CAPTION.match(prev)
                    and (body[0].islower() or prev.endswith((",", "(", "-")) or ln.page_start)):
                open_para.end = e
                continue
        if ln.style == "caption" or (ln.style is None and CAPTION.match(body)):
            b = Block("caption", s, e, ln.page)
        elif ln.style and ln.style.startswith("heading"):
            num_m = _NUMBERED_HEADING.match(body)
            lvl = ln.style.split(":", 1)[1] if ":" in ln.style else ""
            if num_m:
                number, title = num_m.group(1), num_m.group(2).strip()
            else:
                number, title = None, body
            b = Block("heading", s, e, ln.page, number, title, heading_level(number) or (int(lvl) if lvl.isdigit() else None))
        elif ln.style == "list":
            b = Block("item", s, e, ln.page, label=clause)
        elif ln.style == "cell":
            # A table cell is one unit: never merged with a neighbouring cell or line.
            cs, lbl = strip_label(text, s, e)
            b = Block("para", cs, e, ln.page, label=ln.label or lbl)
        else:
            kind = classify(body, after_colon)
            if kind[0] == "heading" and kind[1] is None and _is_table_header(body):
                kind = ("para",)            # a table's header row ("ID  Requirement  Priority"), not a heading
            if kind[0] == "heading":
                b = Block("heading", s, e, ln.page, kind[1], kind[2], heading_level(kind[1]))
            elif kind[0] == "item":
                ms, me = trim(text, s + kind[1], e)
                marker = body[:kind[1]].strip()
                own = marker if any(c.isalnum() for c in marker) else None
                # "a)" under clause 3.1.2 is "3.1.2 a)"; a plain bullet only inherits the clause after a lead-in.
                prefix = clause if (own or after_colon) else None
                b = Block("item", ms, me, ln.page, label=" ".join(x for x in (prefix, own) if x) or None)
                if not own and not after_colon:
                    clause = None
            else:
                cs, lbl = strip_label(text, s, e)
                clause = lbl.split()[0] if lbl and _CLAUSE.match(body) else None
                b = Block("para", cs, e, ln.page, label=ln.label or lbl)
        blocks.append(b)
        open_para = b if b.kind in ("para", "item") and ln.style != "cell" else None
        if b.kind == "heading":
            clause = None
            after_colon = False
        elif text[b.start:b.end].endswith(":"):
            after_colon = True
        elif b.kind == "para":
            after_colon = False
    return blocks


_HEADER_WORDS = {"id", "req", "ref", "no", "no.", "#", "requirement", "requirements", "description", "text",
                 "priority", "rationale", "status", "source", "verification", "method", "type", "owner", "statement"}


def _is_table_header(line: str) -> bool:
    """'ID  Requirement  Priority' - a row of column names (at least two, all from the usual set)."""
    words = line.lower().replace("|", " ").split()
    return len(words) >= 2 and sum(w in _HEADER_WORDS for w in words) >= max(2, len(words) - 1)
