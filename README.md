# HT09 SpecFlow: AI Requirements and Test-Planning Assistant

COE70AB capstone project.

## Project team

| Area | Team member | Responsibility |
| --- | --- | --- |
| Requirements ingestion | **Ali Aljasim** | Document ingestion and requirement extraction |
| Candidate-pair analysis | **Khalid Kanaan** | Rule checks and embedding candidate pairs |
| Detection and test generation | **Amyn Jiwani** | Issue detection, grounded evidence, test-case generation, SQLite storage, and REST API |
| Reviewer interface | **Ahmed Kanaan** | Next.js reviewer UI, review decisions, traceability, and export |

The `.txt` ingestion and lexical-pair implementations currently in
`detection/specflow_detect/standins.py` are integration stand-ins until the
corresponding production modules are merged.

## What the application does

SpecFlow accepts extracted software requirements, detects ambiguous,
unmeasurable, untestable, duplicate, and conflicting wording, and generates
reviewable test cases. Findings and tests are validated, stored in SQLite, and
served to the reviewer UI through the detection API.

## File structure

```text
specflow_studentC_integrated/
├── README.md                         # Project overview and setup
├── detection/                        # Python detection backend
│   ├── specflow_detect/              # Detection, validation, storage, and API code
│   ├── scripts/                      # CLI entry points and evaluation utilities
│   ├── tests/                        # Backend unit and integration tests
│   ├── schemas/                      # Input, output, and model-tool JSON schemas
│   ├── prompts/                      # Versioned detection and test-generation prompts
│   ├── samples/                      # Plain-text demonstration input
│   ├── stubs/                        # Sample upstream data for integration testing
│   ├── docs/                         # Backend contracts and design notes
│   ├── data/                         # Tagged evaluation datasets
│   └── results/                      # Generated run reports and mock examples
└── frontend/                         # Next.js reviewer application
    ├── src/app/                      # Next.js pages and application shell
    ├── src/components/               # Requirements, findings, upload, and traceability UI
    ├── src/lib/                      # API client and backend-to-UI adapters
    ├── src/types/                    # Contract and UI TypeScript types
    └── src/data/                     # Frontend fallback mock data
```

## Run the full stack locally

### 1. Start the detection API

```bash
cd detection
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/serve_api.py --client mock
```

The offline mock API runs at `http://localhost:8000`. Use
`--client anthropic` with `ANTHROPIC_API_KEY` for real LLM results.

The `.venv` folder is a local environment and is excluded from Git. It does
not need to be included in a clone; each developer can create a new one by
following the commands above, or install the requirements into another Python
environment.

### 2. Start the reviewer UI

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

The UI runs at `http://localhost:3000`.

Upload `detection/samples/sample_requirements.txt`, upload Ali Aljasim's
extraction JSON, or click **Load Sample Set**. Findings, generated tests, and
reviewer decisions are stored in
`detection/output/specflow_findings.db`, so they survive reloads.

If the API is unavailable, the UI uses Ahmed Kanaan's built-in mock data and
identifies that mode in the header.

## Documentation and validation

- [Data contract](detection/docs/schema_contract.md)
- [API and integration](detection/docs/api.md)
- [Generated-test validity rules](detection/docs/test_validity.md)
- [Batching decision record](detection/docs/batching_note.md)
- [Disagreement reconciliation](detection/docs/disagreements.md)
- Backend tests: `cd detection && pytest`
- Frontend checks: `cd frontend && npm run lint && npx tsc --noEmit`
