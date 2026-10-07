# Defining Terms - Amyn Jiwani contribution (LLM-judged issue types)

**Project:** HT09 Specflow &nbsp;|&nbsp; **Author:** Amyn Jiwani (Amyn Jiwani) &nbsp;|&nbsp; **Status:** Week 3 draft for the group document &nbsp;|&nbsp; **Version:** 1.0

This section defines the three issue types that need semantic judgement (**ambiguous**, **untestable**, **potential_conflict**) and the boundary rules that tie them to the two types that lean towards rules/embeddings (**missing_measure** and **duplicate_meaning**, owned by Khalid Kanaan). Each definition gives a decision test, examples, non-examples, and the rationale for why an LLM rather than a rule is used. The implementation (`prompts/detect_v1.md`) is written from these definitions, so any wording change agreed at the team sync is made here first.

The five issue types are a **closed list**. The exact identifiers used in JSON are: `ambiguous`, `missing_measure`, `untestable`, `duplicate_meaning`, `potential_conflict`.

---

## 1. `ambiguous`

**Definition.** The requirement can reasonably be read in two or more different ways, or it points at something that cannot be identified from the text.

**Decision test.** *Could two competent engineers read this sentence and build or verify different things?* If yes, and the difference comes from the wording rather than from a missing number, it is ambiguous.

**Typical triggers.**
- An undefined referent: "the appropriate staff", "the relevant server".
- An unresolved pronoun: "The gateway forwards events to the server, and **it** acknowledges them" (gateway or server?).
- An open-ended list: "card formats, PIN codes, **and so on**", "etc.".
- Scope escape hatches: "as needed", "where applicable".

**Examples (flag).**
- "The system shall notify the appropriate staff within 30 seconds of an alarm." (timing is fine; *who* is not.)
- "The gateway shall forward events to the server, and it shall acknowledge them within 2 seconds."

**Non-examples (do not flag).**
- "The system shall notify the shift supervisor within 30 seconds." (specific referent, specific time.)
- A term that is defined elsewhere in the same document and used consistently (e.g. "operator" defined in the glossary).

**Why an LLM, not a rule.** A keyword list finds the surface triggers ("etc.", "appropriate") but cannot tell whether a noun phrase such as "the server" has exactly one referent in context, whether a pronoun is resolvable from the preceding clause, or whether a triggering word is actually harmless in its sentence. Resolving reference and reading scope is a language-understanding task.

**Output.** One finding per requirement; `evidence_quote` is the shortest phrase that carries the ambiguity ("the appropriate staff", "and so on").

---

## 2. `untestable`

**Definition.** The wording is subjective, absolute or unbounded, so no single number would make the requirement verifiable. The requirement has to be **rewritten**, not just completed.

**Decision test.** *Is there any finite test whose pass/fail result the stakeholder would accept as proof?* If the criterion itself is missing (opinion, superlative, "all possible", "never"), it is untestable.

**Typical triggers.**
- Subjective qualities: "user-friendly", "intuitive", "pleasant", "elegant".
- Superlatives: "the best possible security".
- Unbounded universals: "robust against all possible failures", "never fail", "handle any input".

**Examples (flag).**
- "The operator dashboard shall be user-friendly and intuitive."
- "The system shall be robust against all possible failures."

**Non-examples (do not flag).**
- "The dashboard shall let a trained operator acknowledge an alarm in at most 3 clicks." (a testable proxy for usability.)
- "The relay shall survive 10 000 switching cycles." (bounded, measurable robustness.)

**Why an LLM, not a rule.** A word list catches "user-friendly" but misses paraphrases ("shall be pleasant to operate"), and produces false positives when the same word is *defined* by an acceptance criterion in the sentence itself ("robust, meaning it survives a 20 % voltage dip"). Telling those apart needs the surrounding wording.

**Output.** One finding per requirement; the quote is the subjective or unbounded phrase.

---

## 3. `potential_conflict` (pair-only)

**Definition.** Two requirements cannot both be satisfied, as written, for the same subject under the same conditions. It is *potential* because information outside the two sentences (a later clause, a different mode, a change request) might resolve it, so the reviewer makes the final call.

**Decision test.** *Is there a concrete system state or action for which obeying requirement A means violating requirement B?* Contradictory values, mutually exclusive behaviours and incompatible conditions all qualify.

**Examples (flag).**
- "The system shall retain access-event logs for 365 days." / "The system shall delete access-event logs 90 days after they are created."
- "The door shall fail open on power loss." / "The door shall remain locked on power loss."

**Non-examples (do not flag).**
- "Members may borrow 5 items." / "Staff accounts may borrow 20 items." (different subjects.)
- "Normal mode: sample every 1 s." / "Low-power mode: sample every 10 s." (different conditions.)
- A stricter and a looser threshold for the **same** condition is a conflict *only if* the looser one would allow what the stricter forbids; otherwise report nothing or treat as a possible duplicate with a different threshold.

**Why an LLM, not a rule or an embedding.** Embedding similarity says two sentences are *about the same thing*; it cannot say they *disagree*. A conflict also depends on comparing numbers, units, subjects and conditions across both sentences. Rules would need a hand-written comparison per quantity type. The LLM is therefore used as a **confirmer** on pairs that Khalid Kanaan's embedding step has already shortlisted, never as a scanner over all N(N-1)/2 pairs.

**Output.** Pair mode only. One finding per candidate pair; `requirement_id` is the requirement the evidence is quoted from, `related_requirement_id` is the other one.

---

## 4. Boundary rules (shared with Khalid Kanaan's types)

| Question | Rule |
|---|---|
| **`missing_measure` vs `untestable`** | Ask *"would one number fix this?"* A number alone fixes it, so `missing_measure` ("load quickly" becomes "load within 3 s"). The wording is subjective, absolute or unbounded, so `untestable` (needs rewriting). Never report both types for the same phrase. |
| **`missing_measure` vs `ambiguous`** | `missing_measure` is about a quality *without a threshold*; `ambiguous` is about a phrase with *more than one meaning or no identifiable referent*. A requirement can carry both (stacked) when they come from different phrases. |
| **`duplicate_meaning`** | Same behaviour, same actor, same conditions, **same thresholds**, different words. If one adds a condition or a stricter threshold, it is not a duplicate. Judged on candidate pairs only. |
| **Stacked issues** | One requirement may carry several findings, **at most one per issue type**. Stacked issues are never merged or dropped. |
| **Pair-only types** | `duplicate_meaning` and `potential_conflict` are judged only on pairs supplied by Khalid Kanaan's embedding step. The single-requirement pass never reports them. |
| **Compound wording** | Two behaviours in one sentence is not an issue type by itself. Only specific phrases that fall under the five types are reported. |
| **Not issues** | Style, grammar, "should" vs "shall", missing rationale, and requirements that are specific and measurable. These get an empty findings list. |

## 5. How findings are expressed (all types)

- **Evidence.** A verbatim quote copied from the requirement text. The validator rejects anything that is not a literal substring of that requirement. This is what stops hallucinated evidence.
- **Confidence.** A number from 0 to 1 reported by the model: 0.90+ unmistakable, 0.70-0.89 likely, 0.50-0.69 borderline; nothing below 0.50 is reported. Khalid Kanaan's scoring approach may later be combined with it; until then it is shown as-is.
- **Explanation.** One or two sentences saying why the quoted text is a problem.
- **Reviewer control.** Every finding starts as `pending`; the reviewer accepts, rejects, edits or approves it. A finding is a suggestion for a human, never an automatic verdict.

## 6. Known hard cases to settle at the team sync

1. **"Reasonable amount of time"** (hand-set item T10): `missing_measure` (one bounded time fixes it) or `untestable` ("reasonable" is subjective)? Proposed: `missing_measure`, because the *quantity* is simply unspecified.
2. **"Easy-to-use"** (T14): `untestable` or `ambiguous`? Proposed: `untestable`, because no number or clarification of a referent makes it verifiable.
3. **Stacked vs compound.** When a sentence has two behaviours and one of them is vague, is it one finding or a requirement-splitting problem? Proposed: one finding on the vague phrase; splitting is out of scope.
4. **Evidence for pair findings.** Currently one quote, from one requirement of the pair. Do we need a quote from each side for the UI highlight? (Question for Ahmed Kanaan.)
