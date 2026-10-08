#!/usr/bin/env python3
"""Generate the sample specification in three formats (samples/door_controller_spec_v1.{txt,docx,pdf}).

The same content in every format, so tests can check that all three readers find the same requirements.
The PDF is written by hand (no reportlab needed): wrapped lines, a running header and footer, two pages.
"""
from __future__ import annotations

import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "samples"
NAME = "door_controller_spec_v1"

TITLE = "Door Controller Software Requirements Specification"
# (kind, text): kind = h1 | h2 | p | li
CONTENT = [
    ("h1", "1 Introduction"),
    ("p", "This document specifies the door controller used in the building access system. "
          "Requirements use shall for mandatory behaviour and should for recommended behaviour."),
    ("h1", "2 Functional Requirements"),
    ("h2", "2.1 Access Control"),
    ("p", "The access controller shall energize the door-release relay within 500 ms of receiving a valid badge read event."),
    ("p", "The access controller shall log every badge read and shall reject badges that are not in the allow-list."),
    ("p", "The gateway shall forward events to the server, and the server must acknowledge them within 2 seconds."),
    ("p", "Note: the controller should be tested with the reference badge set."),
    ("h2", "2.2 Alarms"),
    ("p", "The system shall support the following alarm sources:"),
    ("li", "door forced open"),
    ("li", "door held open longer than 30 seconds"),
    ("li", "tamper switch on the reader housing"),
    ("p", "On an alarm the system shall: (a) sound the local buzzer; (b) notify the security desk; and "
          "(c) record the event with a timestamp."),
    ("p", "The dashboard should display active alarms, e.g. door forced open, in red."),
    ("h1", "3 Non-Functional Requirements"),
    ("p", "The system shall encrypt all badge data in transit using TLS 1.2 or later."),
    ("p", "The dashboard shall load quickly."),
    ("p", "The controller must resume normal operation within 60 s after a power loss. "
          "It should keep the last 1000 events in non-volatile memory."),
]


def as_text() -> str:
    lines = [TITLE, ""]
    for kind, text in CONTENT:
        if kind.startswith("h"):
            lines += ["", text]
        elif kind == "li":
            lines.append(f"- {text}")
        else:
            lines.append(text)
    return "\n".join(lines) + "\n"


def make_docx(path: Path) -> None:
    import docx

    d = docx.Document()
    d.add_heading(TITLE, level=0)
    for kind, text in CONTENT:
        if kind == "h1":
            d.add_heading(text, level=1)
        elif kind == "h2":
            d.add_heading(text, level=2)
        elif kind == "li":
            d.add_paragraph(text, style="List Bullet")
        else:
            d.add_paragraph(text)
    # Requirements in a table are common in real specs.
    d.add_heading("4 Interface Requirements", level=1)
    t = d.add_table(rows=3, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Interface", "Requirement"
    t.cell(1, 0).text, t.cell(1, 1).text = "Reader bus", "The controller shall support OSDP v2 readers."
    t.cell(2, 0).text, t.cell(2, 1).text = "Network", "The controller shall obtain its address by DHCP."
    d.save(path)


# --------------------------------------------------------------------------- minimal PDF writer
def _pdf_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path: Path) -> None:
    lines: list[tuple[str, int]] = [(TITLE, 14), ("", 10)]
    for kind, text in CONTENT:
        if kind.startswith("h"):
            lines += [("", 10), (text, 12)]
        elif kind == "li":
            lines += [(w, 10) for w in textwrap.wrap(f"- {text}", 80)]
        else:
            lines += [(w, 10) for w in textwrap.wrap(text, 80)]
    per_page = 22
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)]
    objs: list[bytes] = []
    page_ids = []
    font_id = 3
    objs.append(b"")  # 1 catalog (filled later)
    objs.append(b"")  # 2 pages
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    for n, page in enumerate(pages, start=1):
        y = 760
        ops = [f"BT /F1 8 Tf 72 790 Td ({_pdf_escape('ACME Corp - Door Controller SRS')}) Tj ET"]
        for text, size in page:
            if text:
                ops.append(f"BT /F1 {size} Tf 72 {y} Td ({_pdf_escape(text)}) Tj ET")
            y -= size + 8
        ops.append(f"BT /F1 8 Tf 280 40 Td (Page {n} of {len(pages)}) Tj ET")
        stream = "\n".join(ops).encode("cp1252")
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents {content_id} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode())
        page_ids.append(len(objs))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in page_ids)}] /Count {len(page_ids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def main() -> int:
    OUT.mkdir(exist_ok=True)
    (OUT / f"{NAME}.txt").write_text(as_text(), encoding="utf-8", newline="\n")
    make_pdf(OUT / f"{NAME}.pdf")
    make_docx(OUT / f"{NAME}.docx")
    print(f"wrote {', '.join(str(OUT / f'{NAME}.{e}') for e in ('txt', 'pdf', 'docx'))}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
