"""Document -> requirement records (the input contract of Amyn Jiwani's detection module).

Record shape: schemas/requirement.schema.json. Required by detection: requirement_id, text. Always written:
source_doc, version, page_section, char_start, char_end. Extra fields (source_text, page, section,
section_title, modal, normalized_text, split) are passed through untouched by detection.

Offsets: document_text[char_start:char_end] == source_text, always. text == source_text unless the record is
part of a split compound requirement (split != null); then text is the self-contained statement with the
subject / lead-in restored, because a fragment like "door forced open" cannot be checked on its own.

Stable ids: REQ-<10 hex> = sha1(doc_id | section | normalized text). doc_id is the document's own id when its
first lines declare one ("Document: SRS-GOLD-01"), else the file name without its version suffix
("spec_v2.pdf" -> "spec"), so an unchanged requirement keeps its id in the next version of the document. Re-ordering requirements or editing other requirements does not change an id; editing the
requirement's own text, or moving it to another section, does.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import EXTRACTOR_VERSION, SCHEMA_VERSION
from .highlight import highlight_spans, page_map
from .layout import CAPTION, MODAL_RE, Block
from .readers import Document, read_document
from .segment import _ITEM_TAIL, Piece, first_modal, is_requirement, normalize, sentence_spans, split_compound

_VERSION_IN_NAME = re.compile(r"[\s_\-.]*(?:v|ver|version|rev)[\s_\-.]?(\d+(?:[._]\d+)*|[A-Z])$", re.I)


@dataclass
class ExtractionResult:
    source_doc: str
    doc_id: str
    version: str
    document_text: str
    document_sha256: str
    records: list[dict]
    stats: dict = field(default_factory=dict)
    pages: list[dict] = field(default_factory=list)   # page slices of document_text + page size (highlighting)
    warnings: list[str] = field(default_factory=list)
    document: Document | None = field(default=None, repr=False)   # blocks, page map, raw-offset map

    def raw_span(self, char_start: int, char_end: int) -> tuple[int, int]:
        """Offsets in document_text -> offsets in the raw text before cleanup (PDF text layer, or the .txt file
        when running headers/footers were removed). Identity when no cleanup happened."""
        if self.document is None:
            return char_start, char_end
        return self.document.to_raw(char_start), self.document.to_raw(max(char_end - 1, char_start)) + (char_end > char_start)

    def to_dict(self, include_text: bool = False) -> dict:
        out = {
            "schema_version": SCHEMA_VERSION,
            "extractor_version": EXTRACTOR_VERSION,
            "source_doc": self.source_doc,
            "doc_id": self.doc_id,
            "version": self.version,
            "document_sha256": self.document_sha256,
            "offsets": "char_start/char_end are Unicode code-point offsets into the extracted document text "
                       "(for .txt/.md: the file itself; for .docx/.pdf: see --text-out)",
            "document_length": len(self.document_text),
            "pages": self.pages,
            "stats": self.stats,
            "warnings": self.warnings,
            "requirements": self.records,
        }
        if include_text:
            out["document_text"] = self.document_text
        return out


def split_version(filename: str) -> tuple[str, str | None]:
    """'Spec_v2.1.pdf' -> ('spec', 'v2.1'); 'spec.pdf' -> ('spec', None)."""
    stem = Path(filename).stem
    m = _VERSION_IN_NAME.search(stem)
    if m and m.start() > 0:
        return stem[:m.start()].lower(), "v" + m.group(1).replace("_", ".")
    return stem.lower(), None


_META_DOC = re.compile(r"\b(?:document|doc)(?:\s*(?:id|no\.?|number))?\s*[:#]\s*((?=[\w.\-]*[\d_\-])[A-Za-z0-9][\w.\-]*[A-Za-z0-9])", re.I)
_META_VERSION = re.compile(r"\b(?:version|ver\.?|revision|rev\.?)\s*[:#]\s*v?(\d+(?:\.\d+)*|[A-Z])\b", re.I)


def document_metadata(text: str, max_lines: int = 15) -> tuple[str | None, str | None]:
    """'Document: SRS-GOLD-01   Version: 1.0' near the top -> ('srs-gold-01', 'v1.0'). A document id must contain a
    digit, '-' or '_', so 'Document: Door Controller SRS' is not mistaken for one."""
    head = "\n".join([ln for ln in text.splitlines() if ln.strip()][:max_lines])
    d, v = _META_DOC.search(head), _META_VERSION.search(head)
    return (d.group(1).lower() if d else None), ("v" + v.group(1) if v else None)


def extract_file(path: str | Path, version: str | None = None, doc_id: str | None = None) -> ExtractionResult:
    p = Path(path)
    return extract_bytes(p.read_bytes(), p.name, version=version, doc_id=doc_id)


def extract_bytes(raw: bytes, filename: str, version: str | None = None, doc_id: str | None = None) -> ExtractionResult:
    name = Path(filename).name
    doc = read_document(raw, name)
    # Precedence: argument > what the document says about itself > file name > default.
    meta_doc, meta_version = document_metadata(doc.text)
    file_doc, file_version = split_version(name)
    res = extract_document(doc, name, version or meta_version or file_version or "v1", doc_id or meta_doc or file_doc)
    res.document_sha256 = hashlib.sha256(raw).hexdigest()
    return res


def extract_document(doc: Document, source_doc: str, version: str, doc_id: str) -> ExtractionResult:
    text = doc.text
    stats = {"pages": doc.pages, "blocks": len(doc.blocks), "sentences": 0, "requirement_sentences": 0,
             "informative_skipped": 0, "captions_skipped": 0, "compound_split": 0, "list_lead_ins": 0,
             "requirements": 0}
    found: list[tuple[Piece, Block, tuple]] = []   # (piece, block it came from, section)
    section: tuple = (None, None)                  # (number, title)
    lead: tuple | None = None                      # pending "...shall support the following:" sentence

    for blk in doc.blocks:
        if blk.kind == "heading":
            # Document metadata is not a requirement section. Including a
            # version heading in the ID hash changes every otherwise stable ID.
            heading = text[blk.start:blk.end].strip()
            if _META_VERSION.fullmatch(heading) or _META_DOC.fullmatch(heading):
                continue
            section, lead = (blk.number, blk.title), None
            continue
        if blk.kind == "item" and lead is not None and not is_requirement(text[blk.start:blk.end]):
            lead_piece, lead_blk, lead_sec, items = lead
            # "b) the badge has expired; or" -> the item without its list punctuation.
            tail = _ITEM_TAIL.search(text, blk.start, blk.end)
            iend = tail.start() if tail and tail.start() > blk.start else blk.end
            items.append((Piece(blk.start, iend, normalize(f"{_lead_text(text, lead_piece)}: {text[blk.start:iend]}"),
                                "list_items", lead_piece.start), blk))
            continue
        lead = _flush_lead(lead, found, stats)
        if blk.kind == "caption":
            # Decision: a figure/table caption is never a requirement, even with shall/must/should. A caption
            # labels a figure; the normative statement belongs in the body text. Counted so it can be reviewed.
            if MODAL_RE.search(text[blk.start:blk.end]):
                stats["captions_skipped"] += 1
            continue
        for s, e in sentence_spans(text, blk.start, blk.end):
            stats["sentences"] += 1
            sentence = text[s:e]
            if CAPTION.match(sentence) and MODAL_RE.search(sentence):
                stats["captions_skipped"] += 1
                continue
            if not is_requirement(sentence):
                if MODAL_RE.search(sentence):
                    stats["informative_skipped"] += 1
                continue
            stats["requirement_sentences"] += 1
            pieces = split_compound(text, s, e)
            if len(pieces) > 1:
                stats["compound_split"] += 1
            if len(pieces) == 1 and sentence.endswith(":"):
                lead = (pieces[0], blk, section, [])   # wait for the list items that follow
                continue
            found.extend((p, blk, section) for p in pieces)
            lead = None
    _flush_lead(lead, found, stats)

    pages = page_map(doc, len(text))
    records, used = [], {}
    groups: dict[int, list[dict]] = {}
    for piece, blk, sec in found:
        rec = _record(text, piece, blk, sec, source_doc, version, doc_id, doc, used)
        rec["highlight"] = highlight_spans(doc, pages, piece.start, piece.end)
        records.append(rec)
        if piece.parent is not None:
            groups.setdefault(piece.parent, []).append(rec)
    for members in groups.values():
        # Group id is derived from the member ids, so it is as stable as they are.
        gid = "G-" + hashlib.sha1("|".join(r["requirement_id"] for r in members).encode()).hexdigest()[:8].upper()
        for n, rec in enumerate(members, start=1):
            rec["split"] = {"group": gid, "index": n, "count": len(members), "reason": rec["split"]}
    stats["requirements"] = len(records)
    return ExtractionResult(source_doc, doc_id, version, text, "", records, stats, pages, list(doc.warnings), doc)


def _lead_text(text: str, piece: Piece) -> str:
    return text[piece.start:piece.end].rstrip().rstrip(":").strip()


def _flush_lead(lead, found, stats) -> None:
    """A lead-in followed by list items becomes one requirement per item; with no items it stands alone."""
    if lead is None:
        return None
    piece, blk, sec, items = lead
    if items:
        stats["list_lead_ins"] += 1
        found.extend((it, item_blk, sec) for it, item_blk in items)
    else:
        found.append((piece, blk, sec))
    return None


def _record(text, piece: Piece, blk: Block, sec: tuple, source_doc, version, doc_id, doc: Document, used) -> dict:
    number, title = sec
    section_key = number or (re.sub(r"\s+", " ", title).strip().lower() if title else "")
    key = f"{doc_id}\x1f{section_key}\x1f{_hash_norm(piece.normalized)}"
    rid = "REQ-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10].upper()
    used[rid] = used.get(rid, 0) + 1
    if used[rid] > 1:                     # same sentence twice in one section: keep ids unique and stable
        rid = f"{rid}-{used[rid]}"
    # Pages come from the page map, so a requirement that runs on across a page break has page != page_end.
    page = doc.page_at(piece.start)
    page_end = doc.page_at(max(piece.end - 1, piece.start))
    sec_label = " ".join(x for x in (number, title) if x) or None
    page_section = ", ".join(x for x in (f"p. {page}" if page else None, sec_label) if x) or None
    source_text = text[piece.start:piece.end]
    return {
        "requirement_id": rid,
        # Detection analyses `text`, so a split piece gets the self-contained statement ("door forced open" ->
        # "The system shall support ...: door forced open."); unsplit requirements stay verbatim.
        "text": piece.normalized if piece.split_reason else source_text,
        "source_text": source_text,
        "source_doc": source_doc,
        "doc_id": doc_id,
        "version": version,
        "page_section": page_section,
        "char_start": piece.start,
        "char_end": piece.end,
        "page": page,
        "page_end": page_end,
        "section": number,
        "section_title": title,
        "label": blk.label,
        "modal": first_modal(text[piece.start:piece.end]) or first_modal(piece.normalized),
        "normalized_text": piece.normalized,
        "split": piece.split_reason,
    }


def _hash_norm(s: str) -> str:
    # NFKC folds compatibility forms a PDF text layer often has ("ﬁ" ligature, full-width digits, no-break space),
    # so the same requirement gets the same id from PDF, DOCX and TXT.
    s = unicodedata.normalize("NFKC", s).lower().replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[‐-―]", "-", s)
    return re.sub(r"\s+", " ", s).strip().rstrip(".!?;:, ")
