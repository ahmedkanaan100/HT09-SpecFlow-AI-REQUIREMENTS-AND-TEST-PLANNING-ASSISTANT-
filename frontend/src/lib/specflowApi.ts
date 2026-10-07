// Client for Amyn Jiwani's detection API (detection/specflow_detect/api.py).
// Base URL: NEXT_PUBLIC_SPECFLOW_API_URL (default http://localhost:8000).

import type {
  ContractFinding,
  ContractStatus,
  ContractTestCase,
  ContractWorkspace,
} from "@/types/contract";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_SPECFLOW_API_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

export type AnalyzeResponse = {
  summary: {
    detection: { stats: Record<string, unknown>; is_mock: boolean; model: string };
    testgen: { stats: Record<string, unknown> } | null;
  };
  workspace: ContractWorkspace;
  input_note?: string;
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

export function analyzeFile(file: File): Promise<AnalyzeResponse> {
  const form = new FormData();
  form.append("file", file);

  return request<AnalyzeResponse>(
    "/api/analyze",
    { method: "POST", body: form },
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
