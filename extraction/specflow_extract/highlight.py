"""Source highlighting: where each requirement is in the original document (Week 8, for the UI).

Every record gets `highlight`: one entry per page the requirement touches (one entry with page null for a
document without pages):

    {"page": 2, "char_start": 812, "char_end": 840,          # slice of document_text (code points)
     "page_char_start": 17, "page_char_end": 45,             # same slice, relative to that page's text
     "boxes": [[72.0, 101.6, 318.4, 111.6], ...]}            # PDF only: one rectangle per line, else null

Boxes are [x0, top, x1, bottom] in PDF points with the origin at the page's top-left corner (the way PDF.js and
image renderers draw), so a viewer scales them by rendered_width / pages[i].width. The envelope's `pages` lists,
per page, its slice of document_text and its size.

Joining all highlight slices gives source_text back exactly (a run-on sentence is cut at the page start).
"""
from __future__ import annotations

import bisect

from .readers import Document

_LINE_TOLERANCE = 0.5   # points: glyphs whose tops differ by less are on the same line


def page_map(doc: Document, text_len: int) -> list[dict]:
    """[{page, char_start, char_end, width, height}] - page slices of document_text. Empty without pages."""
    if not doc.has_pages or not doc.pages:
        return []
    starts = [0] + list(doc.page_starts)
    out = []
    for i in range(doc.pages):
        s = starts[i] if i < len(starts) else text_len
        e = starts[i + 1] if i + 1 < len(starts) else text_len
        w, h = doc.page_sizes[i] if i < len(doc.page_sizes) else (None, None)
        out.append({"page": i + 1, "char_start": s, "char_end": e, "width": w, "height": h})
    return out


def highlight_spans(doc: Document, pages: list[dict], start: int, end: int) -> list[dict]:
    if not pages:
        return [{"page": None, "char_start": start, "char_end": end, "page_char_start": None,
                 "page_char_end": None, "boxes": None}]
    spans = []
    for p in pages:
        s, e = max(start, p["char_start"]), min(end, p["char_end"])
        if s >= e:
            continue
        spans.append({"page": p["page"], "char_start": s, "char_end": e,
                      "page_char_start": s - p["char_start"], "page_char_end": e - p["char_start"],
                      "boxes": _boxes(doc, s, e)})
    return spans or [{"page": doc.page_at(start), "char_start": start, "char_end": end,
                      "page_char_start": None, "page_char_end": None, "boxes": None}]


def _boxes(doc: Document, start: int, end: int) -> list[list[float]] | None:
    """Glyph boxes of document_text[start:end], merged into one rectangle per printed line."""
    if doc.glyphs is None:
        return None
    lines: list[list[float]] = []
    segs = doc.segments or [(0, 0, len(doc.glyphs))]
    first = max(bisect.bisect_right([sg[0] for sg in segs], start) - 1, 0)
    for seg_start, raw, length in segs[first:]:
        if seg_start >= end:
            break
        s, e = max(start, seg_start), min(end, seg_start + length)
        for off in range(s, e):
            g = doc.glyphs[raw + off - seg_start] if raw + off - seg_start < len(doc.glyphs) else None
            if g is None:
                continue
            _, x0, top, x1, bottom = g
            cur = lines[-1] if lines else None
            if cur and abs(cur[1] - top) < _LINE_TOLERANCE and x0 >= cur[0] - _LINE_TOLERANCE:
                cur[2] = max(cur[2], x1)
            else:
                lines.append([x0, top, x1, bottom])
    for ln in lines:
        ln[:] = [round(v, 1) for v in ln]
    return lines or None
