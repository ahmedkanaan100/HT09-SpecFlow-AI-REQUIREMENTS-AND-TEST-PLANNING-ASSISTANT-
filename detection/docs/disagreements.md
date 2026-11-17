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

---

# Week 8 adversarial set - adjudication log

Disagreements between a **hand label** and a **real model run**, rather than between two people. Same
resolution key: *D* = an existing rule in Defining Terms decides it (cite it) | *W* = rule unclear, wording
change proposed | *N* = no rule covers it | *X* = judgement call.

## 1. AD17 - "no time limit for the alarm SMS" - RESOLVED (D), label stands

| | |
|---|---|
| **Requirement** | AD17: *"When a fire alarm activates, an SMS shall be sent to the technician who is on call."* |
| **Hand label** | clean (the requirement is a member of the AD16~AD17 duplicate pair) |
| **Run of 29 Oct 2026** | `missing_measure`, quote *"an SMS shall be sent"*, confidence **0.60**: "No time limit is given for sending the SMS after the alarm activates." |
| **Counted in MCR III as** | the adversarial run's single false positive |

**Decision: the hand label stands. The finding is a false positive.** Precision 0.92 in MCR III is unchanged.

**Rule used.** `detect_v1.md` issue type 2, and Defining Terms section 4:

> *missing_measure* - the requirement **names a quality or quantity but gives no number**, unit, limit or
> threshold, **AND** adding one number would be enough to make it verifiable.

This is a two-part test and AD17 fails the **first** part. It names no quality or quantity whose magnitude is
left open: there is no "quickly", "promptly" or "timely" in the sentence. It is a complete functional
requirement - trigger, action, recipient - and it is verifiable exactly as written: raise a fire alarm, check
whether an SMS reaches the on-call technician. Defining Terms section 4, "Not issues", puts the rest out of
scope: *requirements that are specific and measurable get an empty findings list*.

The model's observation is not silly - a fire-alarm notification with no deadline **is** weaker than one with
a deadline. But that is a **completeness** gap in the specification, not a **testability** defect in the
sentence present, and the absence of a requirement is not an issue type in the closed list.

**Consistency check (the decisive argument).** If "states no deadline" counted as `missing_measure`, these
would all have to be flagged too, and none of them was, in either set:

| | |
|---|---|
| AD08 | "An expired credential shall be rejected by the controller, and reason code CRED_EXPIRED shall be returned to the reader." |
| AD10 | "The system shall not grant access to a credential that appears in the revocation list." |
| G06 | "The controller shall reject a badge that is absent from the allow-list and return reason code DENY_UNKNOWN." |
| G34 | "The dashboard shall export the current alarm list as a CSV file." |
| G38 | "The gateway shall authenticate to the server using a client certificate." |

The clean category would essentially collapse. The model flagged AD17 and not these, so it is not applying a
consistent rule either - it reacted to the alarm context rather than to the wording. Confidence 0.60 was the
second-lowest of the 13 findings in that run, so the model was already unsure.

**Follow-up 1 - prompt (Week 11, as a new `detect_v2.md`, never an edit of v1). DONE 15 Nov 2026: added to `prompts/detect_v2.md` in generic wording (no evaluation-set text), measured by `scripts/run_week11_comparison.py`.** The definition states the
two-part test but gives no *negative* example, so the second clause can be read on its own. Proposed addition
to the Boundary rules:

> - A requirement that states an action, an actor and a trigger, and uses no vague quality word, is **not**
>   `missing_measure` merely because a deadline or tolerance could also have been specified. A missing
>   *requirement* is not a defect in the requirement that is present. Flag `missing_measure` only when a
>   quality or quantity is named and left unbounded.

Validate it by re-running the adversarial set, where AD17 is the case that must flip and the 10 perfect
requirements must stay at zero findings.

**Follow-up 2 - if the team disagrees with this adjudication.** Then the *rule* changes, not this one label.
It would have to be applied to AD16 and AD17 together (both omit a deadline) and every clean requirement in
both sets re-checked against the new rule. Deciding it case by case after seeing model output is how a gold
set stops being a gold set. Raise it at the sync as a rule change or not at all.

**Recorded in:** `data/week8_adversarial_set.json` (AD17 `notes`), and here.
