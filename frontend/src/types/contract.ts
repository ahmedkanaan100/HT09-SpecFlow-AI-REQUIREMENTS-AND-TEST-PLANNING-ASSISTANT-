// Shapes served by Amyn Jiwani's detection API (detection/specflow_detect/api.py).
// Source of truth: detection/schemas/*.json and detection/docs/schema_contract.md (contract v1.0.0).
// Do not edit these by hand without a contract change; map them to UI types in lib/specflowAdapter.ts.

export type ContractStatus =
  "pending" | "accepted" | "not_accepted" | "changed" | "approved";

export type ContractIssueType =
  | "ambiguous"
  | "missing_measure"
  | "untestable"
  | "duplicate_meaning"
  | "potential_conflict";

// Ali Aljasim's extraction record (only requirement_id and text are guaranteed).
export type ContractRequirement = {
  requirement_id: string;
  text: string;
  source_doc?: string;
  doc_id?: string;
  source_text?: string;
  page?: number | null;
  highlight?: {
    page: number | null;
    char_start: number;
    char_end: number;
    page_char_start: number | null;
    page_char_end: number | null;
    boxes: [number, number, number, number][] | null;
  }[];
  section?: string | null;
  section_title?: string | null;
  split?: {
    group: string;
    index: number;
    count: number;
    reason: string;
  } | null;
  version?: string;
  page_section?: string | number | null;
  char_start?: number;
  char_end?: number;
};

export type ContractFinding = {
  finding_id: string;
  requirement_id: string;
  issue_type: ContractIssueType;
  evidence_quote: string;
  evidence_char_start: number; // Unicode code points inside the requirement text
  evidence_char_end: number;
  confidence: number;
  explanation: string;
  related_requirement_id: string | null;
  status: ContractStatus;
  prompt_version?: string;
  model?: string;
  created_at?: string;
};

export type ContractTestCase = {
  test_case_id: string;
  requirement_id: string;
  finding_id: string | null;
  title: string;
  preconditions: string[];
  steps: string[];
  expected_result: string;
  status: ContractStatus;
  prompt_version?: string;
  model?: string;
  created_at?: string;
};

export type DetectionCheckStatus =
  "checked" | "skipped_empty" | "skipped_heading" | "invalid_input" | "error";

export type ContractCheck = {
  check_key: string;
  kind: "requirement" | "pair";
  status: DetectionCheckStatus;
  findings_count: number;
  rejected_count: number;
  detail: string;
};

export type TestgenCheckStatus =
  "generated" | "partial" | "error" | "skipped_reviewed";

export type ContractTestgenCheck = {
  requirement_id: string;
  status: TestgenCheckStatus;
  tests_count: number;
  rejected_count: number;
  detail: string;
};

export type ContractRun = {
  run_id: string;
  kind: "detection" | "testgen";
  started_at: string | null;
  finished_at: string | null;
  model: string | null;
  is_mock: boolean;
  prompt_version: string | null;
  input_label: string | null;
  stats: Record<string, unknown>;
};

export type ContractWorkspace = {
  schema_version: string;
  requirements: ContractRequirement[];
  findings: ContractFinding[];
  checks: ContractCheck[];
  test_cases: ContractTestCase[];
  testgen_checks: ContractTestgenCheck[];
  requirement_status: Record<
    string,
    {
      detection: ContractCheck | null;
      testgen: ContractTestgenCheck | null;
    }
  >;
  runs: {
    detection: ContractRun | null;
    testgen: ContractRun | null;
  };
};
