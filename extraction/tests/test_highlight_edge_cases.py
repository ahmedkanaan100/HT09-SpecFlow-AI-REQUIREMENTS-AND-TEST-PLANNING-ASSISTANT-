"""Week 8: source highlighting (page + character offsets, PDF line boxes) and the new edge-case fixtures."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from specflow_extract import extract_bytes, extract_file  # noqa: E402
from specflow_extract.cli import main as cli_main  # noqa: E402
from test_extraction import check_invariants  # noqa: E402

EDGE = ROOT / "tests" / "fixtures" / "edge"
MESSY = ROOT / "tests" / "fixtures" / "messy"
SAMPLES = ROOT / "samples"


def boxes(res):
    return [[h["boxes"] for h in r["highlight"]] for r in res.records]


# ----------------------------------------------------------------------------------------------- highlight shape
@pytest.mark.parametrize("path", sorted(EDGE.iterdir()) + sorted(MESSY.iterdir()) + [
    SAMPLES / "door_controller_spec_v1.pdf", SAMPLES / "door_controller_spec_v1.docx", SAMPLES / "door_controller_spec_v1.txt"],
    ids=lambda p: p.name)
def test_highlight_invariants_on_every_fixture(path):
    check_invariants(extract_file(path))       # spans rebuild source_text; page-relative offsets agree; schema-valid


def test_page_map_tiles_the_document_text():
    res = extract_file(SAMPLES / "door_controller_spec_v1.pdf")
    assert [p["page"] for p in res.pages] == [1, 2]
    assert res.pages[0]["char_start"] == 0 and res.pages[-1]["char_end"] == len(res.document_text)
    assert all(a["char_end"] == b["char_start"] for a, b in zip(res.pages, res.pages[1:]))
    assert (res.pages[0]["width"], res.pages[0]["height"]) == (612.0, 842.0)


def test_pdf_boxes_sit_on_the_printed_line():
    res = extract_file(EDGE / "geometry_plain.pdf")
    # Body text is 10 pt Helvetica at x=72, baseline y=744 (from the top: 842-744=98): box 90..100.
    first = res.records[0]["highlight"][0]["boxes"]
    assert len(first) == 1
    x0, top, x1, bottom = first[0]
    assert (x0, top, bottom) == (72.0, 90.0, 100.0)
    assert 250 < x1 < 262              # "The controller shall log every badge read." is ~184 pt wide at 10 pt


def test_split_pieces_on_one_line_get_separate_boxes():
    res = extract_file(EDGE / "geometry_plain.pdf")
    a, b = res.records[1]["highlight"][0]["boxes"][0], res.records[2]["highlight"][0]["boxes"][0]
    assert a[1] == b[1] and a[2] < b[0]  # same line, second piece starts after the first ends ("and" between)


@pytest.mark.parametrize("variant", ["geometry_offset_mediabox.pdf", "geometry_scaled.pdf"])
def test_pdf_geometry_variants_give_the_same_boxes(variant):
    assert boxes(extract_file(EDGE / variant)) == boxes(extract_file(EDGE / "geometry_plain.pdf"))


def test_rotated_pdf_page_has_text_but_no_boxes():
    res = extract_file(EDGE / "geometry_rotated.pdf")
    assert len(res.records) == 3
    assert all(b == [None] for b in boxes(res))
    assert (res.pages[0]["width"], res.pages[0]["height"]) == (842.0, 612.0)   # as displayed


def test_requirement_across_a_page_break_has_one_span_per_page():
    res = extract_file(MESSY / "pagebreaks.pdf")
    runon = next(r for r in res.records if r["source_text"].startswith("The controller shall keep the last 1000"))
    hl = runon["highlight"]
    assert [h["page"] for h in hl] == [1, 2] and runon["page"] == 1 and runon["page_end"] == 2
    assert hl[1]["page_char_start"] == 0 and res.document_text[hl[1]["char_start"]:hl[1]["char_end"]] == "memory"
    assert all(h["boxes"] for h in hl)
    assert hl[1]["boxes"][0][1] < 100    # top of page 2, below the (removed) running header


def test_txt_without_pages_and_docx_have_offsets_but_no_boxes():
    txt = extract_file(SAMPLES / "door_controller_spec_v1.txt")
    assert txt.pages == [] and all(r["highlight"] == [{"page": None, "char_start": r["char_start"], "char_end": r["char_end"],
                                                       "page_char_start": None, "page_char_end": None, "boxes": None}]
                                   for r in txt.records)
    docx = extract_file(SAMPLES / "door_controller_spec_v1.docx")
    assert all(h["boxes"] is None for r in docx.records for h in r["highlight"])


def test_form_feed_txt_has_page_relative_offsets():
    res = extract_file(MESSY / "pagebreaks.txt")
    multi = [r for r in res.records if len(r["highlight"]) > 1]
    assert multi and all(h["page_char_start"] is not None for r in multi for h in r["highlight"])


def test_cli_include_text_carries_everything_the_ui_needs(tmp_path, capsys):
    out = tmp_path / "o.json"
    assert cli_main([str(SAMPLES / "door_controller_spec_v1.pdf"), "-o", str(out), "--include-text"]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema_version"] == "1.1.0" and data["document_length"] == len(data["document_text"])
    for r in data["requirements"]:
        h = r["highlight"][0]
        page = data["pages"][h["page"] - 1]
        assert data["document_text"][page["char_start"]:page["char_end"]][h["page_char_start"]:h["page_char_end"]] \
            == r["source_text"][:h["char_end"] - h["char_start"]]


# ----------------------------------------------------------------------------------------------- text edge cases
def test_questions_are_not_requirements():
    res = extract_file(EDGE / "questions.txt")
    assert [r["source_text"] for r in res.records] == [
        "The controller shall log every badge read.",
        "The controller shall not store PINs in plain text.",
        'The system shall ask the operator "Continue?" before a factory reset.',   # a quoted ? does not end it
    ]
    assert res.stats["informative_skipped"] == 3


def test_unicode_offsets_are_code_points():
    res = extract_file(EDGE / "unicode.txt")
    raw = (EDGE / "unicode.txt").read_text(encoding="utf-8")
    first = res.records[0]
    assert raw[first["char_start"]:first["char_end"]] == first["source_text"]
    # In JavaScript, index with Array.from(text) (code points): UTF-16 offsets are 2 higher after the two
    # astral characters. The UI must not slice a JS string with these offsets directly.
    later = res.records[1]
    utf16_start = len(raw[:later["char_start"]].encode("utf-16-le")) // 2
    assert utf16_start == later["char_start"] + 2
    assert len(res.records) == 5            # no-break space, tab, all caps, missing final period all handled


def test_compatibility_characters_do_not_change_ids():
    def rid(text):
        return extract_bytes(f"1 Display\n{text}\n".encode(), "d.txt").records[0]["requirement_id"]
    assert rid("The display shall ﬁlter repeated alarms.") == rid("The display shall filter repeated alarms.")
    assert rid("The display shall\tshow the door state.") == rid("The display shall show the door state.")
    assert rid("THE DISPLAY SHALL SHOW THE BATTERY LEVEL.") == rid("The display shall show the battery level.")


def test_bom_is_not_counted_in_offsets():
    plain, bom = extract_file(EDGE / "unicode.txt"), extract_file(EDGE / "unicode_bom.txt")
    # Offsets index the decoded text without the BOM - what the browser's TextDecoder gives by default.
    assert [(r["char_start"], r["char_end"]) for r in plain.records] == [(r["char_start"], r["char_end"]) for r in bom.records]
    assert not bom.document_text.startswith("﻿")


def test_crlf_offsets_point_into_the_file():
    raw = (EDGE / "crlf.txt").read_bytes().decode("utf-8")
    res = extract_file(EDGE / "crlf.txt")
    assert len(res.records) == 2
    assert all(raw[r["char_start"]:r["char_end"]] == r["source_text"] for r in res.records)
    assert res.records[0]["text"] == "The controller must resume within 60 s\r\nafter a power loss."
    assert res.records[0]["normalized_text"] == "The controller must resume within 60 s after a power loss."
