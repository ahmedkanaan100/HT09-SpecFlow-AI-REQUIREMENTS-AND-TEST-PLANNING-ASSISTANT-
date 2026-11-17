"""Readers: .txt/.md, .docx and .pdf -> (document text, blocks).

Offsets in the output are Unicode code points into the *document text*:
  * .txt/.md - the decoded file itself, unchanged, so offsets point straight into the file. Exception: a
               paginated text export (form feeds) with running headers/footers - those lines are removed, and
               `Document.to_raw` maps offsets back into the file.
  * .docx    - one line per paragraph / table cell, in reading order (headers/footers are not body text).
  * .pdf     - one line per paragraph after removing running headers/footers, joining wrapped lines
               and re-joining words hyphenated across a line break. `Document.to_raw` maps offsets back into
               the raw pypdf text (pages joined with form feeds).
For .docx/.pdf, `extract.py --text-out` writes this text so offsets can be checked.
"""
from __future__ import annotations

import bisect
import io
import re
from collections import Counter
from dataclasses import dataclass, field

from .layout import CAPTION, ID_CELL, LIST_MARKER, ROW_LABEL, Block, Line, build_blocks, classify, starts_new_unit

SUPPORTED = (".txt", ".md", ".docx", ".pdf")


class ExtractionError(ValueError):
    """The file cannot be read (corrupt, encrypted, scanned PDF without text, unsupported type)."""


@dataclass
class Document:
    text: str
    blocks: list[Block]
    has_pages: bool
    pages: int | None = None                  # page count, when the format has pages
    page_starts: list[int] = field(default_factory=list)   # offset in `text` where page 2, 3, ... starts
    raw_text: str | None = None               # text before cleanup, when `text` is not the raw text
    segments: list[tuple[int, int, int]] = field(default_factory=list)  # (text offset, raw offset, length)
    warnings: list[str] = field(default_factory=list)
    # PDF only: page sizes in points, and per raw_text character its glyph box on the page
    # (page, x0, top, x1, bottom; points, origin top-left) or None when the position is unknown.
    page_sizes: list[tuple[float, float]] = field(default_factory=list)
    glyphs: list | None = None

    def page_at(self, offset: int) -> int | None:
        """1-based page of a character offset in `text` (None when the document has no pages)."""
        if not self.has_pages:
            return None
        return bisect.bisect_right(self.page_starts, offset) + 1

    def to_raw(self, offset: int) -> int:
        """Offset in `text` -> offset in `raw_text` (identity when the text was not cleaned)."""
        if not self.segments:
            return offset
        i = max(bisect.bisect_right([s[0] for s in self.segments], offset) - 1, 0)
        start, raw, length = self.segments[i]
        return raw + min(offset - start, length)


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


# --------------------------------------------------------------------------- shared: running headers/footers
_PAGE_NUMBER = re.compile(r"^(?:page\s*)?[-–—\s]*\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?[-–—\s]*$", re.I)


def _norm_boiler(line: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip().lower()))


def _running_lines(page_lines: list[list[str]]) -> set[str]:
    """Header/footer lines: the same text (digits ignored) among the first/last 3 lines of most pages."""
    n_pages = len(page_lines)
    if n_pages < 2:
        return set()
    c = Counter()
    for lines in page_lines:
        nonblank = [ln for ln in lines if ln.strip()]
        c.update({_norm_boiler(ln) for ln in nonblank[:3] + nonblank[-3:]})
    need = n_pages if n_pages < 5 else 0.6 * n_pages   # short documents: on every page
    return {k for k, n in c.items() if n >= need}


def _is_boiler(line: str, boiler: set[str], at_edge: bool) -> bool:
    return at_edge and (_norm_boiler(line) in boiler or bool(_PAGE_NUMBER.match(line.strip())))


# --------------------------------------------------------------------------- plain text
_LINE_END = re.compile(r"\r\n|\r|\n")
_PIPE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_PIPE_RULE = re.compile(r"^[\s|:\-+=]+$")


def read_text(text: str) -> Document:
    # Physical lines: [start, end, page]. A form feed starts a new page; it is whitespace, so a line holding
    # only a form feed is a page break, not a paragraph break.
    phys, pos, page = [], 0, 1
    for m in list(_LINE_END.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        body = text[pos:end]
        lead = len(body) - len(body.lstrip())
        page += body.count("\f", 0, lead)
        phys.append([pos, end, page])
        page += body.count("\f", lead)
        pos = m.end() if m else len(text)
        if m is None:
            break
    if phys and phys[-1][0] == phys[-1][1] and len(phys) > 1:
        phys.pop()                                   # the empty string after a final newline
    has_pages = "\f" in text
    n_pages = phys[-1][2] if phys else 1

    drop: set[int] = set()
    if has_pages:
        by_page: dict[int, list[int]] = {}
        for i, (s, e, p) in enumerate(phys):
            by_page.setdefault(p, []).append(i)
        page_lines = [[text[phys[i][0]:phys[i][1]] for i in idx] for _, idx in sorted(by_page.items())]
        boiler = _running_lines(page_lines)
        for idx in by_page.values():
            nonblank = [i for i in idx if text[phys[i][0]:phys[i][1]].strip()]
            edge = set(nonblank[:3] + nonblank[-3:])
            drop |= {i for i in nonblank if _is_boiler(text[phys[i][0]:phys[i][1]], boiler, i in edge)}
    cleaned = bool(drop)

    # Kept lines, with blank lines at page edges removed so a sentence can run on across the break.
    kept: list[tuple[int, int, int, bool]] = []      # (start, end, page, page_start)
    last_page = phys[0][2] if phys else 1
    for i, (s, e, p) in enumerate(phys):
        if i in drop:
            continue
        blank = not text[s:e].strip()
        if p != last_page:
            while kept and not text[kept[-1][0]:kept[-1][1]].strip():
                kept.pop()
            if blank:
                continue
            kept.append((s, e, p, True))
            last_page = p
            continue
        kept.append((s, e, p, False))

    warnings = [f"removed {len(drop)} running header/footer lines"] if cleaned else []
    if not cleaned:
        doc_text, segments, raw_text = text, [], None
        spans = [(s, e) for s, e, _, _ in kept]
    else:
        parts, segments, spans, cpos = [], [], [], 0
        for s, e, _, _ in kept:
            body = text[s:e].replace("\f", " ")
            parts.append(body)
            segments.append((cpos, s, e - s))
            spans.append((cpos, cpos + len(body)))
            cpos += len(body) + 1
        doc_text, raw_text = "\n".join(parts), text

    lines: list[Line] = []
    for (s, e), (_, _, p, ps) in zip(spans, kept):
        if _PIPE_ROW.match(doc_text[s:e]):
            lines += _pipe_cells(doc_text, s, e, p if has_pages else None)
        else:
            lines.append(Line(s, e, p if has_pages else None, page_start=ps))
    page_starts = []
    if has_pages:
        prev = None
        for (s, _), (_, _, p, _) in zip(spans, kept):
            if prev is not None and p != prev:
                page_starts += [s] * (p - prev)
            prev = p
    return Document(doc_text, build_blocks(doc_text, lines, merge_soft_wraps=True), has_pages,
                    n_pages if has_pages else None, page_starts, raw_text, segments, warnings)


def _pipe_cells(text: str, s: int, e: int, page: int | None) -> list[Line]:
    """'| SR-01 | The controller shall ... | High |' -> one 'cell' line per cell, labelled with the id cell."""
    body = text[s:e]
    if _PIPE_RULE.match(body):
        return []
    bounds = [s + m.start() for m in re.finditer(r"(?<!\\)\|", body)]
    cells = [(a + 1, b) for a, b in zip(bounds, bounds[1:])]
    label = next((text[a:b].strip() for a, b in cells if ID_CELL.match(text[a:b].strip())), None)
    out = [Line(a, b, page, "cell", label) for a, b in cells if text[a:b].strip() != label]
    out.append(Line(e, e))                         # end of row = paragraph break
    return out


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
    page_marks = any(any(_page_breaks(p)) for p, _, _ in paras)

    parts, lines, pos, page = [], [], 0, 1
    counters: list[int] = []
    page_starts: list[int] = []
    images = 0
    for p, in_table, label in paras:
        before, after = _page_breaks(p)
        if before and page_marks:
            page_starts += [pos] * before
        page += before
        images += len(p._p.findall(f".//{_W}drawing")) + len(p._p.findall(".//{urn:schemas-microsoft-com:vml}imagedata"))
        txt = re.sub(r"[\t\n\v\r]+", " ", p.text).replace("­", "").strip()
        if txt:
            # Table cells are never section headings ("Interface" | "The controller shall ...").
            style = "cell" if in_table else _docx_style(p)
            lvl = int(style.split(":")[1]) if style and style.startswith("heading:") else 0
            if lvl >= 1 and _has_numbering(p) and not re.match(r"\d", txt):
                counters = (counters + [0] * lvl)[:lvl]
                counters[lvl - 1] += 1
                txt = ".".join(str(c) for c in counters) + " " + txt   # Word auto-numbering is not in p.text
            parts.append(txt)
            lines.append(Line(pos, pos + len(txt), page if page_marks else None, style, label))
            pos += len(txt) + 1
        else:
            parts.append("")
            lines.append(Line(pos, pos))
            pos += 1
        if after and page_marks:
            page_starts += [pos] * after
        page += after
    text = "\n".join(parts)
    warnings = [f"skipped {images} image(s)"] if images else []
    return Document(text, build_blocks(text, lines), page_marks, page if page_marks else None, page_starts,
                    warnings=warnings)


def _docx_paragraphs(d):
    """(paragraph, in_table, row label) in reading order, including table cells and content controls.
    A table row's label is its id cell ('SR-01'), so the requirement in the next cell keeps the document's id."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    def walk(parent_el, parent, label=None):
        for child in parent_el.iterchildren():
            if child.tag == _W + "p":
                yield Paragraph(child, parent), label is not None, label
            elif child.tag == _W + "tbl":
                seen = set()
                for row in Table(child, parent).rows:
                    cells = []
                    for cell in row.cells:
                        if cell._tc in seen:    # merged cells repeat; retain the XML element
                            continue
                        seen.add(cell._tc)
                        cells.append(cell)
                    row_label = next((c.text.strip() for c in cells if ID_CELL.match(c.text.strip())), "")
                    for cell in cells:
                        if row_label and cell.text.strip() == row_label:
                            continue
                        for p, _, inner in walk(cell._tc, cell, row_label or ""):
                            yield p, True, (inner or row_label or None)
                        yield Paragraph(_empty_p(), parent), True, None   # cell boundary = paragraph break
            elif child.tag == _W + "sdt":
                content = child.find(_W + "sdtContent")
                if content is not None:
                    yield from walk(content, parent, label)

    for p, in_table, label in walk(d.element.body, d):
        yield p, in_table, (label or None)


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
    if name.lower() in ("caption", "table caption", "figure caption"):
        return "caption"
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
def read_pdf(raw: bytes) -> Document:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover
        raise ExtractionError("pypdf is not installed (pip install pypdf)") from exc
    warnings: list[str] = []
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("the PDF is password-protected")
        pages, page_sizes, page_glyphs = [], [], []
        for n, pg in enumerate(reader.pages, start=1):
            try:
                frags: list = []
                txt = pg.extract_text(visitor_text=lambda t, cm, tm, fd, fs: frags.append((t, cm, tm, fd, fs))) or ""
                pages.append(txt)
                page_sizes.append(_page_size(pg))
                page_glyphs.append(_glyph_boxes(txt, frags, n, pg))
            except Exception as exc:  # one damaged page (bad image, broken font) must not lose the document
                warnings.append(f"page {n}: text extraction failed ({type(exc).__name__}: {exc})")
                pages.append("")
                page_glyphs.append([])
                if len(page_sizes) < n:
                    page_sizes.append(_page_size(pg))
    except ExtractionError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ExtractionError(f"not a readable PDF: {exc}") from exc
    if not any(p.strip() for p in pages):
        raise ExtractionError("the PDF has no extractable text (scanned image?); run OCR first")
    empty = [n for n, p in enumerate(pages, start=1) if not p.strip()]
    if empty:
        warnings.append(f"no text on page(s) {', '.join(map(str, empty))} (image-only?)")

    raw_text = "\f".join(pages)
    glyphs: list = []
    for k, g in enumerate(page_glyphs):
        glyphs.extend(g)
        if k < len(page_glyphs) - 1:
            glyphs.append(None)                     # the form feed between pages
    # Raw lines with their offset in raw_text: (stripped text, raw offset, page).
    page_lines: list[list[tuple[str, int]]] = []
    base = 0
    for p in pages:
        out, pos = [], 0
        for ln in p.split("\n"):
            stripped = ln.strip()
            out.append((stripped, base + pos + (len(ln) - len(ln.lstrip()))))
            pos += len(ln) + 1
        page_lines.append(out)
        base += len(p) + 1
    boiler = _running_lines([[t for t, _ in lines] for lines in page_lines])
    hyphenated = {w.lower() for p in pages for w in re.findall(r"\b[A-Za-z]+-[A-Za-z]+\b", p)}

    # Paragraphs as lists of pieces (text, raw offset, page); joined with ' ' (or nothing after a hyphen).
    paras: list[list[list]] = []
    dropped = 0
    for pno, lines in enumerate(page_lines, start=1):
        nonblank = [i for i, (t, _) in enumerate(lines) if t]
        edge = set(nonblank[:3] + nonblank[-3:])
        kept = []
        for i in nonblank:
            if _is_boiler(lines[i][0], boiler, i in edge):
                dropped += 1
            else:
                kept.append(lines[i])
        width = max((len(t) for t, _ in kept), default=0)
        for t, roff in kept:
            # A sentence may run on across a page break; the page map records where the new page starts.
            if paras and _continues(_para_text(paras[-1]), t, width):
                prev = paras[-1][-1]
                m = re.search(r"([A-Za-z]+)-$", prev[0])
                if m and t[:1].islower():
                    nxt = re.match(r"[A-Za-z]+", t)
                    joined_with_hyphen = f"{m.group(1)}-{nxt.group(0) if nxt else ''}".lower()
                    if joined_with_hyphen not in hyphenated:      # "require-|ment" -> "requirement"
                        prev[0] = prev[0][:-1]
                        prev[3] = ""                               # glue: no space before the next piece
                paras[-1].append([t, roff, pno, " "])
            else:
                paras.append([[t, roff, pno, " "]])
    if dropped:
        warnings.append(f"removed {dropped} running header/footer/page-number lines")

    parts, lines, segments, page_starts, pos, cur_page = [], [], [], [], 0, 1
    for para in paras:
        start = pos
        buf = []
        for k, (t, roff, pno, _) in enumerate(para):
            if k:
                glue = para[k - 1][3]
                buf.append(glue)
                pos += len(glue)
            while cur_page < pno:
                page_starts.append(pos)
                cur_page += 1
            segments.append((pos, roff, len(t)))
            buf.append(t)
            pos += len(t)
        txt = "".join(buf)
        parts.append(txt)
        lines.append(Line(start, start + len(txt), para[0][2]))
        pos += 1
    text = "\n".join(parts)
    return Document(text, build_blocks(text, lines), True, len(pages), page_starts, raw_text, segments, warnings,
                    page_sizes, glyphs)


def _page_size(pg) -> tuple[float, float]:
    try:
        box = pg.mediabox
        w, h = float(box.width), float(box.height)
        return (h, w) if int(pg.get("/Rotate", 0) or 0) % 180 else (w, h)
    except Exception:  # pragma: no cover - malformed box
        return (0.0, 0.0)


def _char_widths(fd) -> dict | None:
    """Read glyph widths where supported, with an average width as a fallback."""
    if fd is None:
        return None
    try:
        try:
            from pypdf.generic._font import Font
        except ImportError:
            from pypdf._font import Font
        return Font.from_font_resource(fd).character_widths or None
    except Exception:
        return None


def _glyph_boxes(page_text: str, frags: list, page_no: int, pg) -> list:
    """One box per character of `page_text`: (page, x0, top, x1, bottom) in points with the origin at the page's
    top-left corner, as a PDF viewer draws it. Positions come from pypdf's text-show callbacks: the fragment's
    origin plus glyph advances. Approximate (no kerning, char/word spacing), which is fine for highlighting.
    Returns all-None when the fragments do not reproduce the page text or the page is rotated/skewed."""
    none = [None] * len(page_text)
    if "".join(f[0] for f in frags) != page_text or int(pg.get("/Rotate", 0) or 0) % 360:
        return none
    try:
        box = pg.mediabox
        left, bottom, height = float(box.left), float(box.bottom), float(box.height)
    except Exception:  # pragma: no cover
        return none
    out: list = []
    widths_by_font = {}  # font resources stay alive in frags for this page
    for t, cm, tm, fd, fs in frags:
        if not t:
            continue
        # Text space -> user space: tm x cm (PDF matrices are row vectors [a b c d e f]).
        a, b, c, d, e, f = tm
        A, B, C, D, E, F = cm
        ma, mb, mc, md = a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D
        x, y = e * A + f * C + E, e * B + f * D + F
        if abs(mb) > 1e-6 or abs(mc) > 1e-6 or ma <= 0:
            out.extend([None] * len(t))
            continue
        size = float(fs or 0) or 10.0
        key = id(fd)
        if key not in widths_by_font:
            widths_by_font[key] = _char_widths(fd)
        widths = widths_by_font[key]
        top = height - (y - bottom + 0.8 * size * md)
        bot = height - (y - bottom - 0.2 * size * md)
        for ch in t:
            if ch in "\n\r":
                out.append(None)
                continue
            adv = (widths.get(ch, 500) if widths else 500) / 1000 * size * ma
            out.append((page_no, round(x - left, 2), round(top, 2), round(x - left + adv, 2), round(bot, 2)))
            x += adv
    return out if len(out) == len(page_text) else none


def _para_text(para: list[list]) -> str:
    return "".join(t + (g if k < len(para) - 1 else "") for k, (t, _, _, g) in enumerate(para))


def _continues(prev: str, nxt: str, width: int) -> bool:
    """Is `nxt` the wrapped continuation of the paragraph `prev`?"""
    if prev.endswith((".", "!", "?", ":", ";")):
        return False
    kind = classify(nxt)
    if starts_new_unit(nxt) or (kind[0] == "heading" and kind[1] is not None) or CAPTION.match(prev):
        return False
    if ROW_LABEL.match(prev) and LIST_MARKER.match(nxt):
        return False
    if nxt[:1].islower():
        return True
    # A short line that does not end a sentence, followed by a capitalised line, is a title, not a wrap.
    return len(prev) >= 0.6 * width
