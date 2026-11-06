# Self-annotated segmentation set v1 (held out)

**Status:** an interim accuracy set built by the extraction owner. It is **not** the group's official evaluation set. When Khalid's annotated dataset is committed, that set's number replaces this one.

## What it is

There are four new documents, written for this set and never used while developing the extractor:

| Document | Style | Gold requirements | Labelled traps |
|---|---|---|---|
| `library_srs.txt` | Classic SRS: numbered headings, an inline (a)/(b)/(c) list, "e.g." and "i.e." | 15 | 4 |
| `clinic_srs.txt` | Requirement IDs (`REQ-001:`), two sentences under one ID, a subordinate "must" | 13 | 3 |
| `thermostat.md` | Markdown: `*` bullets, a numbered list, a blockquote note, emphasis, °C and ± | 11 | 3 |
| `drone_ops.txt` | Hard-wrapped prose paragraphs with run-in headings ("Monitoring.") | 8 | 3 |
| **Total** | | **47** | **13** |

The annotations follow the rules in `docs/segmentation_eval.md` and `docs/gold_set.json`:
- shall, must and should mark requirements; will does not
- compounds split once per obligation
- list items keep the item text only
- ID prefixes, bullets and run-in headings are excluded
- questions, notes and rationale go under `non_requirements`

The spans were written by hand in `build_gold.py` **before** the extractor was run on these documents. The script only converts each span to offsets. Rerun it after editing a document.

## Result (strict micro F1, the headline)

```
python extraction/scripts/evaluate.py --dataset extraction/eval_sets/self_annotated_v1 --out extraction/eval_sets/self_annotated_v1/results.json
```

| | Precision | Recall | F1 |
|---|---|---|---|
| **Strict (micro)** | 0.958 | 0.979 | **0.968** |
| Lenient (IoU ≥ 0.5) | | | 0.989 |
| Macro | | | 0.973 |

Errors, kept as found. The extractor was not changed after scoring.
1. `library_srs.txt`: the last item of an inline list keeps its full stop (`item type.` against gold `item type`). This is a boundary error, so it counts as one wrong boundary and one miss.
2. `thermostat.md`: the Markdown blockquote note (`> **Note:** … should be treated as nice-to-have.`) is extracted as a requirement. This is a false positive.

## Limits, to state with the number

- The extraction owner annotated the set, using the same rules the extractor implements. Annotation errors therefore line up with extractor errors, and the score is likely an **upper bound**.
- 47 requirements is small: one error moves F1 by about 0.01–0.02.
- All four documents are text or Markdown, with no PDF or DOCX layout.
