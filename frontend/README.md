# SpecFlow reviewer UI (Ahmed Kanaan)

Next.js app for the reviewer workflow: upload → extracted requirements → findings and generated tests (Accept / Edit / Reject) → traceability and JSON export.

## Run

```bash
npm install
npm run dev            # http://localhost:3000
```

The UI reads Amyn Jiwani's detection API at `NEXT_PUBLIC_SPECFLOW_API_URL` (default `http://localhost:8000`; copy `.env.example` to `.env.local` to change it). Start the API from `../detection` with `python scripts/serve_api.py --client mock`. If the API is unreachable, the UI falls back to the mock data in `src/data/mockData.ts`, and the header says "Mock data".

## Where the backend data enters

| File | Role |
|---|---|
| `src/types/contract.ts` | Shapes served by Amyn Jiwani's detection API (mirror of `detection/schemas/*.json`) |
| `src/lib/specflowApi.ts` | `fetch` calls: workspace, analyze (upload / sample), PATCH reviewer decisions, regenerate tests |
| `src/lib/specflowAdapter.ts` | Maps contract → UI types (`issue_type` labels, `not_accepted` ↔ "Rejected", test case per finding, source labels, detection status per requirement) |
| `src/types/specflow.ts` | UI types used by the components (fields from the contract are optional, so mock data still works) |

Reviewer decisions are saved through the API: Accept → `accepted`, Reject → `not_accepted`, Reset → `pending`, and editing an explanation then clicking **Done** → `changed`. They persist across reloads and re-analysis of the same document.
