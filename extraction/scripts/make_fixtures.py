#!/usr/bin/env python3
"""Generate the small synthetic fixtures used by the Week 6 hardening tests and the batch-ingestion demo.

    python scripts/make_fixtures.py        # writes tests/fixtures/messy/*, batch_bad/* and edge/*
    python scripts/make_fixtures.py --edge # only tests/fixtures/edge/* (Week 8)

messy/      one document per messy-layout case (tables, nested clauses, page breaks with running headers and
            footers, figures with captions, hyphenation), in the formats where the case occurs in practice.
edge/       Week 8 edge cases for segmentation, ids and source highlighting: questions, Unicode (ligatures,
            non-BMP characters, no-break spaces, BOM), CRLF line endings, and PDF page geometry (offset MediaBox,
            scaled text matrix, rotated page, a requirement split across pages).
batch_bad/  files that must fail (or be skipped) without stopping a batch: corrupt PDF, image-only PDF,
            truncated DOCX, legacy .doc, unsupported .rtf, empty .txt.
The fixtures are committed; tests read them and do not rebuild them.
"""
from __future__ import annotations

import io
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdfwriter import layout, write_pdf  # noqa: E402

MESSY = ROOT / "tests" / "fixtures" / "messy"
BAD = ROOT / "tests" / "fixtures" / "batch_bad"
EDGE = ROOT / "tests" / "fixtures" / "edge"


# --------------------------------------------------------------------------- tables
TABLES_MD = """\
# 4 Interface Requirements

| ID    | Requirement                                                                  | Priority |
|-------|------------------------------------------------------------------------------|----------|
| IF-01 | The controller shall support OSDP v2 readers                                 | High     |
| IF-02 | The controller shall obtain its address by DHCP. It should fall back to a static address. | Medium |
| IF-03 | Reader cables must not exceed 100 m.                                         | Low      |
| IF-04 | Reserved                                                                     | -        |
"""


def tables_docx(path: Path) -> None:
    import docx
    d = docx.Document()
    d.add_heading("4 Interface Requirements", level=1)
    t = d.add_table(rows=5, cols=3)
    rows = [("ID", "Requirement", "Priority"),
            ("IF-01", "The controller shall support OSDP v2 readers", "High"),   # no final period: must not merge
            ("IF-02", None, "medium"),                                            # two paragraphs in one cell
            ("IF-03", "Reader cables must not exceed 100 m.", "Low"),
            ("IF-04", "Reserved", "-")]
    for r, (a, b, c) in enumerate(rows):
        t.cell(r, 0).text, t.cell(r, 2).text = a, c
        if b is None:
            t.cell(r, 1).text = "The controller shall obtain its address by DHCP."
            t.cell(r, 1).add_paragraph("It should fall back to a static address.")
        else:
            t.cell(r, 1).text = b
    d.add_paragraph("The controller shall report interface faults to the server.")
    d.save(path)


def tables_pdf(path: Path) -> None:
    rows = ["4 Interface Requirements", "",
            [(72, "ID"), (140, "Requirement"), (470, "Priority")],
            [(72, "IF-01"), (140, "The controller shall support OSDP v2 readers."), (470, "High")],
            [(72, "IF-02"), (140, "The controller shall obtain its address by DHCP and")],
            [(140, "fall back to a static address."), (470, "Medium")],
            [(72, "IF-03"), (140, "Reader cables must not exceed 100 m."), (470, "Low")]]
    write_pdf(path, [layout(rows)])


# --------------------------------------------------------------------------- nested clauses / indentation
NESTED_TXT = """\
3 Access Control
3.1 Badges
3.1.1 The controller shall read badges within 200 ms.
3.1.2 The controller shall reject a badge when:
    a) the badge is not in the allow-list;
    b) the badge has expired; or
    c) the badge was reported lost.
3.1.3 a) The controller shall log every rejected badge.
      b) The controller should flash the reader LED red.
3.2 Doors
\t3.2.1   The door shall relock within 5 s
\t        after it closes.
  - The door must report its state:
        * open
        * closed
"""


# --------------------------------------------------------------------------- page breaks + running headers/footers
HEADER, FOOTER = "ACME Corp - Door Controller SRS - CONFIDENTIAL", "Page {n} of 3"
PAGES_TXT = [
    ["Door Controller Requirements", "", "1 Power",
     "The controller must resume normal operation within 60 s after a",
     "power loss.",
     "The controller shall keep the last 1000 events in non-volatile"],
    ["memory and shall timestamp each event.",
     "The controller should report the battery level every 10 min-",
     "utes to the server.", "", "2 Alarms",
     "On a tamper alarm the controller shall notify the"],
    ["Security desk within 2 seconds.",
     "The controller shall verify every require-",
     "ment of the door-release relay at start-up."],
]


def pagebreak_txt() -> str:
    pages = []
    for n, lines in enumerate(PAGES_TXT, start=1):
        pages.append("\n".join([HEADER, ""] + lines + ["", " " * 30 + FOOTER.format(n=n)]) + "\n")
    return "\f".join(pages)


def pagebreak_pdf(path: Path) -> None:
    pages = [layout(lines, header=HEADER, footer=FOOTER.format(n=n)) for n, lines in enumerate(PAGES_TXT, start=1)]
    write_pdf(path, pages)


# --------------------------------------------------------------------------- figures and captions
def _png(w: int = 4, h: int = 4) -> bytes:
    raw = b"".join(b"\x00" + bytes((x * 60) % 256 for x in range(w)) for _ in range(h))
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def figures_docx(path: Path) -> None:
    import docx
    from docx.shared import Inches
    d = docx.Document()
    sec = d.sections[0]
    sec.header.paragraphs[0].text = "ACME Corp - all printed copies shall be destroyed after use"
    sec.footer.paragraphs[0].text = "Page 1"
    d.add_heading("5 Mounting", level=1)
    d.add_paragraph("The controller shall be mounted inside the secured area.")
    d.add_picture(io.BytesIO(_png()), width=Inches(1))
    d.add_paragraph("Figure 1: The controller shall be mounted at 1.2 m height.", style="Caption")
    d.add_paragraph("Fig. 2 - Wiring diagram; cables must be shielded.")
    d.add_paragraph("The enclosure must be rated IP65.")
    d.save(path)


def figures_pdf(path: Path) -> None:
    p1 = layout(["5 Mounting", "The controller shall be mounted inside the secured area.", "", "", "", "", "", "",
                 "Figure 1: The controller shall be mounted at 1.2 m height"])
    p2 = layout([])                       # an image-only page
    p3 = layout(["The enclosure must be rated IP65."])
    write_pdf(path, [p1, p2, p3], images={0: (72, 600, 80, 60), 1: (72, 400, 300, 300)})


# --------------------------------------------------------------------------- hyphenation (plain text)
HYPHEN_TXT = """\
1 General
The controller shall verify every require-
ment before start-up.
The door-release relay shall be tested week-
ly by the operator.
"""


# --------------------------------------------------------------------------- bad files for the batch demo
def bad_files() -> None:
    BAD.mkdir(parents=True, exist_ok=True)
    (BAD / "corrupt.pdf").write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog >> garbage without xref")
    write_pdf(BAD / "scanned_image_only.pdf", [layout([])], images={0: (72, 200, 400, 500)})
    buf = io.BytesIO()
    import docx
    d = docx.Document()
    d.add_paragraph("The system shall log in.")
    d.save(buf)
    (BAD / "truncated.docx").write_bytes(buf.getvalue()[:900])
    (BAD / "legacy.doc").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
    (BAD / "notes.rtf").write_bytes(b"{\\rtf1 The system shall log.}")
    (BAD / "empty.txt").write_bytes(b"")
    (BAD / "ok_spec.txt").write_text("1 Logging\nThe system shall keep audit logs for 30 days.\n", encoding="utf-8")


# --------------------------------------------------------------------------- Week 8 edge cases
QUESTIONS_TXT = """\
1 Open Issues
Should the controller log failed reads? Must the log be encrypted?
Shall we support PIN entry in release 2?
2 Logging
The controller shall log every badge read.
The controller shall not store PINs in plain text.
The system shall ask the operator "Continue?" before a factory reset.
"""

# Ligature (U+FB01), mathematical italic x and an emoji (outside the BMP: 2 UTF-16 units each), no-break space,
# tab, all caps, no final punctuation on the last line.
UNICODE_TXT = """\
1 Display
The \U0001d465-axis view \U0001F6AA shall refresh every 2 s.
The display shall \ufb01lter repeated alarms.
The display\u00a0shall\tshow the door state.
THE DISPLAY SHALL SHOW THE BATTERY LEVEL.
The display must dim after 60 s of inactivity"""

CRLF_TXT = "1 Power\r\nThe controller must resume within 60 s\r\nafter a power loss.\r\nThe controller shall keep its clock for 72 h.\r\n"

GEOMETRY_ROWS = ["1 Scope", "The controller shall log every badge read.",
                 "The controller shall reject unknown badges and shall alert the guard desk within 2 seconds."]


def edge_cases() -> None:
    EDGE.mkdir(parents=True, exist_ok=True)
    (EDGE / "questions.txt").write_text(QUESTIONS_TXT, encoding="utf-8", newline="\n")
    (EDGE / "unicode.txt").write_text(UNICODE_TXT, encoding="utf-8", newline="\n")
    (EDGE / "unicode_bom.txt").write_bytes(UNICODE_TXT.encode("utf-8-sig"))
    (EDGE / "crlf.txt").write_bytes(CRLF_TXT.encode("utf-8"))
    rows = layout(GEOMETRY_ROWS)
    write_pdf(EDGE / "geometry_plain.pdf", [rows])
    # Same page drawn three other ways; a correct reader gives identical boxes (rotated: no boxes, text only).
    write_pdf(EDGE / "geometry_offset_mediabox.pdf", [[(x + 100, y + 100, sz, t) for x, y, sz, t in rows]],
              mediabox={0: (100, 100, 712, 942)})
    write_pdf(EDGE / "geometry_scaled.pdf", [[(x / 2, y / 2, sz / 2, t) for x, y, sz, t in rows]],
              matrix={0: (2, 0, 0, 2, 0, 0)})
    write_pdf(EDGE / "geometry_rotated.pdf", [rows], rotate={0: 90})


def main() -> int:
    edge_cases()
    if "--edge" in sys.argv[1:]:
        print(f"wrote {EDGE}", file=sys.stderr)
        return 0
    MESSY.mkdir(parents=True, exist_ok=True)
    (MESSY / "tables.md").write_text(TABLES_MD, encoding="utf-8", newline="\n")
    tables_docx(MESSY / "tables.docx")
    tables_pdf(MESSY / "tables.pdf")
    (MESSY / "nested_clauses.txt").write_text(NESTED_TXT, encoding="utf-8", newline="\n")
    (MESSY / "pagebreaks.txt").write_text(pagebreak_txt(), encoding="utf-8", newline="\n")
    pagebreak_pdf(MESSY / "pagebreaks.pdf")
    figures_docx(MESSY / "figures.docx")
    figures_pdf(MESSY / "figures.pdf")
    (MESSY / "hyphenation.txt").write_text(HYPHEN_TXT, encoding="utf-8", newline="\n")
    bad_files()
    print(f"wrote {MESSY} and {BAD}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
