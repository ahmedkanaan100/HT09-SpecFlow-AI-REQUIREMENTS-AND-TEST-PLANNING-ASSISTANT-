# Segmentation evaluation: gold-set format and metrics

**Owner:** Ali Aljasim (extraction). **For:** Khalid Kanaan's annotated dataset, which becomes the official evaluation set in Week 9.
**Tool:** `python extraction/scripts/evaluate.py --dataset <folder> --out <report.json>`

## Folder layout

```
eval_set/
  srs_parking.txt            the document, exactly as annotated (.txt / .md / .pdf / .docx)
  srs_parking.gold.json      one gold file per document; any *.json with a "requirements" list is read
  ...
```

If the documents are kept elsewhere, pass `--docs-dir`. Other JSON files (a manifest, for example) are ignored. A gold file whose document is missing is reported as `SKIPPED` and does not count.

## Gold file

This is the same format as `docs/gold_set.json`:

```json
{
  "source_document": "srs_parking.txt",
  "requirements": [
    { "gold_id": "P01", "text": "The system shall log every entry.", "char_start": 120, "char_end": 153, "note": "optional" }
  ],
  "non_requirements": [
    { "text": "Note: the system should be tested weekly.", "char_start": 160, "char_end": 201, "note": "informative note" }
  ]
}
```

| Rule | Why |
|---|---|
| `text` is the **verbatim** span, and `char_start`/`char_end` are Unicode code points, end exclusive | A prediction matches on exact offsets **or** on whitespace-normalized text. |
| For `.txt`/`.md`, offsets index the file as decoded (UTF-8, BOM not counted). For `.pdf`/`.docx`, they index the extracted text (`python -m specflow_extract doc.pdf --text-out doc.txt`). | PDF and DOCX have no single "file text". Annotating on `--text-out` keeps offsets comparable. If you only have `text`, the text match still works. |
| Compound sentence: one gold entry **per obligation**, each covering its own verbatim piece (`…shall log X` / `shall lock Y`) | This is the agreed splitting rule (see `gold_set.json` G02/G03). |
| Lead-in + list: one gold entry per list item, covering the item text only | Matches the extractor's `source_text`. |
| Notes, questions, modal mentions and captions go in `non_requirements` | They are optional, but they show up as labelled traps in the error list. |

## Metrics

| Metric | Meaning |
|---|---|
| **strict P / R / F1 (micro)** | **Headline.** A prediction is correct only with an exact span or text match. Totals are summed over all documents. |
| lenient F1 (IoU ≥ 0.5) | Counts a prediction that overlaps a gold span by at least half, one-to-one. A large gap between strict and lenient means the problem is **boundaries**, not detection. |
| macro F1 | The mean of the per-document F1. It shows whether one large document dominates. |
| wrong_boundary / false_positive / missed | Error counts; `--out` lists each one with its text. |

## Status

- The tool is ready and tested (`extraction/tests/test_evaluation_dataset.py`).
- Interim score, `docs/gold_set.json` only (1 document, 12 requirements): strict F1 **1.000**. This set was also used during development, so it is a regression check, not an accuracy claim.
- Interim held-out score, `extraction/eval_sets/self_annotated_v1/` (4 new documents, 47 requirements, annotated before the extractor was run): strict F1 **0.968** (P 0.958, R 0.979), lenient 0.989. The extraction owner annotated this set, so treat it as an upper bound. See that folder's README for the errors and limits.
- **The final number will be reported on Khalid's official set once it is committed.**
