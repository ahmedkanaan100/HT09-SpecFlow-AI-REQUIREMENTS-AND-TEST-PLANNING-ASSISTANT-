"""Readers: .txt/.md, .docx and .pdf -> (document text, blocks).

Offsets in the output are Unicode code points into the *document text*:
  * .txt/.md - the decoded file itself, unchanged, so offsets point straight into the file.
  * .docx    - one line per paragraph / table cell, in reading order.
  * .pdf     - one line per paragraph after removing running headers/footers, joining wrapped lines
               and re-joining words hyphenated across a line break.
For .docx/.pdf, `extract.py --text-out` writes this text so offsets can be checked.
"""
from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass

from .layout import LIST_MARKER, Block, Line, build_blocks, classify

SUPPORTED = (".txt", ".md", ".docx", ".pdf")


class ExtractionError(ValueError):
    """The file cannot be read (corrupt, encrypted, scanned PDF without text, unsupported type)."""


@dataclass
class Document:
    text: str
    blocks: list[Block]
    has_pages: bool


def read_document(raw: bytes, filename: str) -> Document:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in (".txt", ".md"):
        return read_text(_decode(raw))
    if ext == ".docx":
        return read_docx(raw)
    if ext == ".pdf":
        return read_pdf(raw)
    if ext == ".doc":
        raise ExtractionError("legacy .doc files are not supported; save the file as .docx or PDF")
    raise ExtractionError(f"unsupported file type {ext or '(none)'}; expected one of {', '.join(SUPPORTED)}")


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


# --------------------------------------------------------------------------- plain text
def read_text(text: str) -> Document:
    lines, pos = [], 0
    for raw_line in text.splitlines(keepends=True):
        body = raw_line.rstrip("\r\n")
        lines.append(Line(pos, pos + len(body)))
        # A form feed is a page break in plain-text exports.
        pos += len(raw_line)
    has_pages = "\f" in text
    if has_pages:
        page = 1
        for ln in lines:
            ln.page = page
            page += text.count("\f", ln.start, ln.end + 1)
    return Document(text, build_blocks(text, lines, merge_soft_wraps=True), has_pages)


# --------------------------------------------------------------------------- docx
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read_docx(raw: bytes) -> Document:
    try:
        import docx  # python-docx
        from docx.opc.exceptions import PackageNotFoundError
    except ImportError as exc:  # pragma: no cover - dependency documented in requirements.txt
        raise ExtractionError("python-docx is not installed (pip install python-docx)") from exc
    try:
        d = docx.Document(io.BytesIO(raw))
    except (PackageNotFoundError, KeyError, ValueError, Exception) as exc:  # zip/xml errors vary
        raise ExtractionError(f"not a readable .docx file: {exc}") from exc

    paras = list(_docx_paragraphs(d))
    page_marks = any(any(_page_breaks(p)) for p, _ in paras)

    parts, lines, pos, page = [], [], 0, 1
    counters: list[int] = []
    for p, in_table in paras:
        before, after = _page_breaks(p)
        page += before
        txt = re.sub(r"[\t\n\v\r]+", " ", p.text).strip()
        if txt:
            # Table cells are never section headings ("Interface" | "The controller shall ...").
            style = "cell" if in_table else _docx_style(p)
            lvl = int(style.split(":")[1]) if style and style.startswith("heading:") else 0
            if lvl >= 1 and _has_numbering(p) and not re.match(r"\d", txt):
                counters = (counters + [0] * lvl)[:lvl]
                counters[lvl - 1] += 1
                txt = ".".join(str(c) for c in counters) + " " + txt   # Word auto-numbering is not in p.text
            parts.append(txt)
            lines.append(Line(pos, pos + len(txt), page if page_marks else None, style))
            pos += len(txt) + 1
        else:
            parts.append("")
            lines.append(Line(pos, pos))
            pos += 1
        page += after
    text = "\n".join(parts)
    return Document(text, build_blocks(text, lines), page_marks)


def _docx_paragraphs(d):
    """(paragraph, in_table) in reading order, including table cells and content controls."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    def walk(parent_el, parent):
        for child in parent_el.iterchildren():
            if child.tag == _W + "p":
                yield Paragraph(child, parent), False
            elif child.tag == _W + "tbl":
                seen = set()
                for row in Table(child, parent).rows:
                    for cell in row.cells:
                        if id(cell._tc) in seen:    # merged cells repeat
                            continue
                        seen.add(id(cell._tc))
                        for p, _ in walk(cell._tc, cell):
                            yield p, True
                        yield Paragraph(_empty_p(), parent), True   # cell boundary = paragraph break
            elif child.tag == _W + "sdt":
                content = child.find(_W + "sdtContent")
                if content is not None:
                    yield from walk(content, parent)

    yield from walk(d.element.body, d)


def _empty_p():
    from docx.oxml import OxmlElement
    return OxmlElement("w:p")


def _page_breaks(p) -> tuple[int, int]:
    """(breaks before this paragraph starts, breaks inside it). Uses Word's last-rendered page breaks
    and explicit page breaks; documents never opened in Word have neither, and get page = null."""
    el = p._p
    before = 1 if el.find(f"{_W}pPr/{_W}pageBreakBefore") is not None else 0
    inside = len(el.findall(f".//{_W}lastRenderedPageBreak"))
    inside += sum(1 for br in el.iter(_W + "br") if br.get(_W + "type") == "page")
    return before, inside


def _docx_style(p) -> str | None:
    name = (p.style.name if p.style is not None else "") or ""
    m = re.match(r"heading\s*(\d)", name, re.I)
    if m:
        return f"heading:{m.group(1)}"
    if name.lower() == "title":
        return "heading:0"
    if "list" in name.lower() or p._p.find(f"{_W}pPr/{_W}numPr") is not None:
        return "list"
    return None


def _has_numbering(p) -> bool:
    if p._p.find(f"{_W}pPr/{_W}numPr") is not None:
        return True
    st = p.style
    while st is not None:
        if st.element.find(f"{_W}pPr/{_W}numPr") is not None:
            return True
        st = st.base_style
    return False


# --------------------------------------------------------------------------- pdf
_PAGE_NUMBER = re.compile(r"^(?:page\s*)?[-–—\s]*\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?[-–—\s]*$", re.I)


def read_pdf(raw: bytes) -> Document:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover
        raise ExtractionError("pypdf is not installed (pip install pypdf)") from exc
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("the PDF is password-protected")
        pages = [(pg.extract_text() or "") for pg in reader.pages]
    except ExtractionError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ExtractionError(f"not a readable PDF: {exc}") from exc
    if not any(p.strip() for p in pages):
        raise ExtractionError("the PDF has no extractable text (scanned image?); run OCR first")

    page_lines = [[ln.strip() for ln in p.splitlines()] for p in pages]
    boiler = _running_lines(page_lines)
    paras: list[tuple[str, int]] = []   # (text, page) after joining wrapped lines
    for pno, lines in enumerate(page_lines, start=1):
        kept = [ln for ln in lines if ln and _norm_boiler(ln) not in boiler and not _PAGE_NUMBER.match(ln)]
        width = max((len(ln) for ln in kept), default=0)
        for ln in kept:
            # A sentence may run on across a page break; it keeps the page it started on.
            if paras and _continues(paras[-1][0], ln, width):
                prev, ppage = paras[-1]
                if re.search(r"[a-z]-$", prev) and ln[:1].islower():
                    paras[-1] = (prev[:-1] + ln, ppage)
                else:
                    paras[-1] = (prev + " " + ln, ppage)
            else:
                paras.append((ln, pno))
    parts, lines, pos = [], [], 0
    for txt, pno in paras:
        parts.append(txt)
        lines.append(Line(pos, pos + len(txt), pno))
        pos += len(txt) + 1
    text = "\n".join(parts)
    return Document(text, build_blocks(text, lines), True)


def _norm_boiler(line: str) -> str:
    return re.sub(r"\d+", "#", line.lower())


def _running_lines(page_lines: list[list[str]]) -> set[str]:
    """Header/footer lines: the same text (digits ignored) among the first/last 3 lines of most pages."""
    n_pages = len(page_lines)
    if n_pages < 2:
        return set()
    c = Counter()
    for lines in page_lines:
        nonblank = [ln for ln in lines if ln]
        c.update({_norm_boiler(ln) for ln in nonblank[:3] + nonblank[-3:]})
    need = n_pages if n_pages < 5 else 0.6 * n_pages   # short documents: on every page
    return {k for k, n in c.items() if n >= need}


def _continues(prev: str, nxt: str, width: int) -> bool:
    """Is `nxt` the wrapped continuation of the paragraph `prev`?"""
    if prev.endswith((".", "!", "?", ":", ";")):
        return False
    kind = classify(nxt)
    if LIST_MARKER.match(nxt) or (kind[0] == "heading" and kind[1] is not None):
        return False
    if nxt[:1].islower():
        return True
    # A short line that does not end a sentence, followed by a capitalised line, is a title, not a wrap.
    return len(prev) >= 0.6 * width
