# End-to-end runs, Live Runs and the assistant (Week 12)

Student C (Amyn Jiwani), 17 November 2026. Written in response to the FLC's feedback on MCR III: show the frontend
and backend working as one system, with an end-to-end diagram and data.

## What changed

| Part | What it does | Where |
|---|---|---|
| Run history | Every analysis made through the API is recorded with per-stage timings and owners: extract (A), candidate pairs (B), detection (C), test generation (C), store and export (C), and the browser render (D). Append-only; re-runs and new documents never remove it; failed runs are recorded. | `specflow_detect/run_history.py`, `storage.run_history`, `GET /api/runs` |
| Stage timing | The pipeline times detection, test generation and export; Khalid's candidate detection is timed apart from the LLM calls; the UI reports the request round trip and its render time back to the run. | `service.py` (progress hooks), `pipeline.py` (`candidate_detection_s`) |
| Live polling | `/api/analyze` now runs in a worker thread, so the API keeps answering `GET /api/runs` while a long run is in progress. | `api.py` |
| Live Runs tab | Every run, newest first, with a stage bar coloured by module and a stage table; polls every 1.5 s while a run is active. | `frontend/src/components/RunsPanel.tsx` |
| Ask SpecFlow dock (bottom-right, every tab) | Chat view: suggested questions, chat, mode badge, cited sources, and a guide-file section with upload and reset. Guided demo view: analyses the pre-loaded door-controller PDF (live model or quick mock run) and tours every tab, highlighting a requirement on the PDF, a finding, a test, its traceability row and the run's stages. | `frontend/src/components/AssistantDock.tsx`, `AssistantPanel.tsx`, `GuidedDemo.tsx`, `lib/guidedTour.ts`; `POST /api/analyze/demo`, `GET /api/demo` |
| Product guide | A pre-loaded SpecFlow user guide the assistant searches (BM25 over its sections, no network) and cites by section; a user can replace it with their own .md or .txt. | `assistant_guide/specflow_user_guide.md`, `specflow_detect/guide.py` |
| Assistant tools | Three new read-only tools: `search_guide`, `list_runs`, `run_breakdown`. | `specflow_detect/assistant.py` |
| Offline mode | With the model off (or failing), the assistant still answers, deterministically, from the guide and the stored records, and says so. | `assistant.answer_offline` |
| Browser E2E | Starts the API and the UI, drives a real browser through 11 reviewer steps, times each, and saves screenshots and the backend's own run records. | `scripts/run_e2e_browser.py` |

The assistant is still read-only: its reader exposes no method that writes, and `tests/test_assistant_guide.py` asks it
to accept, reject and approve, then checks that the workspace did not change.

## Run the end-to-end check (Windows PowerShell, from `detection\`)

One-time setup:

```
pip install playwright
cd ..\frontend; npm install; cd ..\detection
```

Playwright uses the installed Chrome or Edge; only if neither is present, run `python -m playwright install chromium`.

Then:

```
python scripts/run_e2e_browser.py --client anthropic      # live model; key and workspace ID from detection\.env
python scripts/run_e2e_browser.py --client mock           # no key; plumbing only
```

Add `--headed` to watch the browser, and `--assistant-model` to switch the assistant's model mode on (needs
`requirements-assistant.txt`). The run takes a few minutes live. Output goes to
`results/evidence_week12_e2e/<client>/`: `e2e_report.json`, one screenshot per step, the exported traceability
matrix, the call log and the two server logs. Ports 8000 and 3000 must be free (stop any running `serve_api.py` or
`npm run dev` first).

## Use the new tabs yourself

Start the API (`python scripts/serve_api.py`) and the UI (`cd frontend; npm run dev`), analyse a document, then open
Live Runs and Assistant. To try the model mode of the assistant: `pip install -r requirements-assistant.txt`, set
`$env:SPECFLOW_ASSISTANT="on"` in the API's terminal, and restart it.

## Tests

`tests/test_run_history.py` (6) and `tests/test_assistant_guide.py` (18 cases), plus the updated
`tests/test_assistant.py`. The detection suite is 256 passed. The frontend lints clean; `tsc --noEmit` reports only
the `LayoutProps` error that predates this work and resolves in a full build.
