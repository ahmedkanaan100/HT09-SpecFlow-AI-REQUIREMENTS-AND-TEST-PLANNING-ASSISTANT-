// Client for Amyn Jiwani's detection API (detection/specflow_detect/api.py).
// Base URL: NEXT_PUBLIC_SPECFLOW_API_URL (default http://localhost:8000).

import type {
  ContractArchivedVersion,
  ContractFinding,
  ContractStatus,
  ContractTestCase,
  ContractWorkspace,
} from "@/types/contract";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_SPECFLOW_API_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

export type AnalyzeResponse = {
  mode?: "full" | "revision";
  summary: {
    revision?: {
      counts: Record<"unchanged" | "modified" | "added" | "removed", number>;
    };
    detection: { stats: Record<string, unknown>; is_mock: boolean; model: string } | null;
    testgen: { stats: Record<string, unknown> } | null;
  };
  workspace: ContractWorkspace;
  input_note?: string;
  // Week 12: the run_history record for this analysis; the UI reports its timing back to it.
  history_id?: number | null;
  // The document behind these requirements (no text here; fetch it with fetchSourceDocument).
  document?: SourceDocument;
};

// One page of the source document: its slice of document_text and its size in PDF points (null outside PDFs).
export type SourcePage = {
  page: number;
  char_start: number;
  char_end: number;
  width: number | null;
  height: number | null;
};

// GET /api/document. Each requirement's `highlight` entries index into document_text, and for PDFs carry
// `boxes` as [x0, top, x1, bottom] in PDF points with a top-left origin: multiply by
// renderedPageWidth / pages[i].width to draw them over a PDF.js page.
export type SourceDocument = {
  available: boolean;
  has_text: boolean;
  has_file: boolean;
  // false when the stored document is not the one the current requirements came from: do not draw boxes
  matches_workspace: boolean;
  text_url: string | null;
  file_url: string | null;
  filename?: string;
  media_type?: string;
  source_doc?: string | null;
  doc_id?: string | null;
  version?: string | null;
  format?: string;
  document_sha256?: string | null;
  file_sha256?: string | null;
  document_length?: number | null;
  pages?: SourcePage[];
  extractor_version?: string | null;
  warnings?: string[];
  box_units?: string;
  file_bytes?: number | null;
  stored_at?: string | null;
  document_text?: string | null;
};

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  init?: RequestInit,
  timeoutMs = 10000,
): Promise<T> {
  // Abort long or unavailable requests so the reviewer can recover instead
  // of remaining in a loading state indefinitely.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      signal: controller.signal,
    });

    if (!response.ok) {
      let message = `${response.status} ${response.statusText}`;

      try {
        const body = await response.json();

        if (typeof body?.detail === "string") {
          message = body.detail;
        }
      } catch {
        // Some proxies return non-JSON errors; preserve the HTTP status.
      }

      throw new ApiError(response.status, message);
    }

    return (await response.json()) as T;
  } finally {
    clearTimeout(timer);
  }
}

export function fetchWorkspace(): Promise<ContractWorkspace> {
  return request<ContractWorkspace>("/api/workspace", undefined, 4000);
}

export function fetchSourceDocument(includeText = true): Promise<SourceDocument> {
  return request<SourceDocument>(
    `/api/document?include_text=${includeText}`,
    undefined,
    10000,
  );
}

// Absolute URL of the original upload, for PDF.js (getDocument(url)) or an <iframe>/<a href>.
export function sourceDocumentFileUrl(doc?: Pick<SourceDocument, "file_url" | "file_sha256">): string | null {
  if (!doc?.file_url) return null;
  // the hash busts the browser cache when a new document replaces the old one at the same URL
  const v = doc.file_sha256 ? `?v=${doc.file_sha256.slice(0, 12)}` : "";
  return `${API_BASE_URL}${doc.file_url}${v}`;
}

export function fetchVersions(): Promise<ContractArchivedVersion[]> {
  return request<ContractArchivedVersion[]>("/api/versions");
}

export function patchFinding(
  findingId: string,
  body: { status?: ContractStatus; explanation?: string },
): Promise<ContractFinding> {
  return request<ContractFinding>(
    `/api/findings/${encodeURIComponent(findingId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

export function patchTestCase(
  testCaseId: string,
  body: Partial<Pick<ContractTestCase, "status" | "title" | "preconditions" | "steps" | "expected_result">>,
): Promise<ContractTestCase> {
  return request<ContractTestCase>(
    `/api/test-cases/${encodeURIComponent(testCaseId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );
}

// LLM runs can take a while for a full document: allow up to 10 minutes.
const ANALYZE_TIMEOUT_MS = 600000;

export function analyzeFile(
  file: File,
  asRevision = false,
): Promise<AnalyzeResponse> {
  const form = new FormData();
  form.append("file", file);

  // Week 7: treat the upload as a revision of the document already analysed.
  if (asRevision) {
    form.append("as_revision", "true");
  }

  return request<AnalyzeResponse>(
    "/api/analyze",
    { method: "POST", body: form },
    ANALYZE_TIMEOUT_MS,
  );
}

// Guided demo (Week 12): the pre-loaded specification the tour analyses.
export type DemoInfo = {
  available: boolean;
  filename: string;
  bytes: number | null;
  default_mode: "live" | "mock";
  live_available: boolean;
  note: string;
};

export function fetchDemoInfo(): Promise<DemoInfo> {
  return request<DemoInfo>("/api/demo", undefined, 4000);
}

// "auto": the server's client (the live model when configured); "mock": instant offline run, labelled mock.
export function analyzeDemo(mode: "auto" | "mock"): Promise<AnalyzeResponse> {
  return request<AnalyzeResponse>(
    "/api/analyze/demo",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    },
    ANALYZE_TIMEOUT_MS,
  );
}

export function analyzeSample(): Promise<AnalyzeResponse> {
  return request<AnalyzeResponse>(
    "/api/analyze/sample",
    { method: "POST" },
    ANALYZE_TIMEOUT_MS,
  );
}

export function regenerateTests(): Promise<{ workspace: ContractWorkspace }> {
  return request<{ workspace: ContractWorkspace }>(
    "/api/test-cases/regenerate",
    { method: "POST" },
    ANALYZE_TIMEOUT_MS,
  );
}

// --------------------------------------------------------------------------- Week 12: live runs
// One record per analysis, covering every module plus this browser (detection/specflow_detect/run_history.py).
export type RunStage = {
  key:
    | "extract"
    | "candidate_pairs"
    | "detection"
    | "test_generation"
    | "store_export"
    | "frontend";
  label: string;
  owner: string;
  state: string;
  seconds: number | null;
  detail: Record<string, string | number | boolean>;
};

export type RunRecord = {
  history_id: number;
  status: "ok" | "error";
  error: string | null;
  label: string;
  mode: "full" | "revision";
  client: string;
  model: string | null;
  is_mock: boolean;
  started_at: string;
  finished_at: string;
  backend_s: number;
  end_to_end_s?: number;
  stages: RunStage[];
  counts: Record<string, number | null>;
  client_timing: { round_trip_ms: number; render_ms: number } | null;
};

export type ActiveRun = {
  status: "running";
  label: string;
  mode: string;
  client: string;
  model: string | null;
  started_at: string;
  elapsed_s: number;
  current: string;
  stages: RunStage[];
};

export type RunsResponse = {
  active: ActiveRun | null;
  history: RunRecord[];
  stages: { key: string; label: string; owner: string }[];
};

export function fetchRuns(limit = 15): Promise<RunsResponse> {
  return request<RunsResponse>(`/api/runs?limit=${limit}`, undefined, 4000);
}

export function postClientTiming(
  historyId: number,
  roundTripMs: number,
  renderMs: number,
): Promise<RunRecord> {
  return request<RunRecord>(`/api/runs/${historyId}/client-timing`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ round_trip_ms: roundTripMs, render_ms: renderMs }),
  });
}

// --------------------------------------------------------------------------- Week 12: assistant
export type GuideMeta = {
  name: string;
  source: "built-in" | "uploaded" | "file";
  uploaded_at: string | null;
  sections: string[];
  characters: number;
};

export type AssistantStatus = {
  ready: boolean;
  mode: "model" | "offline";
  detail: string;
  model: string;
  read_only: true;
  offline_available: boolean;
  guide: GuideMeta;
};

export type AssistantAnswer = {
  answer?: string;
  error?: string;
  mode: "model" | "offline";
  read_only: true;
  sources?: { kind: string; id: string }[];
  tools_used?: string[];
  note?: string;
  model?: string;
  run?: RunRecord;
};

export function fetchAssistantStatus(): Promise<AssistantStatus> {
  return request<AssistantStatus>("/api/assistant", undefined, 4000);
}

export function askAssistant(
  question: string,
  mode: "auto" | "offline" = "auto",
): Promise<AssistantAnswer> {
  // The model path makes several tool calls; give it time.
  return request<AssistantAnswer>(
    "/api/assistant/ask",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, mode }),
    },
    90000,
  );
}

export function uploadGuide(file: File): Promise<GuideMeta> {
  const form = new FormData();
  form.append("file", file);
  return request<GuideMeta>("/api/assistant/guide", {
    method: "POST",
    body: form,
  });
}

export function resetGuide(): Promise<GuideMeta> {
  return request<GuideMeta>("/api/assistant/guide", { method: "DELETE" });
}
