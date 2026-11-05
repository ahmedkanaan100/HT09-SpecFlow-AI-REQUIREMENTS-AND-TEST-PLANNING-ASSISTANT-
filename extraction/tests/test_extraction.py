"""Extraction tests: detection, compound splitting, stable ids, offsets, and the three file formats."""
import io
import json
import re
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from specflow_extract import ExtractionError, extract_bytes, split_version  # noqa: E402
from specflow_extract.cli import main as cli_main  # noqa: E402

SCHEMA = Draft202012Validator(json.loads((ROOT / "schemas/requirement.schema.json").read_text(encoding="utf-8")))


def run(text: str, name: str = "spec.txt", **kw):
    return extract_bytes(text.encode("utf-8"), name, **kw)


def texts(res):
    """Verbatim source slices."""
    return [r["source_text"] for r in res.records]


def check_invariants(res):
    ids = [r["requirement_id"] for r in res.records]
    assert len(ids) == len(set(ids))
    for r in res.records:
        assert list(SCHEMA.iter_errors(r)) == [], r
        assert res.document_text[r["char_start"]:r["char_end"]] == r["source_text"]
        # Source highlighting: the per-page spans cover source_text exactly, in order.
        hl = r["highlight"]
        assert "".join(res.document_text[h["char_start"]:h["char_end"]] for h in hl) == r["source_text"]
        assert hl[0]["char_start"] == r["char_start"] and hl[-1]["char_end"] == r["char_end"]
        assert hl[0]["page"] == r["page"] and hl[-1]["page"] == r["page_end"]
        pages = {p["page"]: p for p in res.pages}
        for h in hl:
            if h["page_char_start"] is not None:
                p = pages[h["page"]]
                text = res.document_text[p["char_start"]:p["char_end"]]
                assert text[h["page_char_start"]:h["page_char_end"]] == res.document_text[h["char_start"]:h["char_end"]]
        assert r["text"] == (r["source_text"] if r["split"] is None else r["normalized_text"])
        # Every record must survive detection's pre-check (it skips text without a modal as a heading).
        assert re.search(r"\b(shall|must|should)\b", r["text"], re.I)


# --------------------------------------------------------------------------- detection
def test_detects_shall_must_should_and_skips_other_sentences():
    res = run("The system shall log errors. The fan is blue. Users must log in. The UI should be fast. It may rain.\n")
    assert texts(res) == ["The system shall log errors.", "Users must log in.", "The UI should be fast."]
    assert [r["modal"] for r in res.records] == ["shall", "must", "should"]
    check_invariants(res)


def test_notes_and_modal_mentions_are_not_requirements():
    res = run('Note: the operator should check the log.\nThis document uses "shall" for mandatory items.\n'
              "Requirements use shall for mandatory behaviour.\nThe system shall not drop events.\n")
    assert texts(res) == ["The system shall not drop events."]
    assert res.stats["informative_skipped"] == 3


def test_abbreviations_and_decimals_do_not_end_sentences():
    res = run("The UI shall show alarms, e.g. door forced, in red. The link shall use TLS 1.2 or later.\n")
    assert texts(res) == ["The UI shall show alarms, e.g. door forced, in red.", "The link shall use TLS 1.2 or later."]


def test_soft_wrapped_txt_lines_are_joined_without_changing_offsets():
    doc = "1 Scope\nThe controller shall resume operation\nwithin 60 s after a power loss.\n"
    res = run(doc)
    assert texts(res) == ["The controller shall resume operation\nwithin 60 s after a power loss."]
    assert res.records[0]["normalized_text"] == "The controller shall resume operation within 60 s after a power loss."
    check_invariants(res)


# --------------------------------------------------------------------------- compound splitting
def test_split_on_second_modal_with_subject_restored():
    res = run("The controller shall log every read and shall reject unknown badges.\n")
    assert texts(res) == ["The controller shall log every read", "shall reject unknown badges."]
    assert [r["normalized_text"] for r in res.records] == [
        "The controller shall log every read.", "The controller shall reject unknown badges."]
    s0, s1 = (r["split"] for r in res.records)
    assert s0["group"] == s1["group"] and (s0["index"], s1["index"], s0["count"]) == (1, 2, 2)
    assert s0["reason"] == "multiple_modals"
    check_invariants(res)


def test_split_with_new_subject_and_semicolon():
    res = run("The gateway shall forward events, and the server must acknowledge them; the UI should show them.\n")
    assert texts(res) == ["The gateway shall forward events", "the server must acknowledge them", "the UI should show them."]


def test_subordinate_modal_is_not_split():
    res = run("The system shall ensure that users who must reset a password receive an email.\n")
    assert len(res.records) == 1 and res.records[0]["split"] is None


def test_single_modal_with_object_list_is_not_split():
    res = run("The controller shall accept standard card formats, PIN codes, and so on.\n")
    assert len(res.records) == 1


def test_inline_enumeration_split():
    res = run("On an alarm the system shall: (a) sound the buzzer; (b) notify the desk; and (c) record the event.\n")
    assert texts(res) == ["sound the buzzer", "notify the desk", "record the event."]
    assert res.records[1]["normalized_text"] == "On an alarm the system shall notify the desk."
    assert {r["split"]["reason"] for r in res.records} == {"enumeration"}
    check_invariants(res)


def test_or_enumeration_is_kept_whole():
    res = run("The user shall authenticate by (a) badge; or (b) PIN.\n")
    assert len(res.records) == 1


def test_lead_in_with_list_items():
    res = run("2 Alarms\nThe system shall support the following sources:\n- door forced\n- tamper switch\n"
              "The system shall log alarms.\n")
    assert texts(res) == ["door forced", "tamper switch", "The system shall log alarms."]
    assert res.records[0]["normalized_text"] == "The system shall support the following sources: door forced."
    assert res.records[0]["split"]["reason"] == "list_items" and res.records[0]["split"]["count"] == 2
    assert res.stats["list_lead_ins"] == 1
    check_invariants(res)


def test_numbered_items_after_lead_in_are_items_not_headings():
    res = run("1 Alarms\nThe system shall raise these alarms:\n1. Door forced\n2. Door held\n")
    assert texts(res) == ["Door forced", "Door held"]
    assert {r["section"] for r in res.records} == {"1"}


# --------------------------------------------------------------------------- sections and ids
def test_sections_from_numbered_headings():
    res = run("Spec Title\n\n3 Logging\n3.2 Retention\nThe system shall keep logs for 30 days.\n")
    r = res.records[0]
    assert (r["section"], r["section_title"], r["page_section"], r["page"]) == ("3.2", "Retention", "3.2 Retention", None)


def test_ids_are_stable_across_versions_and_unrelated_edits():
    v1 = run("1 Logs\nThe system shall keep logs.\nThe system shall rotate logs.\n", "spec_v1.txt")
    v2 = run("1 Logs\nThe system shall rotate logs.\nThe system   shall keep logs\n\nThe system shall purge logs.\n",
             "spec_v2.txt")
    ids1 = {r["normalized_text"]: r["requirement_id"] for r in v1.records}
    ids2 = {r["normalized_text"]: r["requirement_id"] for r in v2.records}
    assert ids1["The system shall keep logs."] == ids2["The system shall keep logs."]
    assert ids1["The system shall rotate logs."] == ids2["The system shall rotate logs."]
    assert (v1.version, v2.version, v1.doc_id, v2.doc_id) == ("v1", "v2", "spec", "spec")


def test_id_changes_with_document_section_or_text():
    base = run("1 Logs\nThe system shall keep logs.\n").records[0]["requirement_id"]
    assert run("1 Logs\nThe system shall keep logs.\n", "other.txt").records[0]["requirement_id"] != base
    assert run("2 Logs\nThe system shall keep logs.\n").records[0]["requirement_id"] != base
    assert run("1 Logs\nThe system shall keep all logs.\n").records[0]["requirement_id"] != base
    assert run("1 Logs\nThe system shall keep logs.\n", doc_id="spec").records[0]["requirement_id"] == base


def test_duplicate_sentence_in_one_section_gets_suffix():
    res = run("1 A\nThe system shall log.\nThe system shall log.\n")
    a, b = (r["requirement_id"] for r in res.records)
    assert b == a + "-2"


def test_id_format_is_safe_for_detection():
    rid = run("The system shall log.\n").records[0]["requirement_id"]
    assert rid.startswith("REQ-") and len(rid) == 14 and rid[4:].isalnum()


@pytest.mark.parametrize("name,doc,ver", [
    ("Spec_v2.1.pdf", "spec", "v2.1"), ("spec-rev3.docx", "spec", "v3"), ("spec.txt", "spec", None),
    ("design v4.txt", "design", "v4"), ("v2.txt", "v2", None),
])
def test_split_version(name, doc, ver):
    assert split_version(name) == (doc, ver)


# --------------------------------------------------------------------------- formats
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="module")
def samples():
    # Committed files (regenerate with scripts/make_samples.py); not rebuilt here so tests leave git clean.
    return {ext: extract_bytes((SAMPLES / f"door_controller_spec_v1.{ext}").read_bytes(), f"door_controller_spec_v1.{ext}")
            for ext in ("txt", "pdf", "docx")}


def test_all_formats_find_the_same_requirements_with_the_same_ids(samples):
    by_fmt = {ext: [(r["requirement_id"], r["normalized_text"]) for r in res.records] for ext, res in samples.items()}
    assert len(by_fmt["txt"]) == 16
    assert by_fmt["pdf"] == by_fmt["txt"]
    assert by_fmt["docx"][:16] == by_fmt["txt"]            # docx also has a requirements table
    for res in samples.values():
        check_invariants(res)


def test_pdf_pages_and_header_footer_removed(samples):
    pdf = samples["pdf"]
    assert "ACME Corp" not in pdf.document_text and "Page 1 of 2" not in pdf.document_text
    assert {r["page"] for r in pdf.records} == {1, 2}
    assert pdf.records[0]["page_section"] == "p. 1, 2.1 Access Control"


def test_docx_table_requirements_keep_their_section(samples):
    rows = [r for r in samples["docx"].records if "OSDP" in r["text"] or "DHCP" in r["text"]]
    assert len(rows) == 2 and {r["section"] for r in rows} == {"4"}


def test_committed_sample_output_is_current():
    data = json.loads((SAMPLES / "door_controller_spec_v1.requirements.json").read_text(encoding="utf-8"))
    res = extract_bytes((SAMPLES / "door_controller_spec_v1.pdf").read_bytes(), "door_controller_spec_v1.pdf")
    assert data == res.to_dict(), "re-run: python -m specflow_extract samples/door_controller_spec_v1.pdf -o samples/door_controller_spec_v1.requirements.json"


def test_pdf_wrapped_lines_are_joined(tmp_path):
    from specflow_extract.readers import read_pdf
    import make_samples
    tmp = tmp_path / "wrap.pdf"
    old = make_samples.CONTENT
    make_samples.CONTENT = [("h1", "1 Power"), ("p", "The controller must resume normal operation within sixty seconds "
                                                    "after a power loss and must keep the last thousand events in memory.")]
    try:
        make_samples.make_pdf(tmp)
        doc = read_pdf(tmp.read_bytes())
    finally:
        make_samples.CONTENT = old
    assert "within sixty seconds after a power loss and must keep" in doc.text


@pytest.mark.parametrize("name,raw,msg", [
    ("spec.pdf", b"%PDF-1.7 garbage", "PDF"),
    ("spec.docx", b"not a zip", "docx"),
    ("spec.doc", b"\xd0\xcf\x11\xe0", ".doc"),
    ("spec.rtf", b"{\\rtf1}", "unsupported"),
])
def test_unreadable_files_raise_clear_errors(name, raw, msg):
    with pytest.raises(ExtractionError, match=msg):
        extract_bytes(raw, name)


def test_docx_in_memory():
    import docx
    d = docx.Document()
    d.add_heading("Security", level=1)
    d.add_paragraph("The system shall lock an account after 5 failed attempts.")
    buf = io.BytesIO()
    d.save(buf)
    res = extract_bytes(buf.getvalue(), "sec.docx")
    assert texts(res) == ["The system shall lock an account after 5 failed attempts."]
    assert res.records[0]["section_title"] == "Security"
    check_invariants(res)


def test_cli_writes_envelope_and_text(tmp_path):
    out, txt = tmp_path / "out.json", tmp_path / "doc.txt"
    src = tmp_path / "plant_v3.txt"
    src.write_text("1 Pumps\nThe pump shall stop within 2 s of an emergency stop.\n", encoding="utf-8")
    assert cli_main([str(src), "-o", str(out), "--text-out", str(txt)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == "v3" and data["doc_id"] == "plant" and len(data["requirements"]) == 1
    r = data["requirements"][0]
    assert txt.read_text(encoding="utf-8")[r["char_start"]:r["char_end"]] == r["source_text"] == r["text"]
    assert cli_main([str(tmp_path / "missing.pdf")]) == 2


# --------------------------------------------------------------------------- gold set (docs/gold_set.json)
GOLD_DIR = ROOT.parent / "docs"


@pytest.mark.skipif(not (GOLD_DIR / "gold_set.json").exists(), reason="gold set not present")
def test_gold_set_exact():
    from specflow_extract.evaluation import evaluate
    gold = json.loads((GOLD_DIR / "gold_set.json").read_text(encoding="utf-8"))
    res = extract_bytes((GOLD_DIR / gold["source_document"]).read_bytes(), gold["source_document"])
    rep = evaluate(res.records, gold)
    assert (rep["correct"], rep["false_positive"], rep["wrong_boundary"], rep["missed"]) == (gold["expected_count"], 0, 0, 0)
    by_gold = {d["gold_id"]: d["requirement_id"] for d in rep["details"] if d["outcome"] == "correct"}
    recs = {r["requirement_id"]: r for r in res.records}
    for g in gold["requirements"]:
        r = recs[by_gold[g["gold_id"]]]
        assert (r["char_start"], r["char_end"]) == (g["char_start"], g["char_end"])
        assert r["page_section"] == g["section"]
    assert (res.doc_id, res.version) == ("srs-gold-01", "v1.0")    # from the document header, not the file name
    check_invariants(res)


def test_version_metadata_heading_does_not_change_requirement_identity():
    first = extract_bytes(b"Document: SRS-01\nVersion: 1\n\nThe system shall respond quickly.\n", "srs_v1.txt")
    second = extract_bytes(b"Document: SRS-01\nVersion: 2\n\nThe system shall respond quickly.\n", "srs_v2.txt")
    assert first.records[0]["requirement_id"] == second.records[0]["requirement_id"]
    assert first.records[0]["doc_id"] == second.records[0]["doc_id"] == "srs-01"
    assert first.records[0]["version"] != second.records[0]["version"]
