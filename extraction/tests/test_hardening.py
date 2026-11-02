"""Week 6 hardening: tables, nested clauses, page breaks, running headers/footers, figures, hyphenation.

Fixtures: tests/fixtures/messy (regenerate with scripts/make_fixtures.py; committed, not rebuilt here).
"""
import json
import re
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from specflow_extract import extract_bytes, extract_file  # noqa: E402

MESSY = ROOT / "tests" / "fixtures" / "messy"
SCHEMA = Draft202012Validator(json.loads((ROOT / "schemas/requirement.schema.json").read_text(encoding="utf-8")))


def run(text: str, name: str = "spec.txt"):
    return extract_bytes(text.encode("utf-8"), name)


def norm(res):
    return [r["normalized_text"] for r in res.records]


def check(res):
    ids = [r["requirement_id"] for r in res.records]
    assert len(ids) == len(set(ids))
    for r in res.records:
        assert list(SCHEMA.iter_errors(r)) == [], r
        assert res.document_text[r["char_start"]:r["char_end"]] == r["source_text"]
        assert r["text"] == (r["source_text"] if r["split"] is None else r["normalized_text"])
        assert re.search(r"\b(shall|must|should)\b", r["text"], re.I)
        if r["page"] is not None:
            assert r["page"] <= r["page_end"]


@pytest.mark.parametrize("name", sorted(p.name for p in MESSY.iterdir()))
def test_every_messy_fixture_extracts_with_valid_offsets(name):
    check(extract_file(MESSY / name))


# --------------------------------------------------------------------------- tables
TABLE_REQS = ["The controller shall support OSDP v2 readers.", "The controller shall obtain its address by DHCP.",
              "It should fall back to a static address.", "Reader cables must not exceed 100 m."]


@pytest.mark.parametrize("name", ["tables.md", "tables.docx"])
def test_table_rows_become_requirements_labelled_with_their_id_cell(name):
    res = extract_file(MESSY / name)
    rows = [r for r in res.records if r["label"]]
    assert [r["normalized_text"] for r in rows] == TABLE_REQS
    assert [r["label"] for r in rows] == ["IF-01", "IF-02", "IF-02", "IF-03"]
    assert {r["section"] for r in rows} == {"4"}
    for r in rows:   # no neighbouring cell (priority column, next row) leaks into a requirement
        assert not re.search(r"\b(High|Medium|medium|Low|IF-0\d)\b", r["source_text"])


def test_docx_cell_without_final_period_is_not_merged_with_the_next_cell():
    res = extract_file(MESSY / "tables.docx")
    assert res.records[0]["source_text"] == "The controller shall support OSDP v2 readers"
    assert res.records[-1]["label"] is None     # body paragraph after the table


def test_pdf_table_rows_keep_their_label_and_wrapped_cell_text():
    res = extract_file(MESSY / "tables.pdf")
    assert [(r["label"], r["normalized_text"]) for r in res.records] == [
        ("IF-01", "The controller shall support OSDP v2 readers."),
        ("IF-02", "The controller shall obtain its address by DHCP and fall back to a static address."),
        ("IF-03", "Reader cables must not exceed 100 m.")]
    assert {r["section"] for r in res.records} == {"4"}    # the "ID Requirement Priority" row is not a heading


def test_row_label_needs_a_capitalised_statement():
    res = run("IEC-61508 compliance shall be demonstrated.\nSR-7 The pump shall stop.\n")
    assert [(r["label"], r["source_text"]) for r in res.records] == [
        (None, "IEC-61508 compliance shall be demonstrated."), ("SR-7", "The pump shall stop.")]


# --------------------------------------------------------------------------- nested clauses / indentation
def test_numbered_sub_clauses_keep_their_section_path():
    res = extract_file(MESSY / "nested_clauses.txt")
    got = [(r["section"], r["label"], r["normalized_text"]) for r in res.records]
    assert got == [
        ("3.1", "3.1.1", "The controller shall read badges within 200 ms."),
        ("3.1", "3.1.2 a)", "The controller shall reject a badge when: the badge is not in the allow-list."),
        ("3.1", "3.1.2 b)", "The controller shall reject a badge when: the badge has expired."),
        ("3.1", "3.1.2 c)", "The controller shall reject a badge when: the badge was reported lost."),
        ("3.1", "3.1.3 a)", "The controller shall log every rejected badge."),
        ("3.1", "3.1.3 b)", "The controller should flash the reader LED red."),
        ("3.2", "3.2.1", "The door shall relock within 5 s after it closes."),
        ("3.2", None, "The door must report its state: open."),
        ("3.2", None, "The door must report its state: closed."),
    ]
    # The clause number is a label, not part of the requirement text (or its id).
    assert all(not r["source_text"][0].isdigit() for r in res.records)


# --------------------------------------------------------------------------- page breaks + headers/footers
@pytest.mark.parametrize("name", ["pagebreaks.txt", "pagebreaks.pdf"])
def test_page_breaks_headers_and_footers(name):
    res = extract_file(MESSY / name)
    assert res.stats["pages"] == 3
    for r in res.records:
        assert "ACME" not in r["source_text"] and "Page" not in r["source_text"]
    assert "ACME" not in res.document_text and "of 3" not in res.document_text
    by_text = {r["normalized_text"]: r for r in res.records}
    spanning = by_text["The controller shall keep the last 1000 events in non-volatile memory."]
    assert (spanning["page"], spanning["page_end"]) == (1, 2)
    capital = by_text["On a tamper alarm the controller shall notify the Security desk within 2 seconds."]
    assert (capital["page"], capital["page_end"], capital["section"]) == (2, 3, "2")
    assert by_text["The controller shall timestamp each event."]["page"] == 2
    assert "The controller should report the battery level every 10 minutes to the server." in by_text
    assert "The controller shall verify every requirement of the door-release relay at start-up." in by_text
    assert any("removed 6" in w for w in res.warnings)


@pytest.mark.parametrize("name", ["pagebreaks.txt", "pagebreaks.pdf"])
def test_offsets_map_back_to_the_raw_text(name):
    res = extract_file(MESSY / name)
    raw = res.document.raw_text
    assert raw is not None and "ACME" in raw
    for r in res.records:
        a, b = res.raw_span(r["char_start"], r["char_end"])
        piece = raw[a:b]
        first, last = r["source_text"].split()[0], r["source_text"].split()[-1]
        assert piece.startswith(first) and piece.endswith(last), (piece, r["source_text"])


def test_txt_without_running_headers_keeps_raw_offsets_and_joins_across_form_feed():
    doc = "1 Power\nThe controller shall keep the last 1000 events in non-volatile\n\f\nmemory.\nThe fan shall run.\n"
    res = run(doc)
    assert res.document_text == doc and res.document.raw_text is None
    r = res.records[0]
    assert r["normalized_text"] == "The controller shall keep the last 1000 events in non-volatile memory."
    assert (r["page"], r["page_end"]) == (1, 2) and res.records[1]["page"] == 2
    assert doc[r["char_start"]:r["char_end"]] == r["source_text"]


# --------------------------------------------------------------------------- figures / images
def test_docx_images_skipped_captions_not_requirements_headers_not_body():
    res = extract_file(MESSY / "figures.docx")
    assert norm(res) == ["The controller shall be mounted inside the secured area.", "The enclosure must be rated IP65."]
    assert res.stats["captions_skipped"] == 2
    assert "destroyed" not in res.document_text          # Word header/footer text is not body text
    assert any("image" in w for w in res.warnings)


def test_pdf_image_only_page_and_caption():
    res = extract_file(MESSY / "figures.pdf")
    assert [(r["page"], r["normalized_text"]) for r in res.records] == [
        (1, "The controller shall be mounted inside the secured area."), (3, "The enclosure must be rated IP65.")]
    assert res.stats["captions_skipped"] == 1 and res.stats["pages"] == 3
    assert any("page(s) 2" in w for w in res.warnings)


def test_caption_lines_in_text_are_not_headings_or_requirements():
    res = run("2 Doors\nFigure 4 - Door states\nThe door shall close.\nTable 2: Each door shall have a sensor.\n")
    assert [(r["section"], r["normalized_text"]) for r in res.records] == [("2", "The door shall close.")]
    assert res.stats["captions_skipped"] == 1


# --------------------------------------------------------------------------- hyphenation / sentence ends
def test_line_break_hyphenation_is_undone_in_normalized_text_and_ids():
    res = extract_file(MESSY / "hyphenation.txt")
    assert norm(res) == ["The controller shall verify every requirement before start-up.",
                         "The door-release relay shall be tested weekly by the operator."]
    assert res.records[0]["source_text"].count("require-\nment") == 1     # verbatim slice is untouched
    same = run("1 General\nThe controller shall verify every requirement before start-up.\n", "hyphenation.txt")
    assert same.records[0]["requirement_id"] == res.records[0]["requirement_id"]


def test_initials_do_not_end_sentences_but_lower_case_units_do():
    res = run("The report shall be signed by J. Smith. Cables must not exceed 100 m. Low voltage shall be used.\n")
    assert [r["source_text"] for r in res.records] == [
        "The report shall be signed by J. Smith.", "Cables must not exceed 100 m.", "Low voltage shall be used."]
