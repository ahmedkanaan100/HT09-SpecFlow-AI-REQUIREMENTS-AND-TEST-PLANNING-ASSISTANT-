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

// Derived by the backend from the test's own text: a value or reading the test chose for itself
// because the requirement did not supply one. Each needs the reviewer to confirm or change it.
export type ContractAssumption = {
  kind: "threshold" | "interpretation";
  field: "preconditions" | "expected_result";
  index?: number;
  text: string;
};

// A snapshot of the document taken before a revision replaced it. Decisions made against these
// requirements are kept; the ones that no longer apply carry a trace flag.
export type ContractArchivedVersion = {
  version_id: number;
  archived_at: string;
  requirements: { requirement_id: string; text: string }[];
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
  assumptions?: ContractAssumption[];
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

export type VersionChangeType =
  | "unchanged"
  | "modified"
  | "added"
  | "removed";

// Week 7: one row per requirement for the latest revision (removed ones included).
export type ContractVersionChange = {
  requirement_id: string;
  change_type: VersionChangeType;
  from_version: string | null;
  to_version: string | null;
  old_text: string | null;
  new_text: string | null;
};

// Week 7: a reviewed finding/test whose requirement changed after the decision.
export type ContractTraceFlag = {
  item_type: "finding" | "test_case";
  item_id: string;
  requirement_id: string | null;
  reason:
    | "requirement_removed"
    | "related_requirement_removed"
    | "evidence_no_longer_in_text"
    | "not_reproduced_after_change"
    | "requirement_modified";
  detail: string;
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
      version?: VersionChangeType | null;
    }
  >;
  version_changes?: ContractVersionChange[];
  trace_flags?: ContractTraceFlag[];
  runs: {
    detection: ContractRun | null;
    testgen: ContractRun | null;
  };
};
