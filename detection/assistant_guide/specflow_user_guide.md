# SpecFlow user guide

This is the guide the SpecFlow assistant reads when you ask how to do something. It is pre-loaded with the
product. You can replace it with your own guide file in the assistant (Guide file, under the Ask SpecFlow
button), and reset it to this one at any time.

## Getting started

SpecFlow reads a requirements document, flags wording problems with quoted evidence, proposes a test case for
every requirement, and leaves every decision to you. Work through the tabs from left to right: Upload Document,
Requirements, Findings & Review, Traceability. Live Runs shows what each analysis did and how long each stage
took. The Ask SpecFlow button in the bottom-right corner opens the assistant on every tab: it answers questions
about the product and about your workspace. New to SpecFlow? Start with the guided demo.

If the header says the API is offline, the interface is showing built-in sample data. Start SpecFlow with
`python3 start_specflow.py` from the repository root (it starts the API and the interface together), then use
Retry connection. To use the language model, put your key in `detection/.env` first (copy `.env.example`); without
a key SpecFlow runs in offline mock mode.

## Guided demo

The guided demo shows the whole product on a pre-loaded specification (a two-page door-controller PDF), so you do
not need a document of your own. Open it with Take the guided demo on the Upload Document tab, or from the Guided
demo view of the Ask SpecFlow panel, then press Start guided demo.

It runs the same analysis as an upload: extraction, candidate pairs, detection and test generation. Then it walks
you through each tab in order, highlighting what to look at: the requirements with one shown on the original PDF, a
finding and its evidence, its test cases, the traceability matrix, the stage timings in Live Runs, and finally the
assistant. Use Next and Back to move between steps, and End tour to stop at any point.

Choose how it runs before you start. With the live model, the run takes about 40 seconds and shows real model
findings. The quick run is instant and uses the offline keyword detector; it is labelled mock everywhere. The demo
replaces the current workspace. A different previous workspace is archived first; running the demo again keeps
your decisions on it.

## Upload a document

Open the Upload Document tab and drop a file on the panel, or use Choose File. Supported formats are PDF, Word
(.docx), plain text (.txt, .md) and a JSON file in the extraction format. A legacy .doc file must be saved as
.docx first.

Load Sample Set analyses the built-in 19-requirement sample with no file needed. It is the quickest way to try the
product.

Only one analysis runs at a time. If you upload while another analysis is running, you will be told to wait. A
long document can take a few minutes with the live model; the Live Runs tab shows progress while you wait.

## Upload a revised version

To update a document you have already reviewed, tick "Upload as a revision of the current document" before
uploading the new version. Only added and changed requirements are re-checked, which is faster and keeps your
earlier decisions.

Decisions on requirements that changed are never altered automatically. They are flagged "Needs re-review" so you
can check them again. Earlier versions are archived and listed on the Traceability tab.

Without the revision box ticked, the upload is treated as a full re-analysis. Reviews are kept only for
requirements whose ID and text are unchanged.

## Requirements tab

The Requirements tab lists every requirement extracted from the document, with its ID, its source location and
its status: whether detection checked it, and how many findings and tests it has. "Not checked yet" means the
requirement has not been analysed. Select a requirement to see its source text highlighted.

## Review a finding

Open the Findings & Review tab. Each finding shows the issue type, the exact words that cause it (highlighted in
the requirement), a confidence score and a one-line explanation.

- Accept: you agree the finding is a real issue.
- Reject: you disagree. Rejecting a finding also removes the test case generated from it.
- Edit: rewrite the explanation in your own words. The finding is then marked Changed.
- Reset: return the finding to Pending.

Decisions are saved to the backend immediately and survive a page reload and a re-analysis of the same document.
A finding marked "Decision saved" has been stored.

## Issue types

- Ambiguity: the requirement can be read in more than one way, or points at something that cannot be identified
  ("the relevant manager", an "it" that could mean two things, "etc.").
- Missing Measure: a quality is named but has no number ("respond quickly"). One number with a unit would fix it.
- Untestable: the wording is subjective or absolute ("user-friendly", "never fail"). It needs rewriting, not a number.
- Duplicate Meaning: two requirements say the same thing.
- Possible Conflict: two requirements cannot both be true.

Duplicates and conflicts are only checked on pairs that the candidate-detection step marked as similar, so the
model never compares every requirement with every other.

## Review a test case

Each finding has a linked test case, and each requirement without a finding gets a direct requirement test. A test
has a title, preconditions, steps and an expected result.

- Approve test: the test is ready to use.
- Edit test: change the title, steps or expected result, then Save test or Cancel.
- Reject test: the test is not usable.
- Reset test: return it to Pending.

An amber panel on a test means the requirement did not state a value, so the test assumed one, or chose one
reading of an ambiguous requirement. Confirm the value with the requirement owner and edit the test before
approving it. Regenerate Test Cases rebuilds tests for findings that are not rejected; reviewed tests are never
overwritten.

## Traceability and export

The Traceability tab maps each requirement to its findings, your decisions, its linked tests and their coverage.
Export JSON downloads the whole matrix as specflow-traceability.json. Archived versions of the document are
listed here, with the date and the number of requirements, so the audit trail of earlier decisions is kept.

## Live Runs

The Live Runs tab lists every analysis, newest first, and updates while an analysis is running. Each run shows its
stages in order, with the time each took and the module that owns it:

1. Extract requirements (Student A): the file becomes requirement records.
2. Find candidate pairs (Student B): requirements similar enough to be a duplicate or a conflict.
3. Detect issues (Student C): model calls plus the validator that rejects any finding whose quoted words are not
   in the requirement.
4. Generate test cases (Student C).
5. Store and export (Student C): the results are saved for the interface.
6. Show in reviewer UI (Student D): measured by your browser, from sending the request to the screen updating.

A run marked "mock" used the offline keyword detector, not the language model. Its findings show that the system
works end to end, but they are not model results.

## The assistant

Open the assistant with the Ask SpecFlow button in the bottom-right corner; it stays available on every tab and
keeps the conversation while you move between them. The assistant answers two kinds of question. "How do I…" questions are answered from this guide. Questions about
your workspace ("which tests rest on an assumption?", "what changed in the last revision?", "how long did the last
run take?") are answered from the stored findings, tests and runs, citing the IDs.

It is read-only. It cannot accept, reject, edit or generate anything; those decisions are always yours.

It runs in one of two modes. With the model switched on, it reasons over the guide and your workspace. Without it,
offline mode answers from the guide and the stored records directly, with no model call. Every answer says which
mode it used.

## Troubleshooting

- "The request timed out": the backend did not answer. Check it is running, then retry.
- "An analysis is already running": wait for the current run to finish (see Live Runs).
- "Save the finding edit before…": finish or cancel the open edit first.
- No findings at all on a document: open Live Runs and check whether the run was "mock" or had errors.
- The assistant says the model is not available: offline mode still answers. To enable the model, set
  SPECFLOW_ASSISTANT=on and install requirements-assistant.txt.

## Who built what

SpecFlow is four modules joined by one shared data contract: document extraction (Student A, Ali Ali Aljasim),
rule checks and candidate pairs (Student B, Khalid Kanaan), issue detection, test generation and this assistant
(Student C, Amyn Jiwani), and the reviewer interface (Student D, Ahmed Kanaan).
