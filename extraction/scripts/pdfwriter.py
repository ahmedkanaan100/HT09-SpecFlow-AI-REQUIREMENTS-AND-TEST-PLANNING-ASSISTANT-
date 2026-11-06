"""A tiny PDF writer for samples and test fixtures (no reportlab): positioned text runs and optional images.

    write_pdf(path, [page_runs, ...], images={page_index: (x, y, w, h)})
    page_runs = layout(["a line", [(72, "SR-01"), (140, "cell text")], ""], header=..., footer=...)
"""
from __future__ import annotations

import zlib
from pathlib import Path

Run = tuple[float, float, float, str]   # (x, y, font size, text)


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path: Path, pages: list[list[Run]], images: dict[int, tuple[float, float, float, float]] | None = None,
              mediabox: dict[int, tuple[float, float, float, float]] | None = None, rotate: dict[int, int] | None = None,
              matrix: dict[int, tuple[float, ...]] | None = None) -> None:
    """mediabox / rotate / matrix (a page-wide `cm`) per page index: geometry edge cases for highlight boxes."""
    images, mediabox, rotate, matrix = images or {}, mediabox or {}, rotate or {}, matrix or {}
    objs: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    img_id = None
    if images:
        data = zlib.compress(bytes((x * 31 + y * 17) % 256 for y in range(8) for x in range(8)))
        objs.append(b"<< /Type /XObject /Subtype /Image /Width 8 /Height 8 /ColorSpace /DeviceGray "
                    b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        img_id = len(objs)
    page_ids = []
    for n, runs in enumerate(pages):
        ops = [f"BT /F1 {size} Tf {x} {y} Td ({_esc(text)}) Tj ET" for x, y, size, text in runs]
        if n in matrix:
            ops = [f"q {' '.join(map(str, matrix[n]))} cm"] + ops + ["Q"]
        if n in images:
            x, y, w, h = images[n]
            ops.append(f"q {w} 0 0 {h} {x} {y} cm /Im1 Do Q")
        stream = "\n".join(ops).encode("cp1252")
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objs)
        xobj = f" /XObject << /Im1 {img_id} 0 R >>" if n in images else ""
        box = " ".join(map(str, mediabox.get(n, (0, 0, 612, 842))))
        rot = f" /Rotate {rotate[n]}" if n in rotate else ""
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [{box}]{rot} /Contents {content_id} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >>{xobj} >> >>".encode())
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
    Path(path).write_bytes(bytes(out))


def layout(rows: list, header: str | None = None, footer: str | None = None, size: float = 10,
           left: float = 72, top: float = 760) -> list[Run]:
    """One page. A row is a string (one line at `left`), a list of (x, text) cells on the same line, or '' (gap)."""
    runs: list[Run] = []
    if header:
        runs.append((left, 800, 8, header))
    y = top
    for row in rows:
        if isinstance(row, list):
            runs += [(x, y, size, t) for x, t in row]
        elif row:
            runs.append((left, y, size, row))
        y -= size + 6
    if footer:
        runs.append((280, 40, 8, footer))
    return runs
