# Week 3 hand-tagged sets - reconciliation (team sync, Week 5)

**Purpose:** compare each team member's Week 3 hand-tagged requirements, resolve every disagreement against the *Defining Terms* document, and record wording changes that document needs. Amyn Jiwani's labels come from `data/week3_hand_tagged_set.json` (also as `data/week3_hand_tagged_set.csv`).

**How to use:** bring the CSV to the sync. For each requirement where two team members tagged differently, add a row. Rows for the two borderline items in Amyn Jiwani's set are pre-filled so they are not forgotten.

**Resolution key:** *D* = decided by an existing rule in Defining Terms (cite the section) &nbsp;|&nbsp; *W* = rule exists but is unclear, wording change proposed &nbsp;|&nbsp; *N* = no rule covers it, new rule proposed &nbsp;|&nbsp; *X* = genuine judgement call, majority view recorded.

| # | Requirement (id, short text) | Amyn Jiwani tag | Other tag(s) and who | Why they differ | Resolution (D/W/N/X) and the rule used | Final label | Proposed wording change to Defining Terms |
|---|---|---|---|---|---|---|---|
| 1 | **T10** "...resume normal operation after a power loss within a reasonable amount of time." | `missing_measure` | ________ | "reasonable" is subjective, so `untestable` is arguable; a single bounded time would fix it, so `missing_measure` | ____ | ____ | Add to the boundary rule: *a vague quantity with no threshold is `missing_measure` even when the vague word is subjective ("reasonable", "adequate")*, **if** one number would resolve it. |
| 2 | **T14** "...provide an easy-to-use interface and respond quickly to operator commands." | `untestable` ("easy-to-use") + `missing_measure` ("quickly") | ________ | "easy-to-use" could be `ambiguous` (whose ease, which task?); sentence is also compound | ____ | ____ | Clarify: *subjective quality words with no acceptance criterion are `untestable`; `ambiguous` is for phrases with more than one meaning or no identifiable referent.* State that compound wording alone is not an issue type. |
| 3 | | | | | | | |
| 4 | | | | | | | |
| 5 | | | | | | | |

## Tally (fill in after the sync)

- Requirements compared: ____ &nbsp;|&nbsp; identical tags: ____ &nbsp;|&nbsp; disagreements: ____
- Resolved by an existing rule (D): ____ &nbsp;|&nbsp; wording clarified (W): ____ &nbsp;|&nbsp; new rule (N): ____ &nbsp;|&nbsp; judgement calls (X): ____

## After the sync

- [ ] Update `data/week3_hand_tagged_set.json` where the final label differs from Amyn Jiwani's tag (and re-run `python scripts/prepare_stubs.py`).
- [ ] Update `docs/defining_terms_student_c.md` and `prompts/detect_v1.md` if a rule changed. A prompt change is a **new version file** (`detect_v2.md`), never an in-place edit of v1.
- [ ] Re-run the Week 4 evaluation so the baseline reflects the reconciled labels.
