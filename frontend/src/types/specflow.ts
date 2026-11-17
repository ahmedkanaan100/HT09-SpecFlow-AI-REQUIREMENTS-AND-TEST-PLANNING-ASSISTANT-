export type Tab =
  | "upload"
  | "requirements"
  | "findings"
  | "traceability"
  | "runs"
  | "assistant";

// UI review states. "rejected" is shown to the reviewer and maps to the
// contract value "not_accepted" (see lib/specflowAdapter.ts). "changed" is set
// when the reviewer edits a finding; "approved" is used for approved tests.
export type ReviewStatus =
  "pending" | "accepted" | "rejected" | "changed" | "approved";

export type IssueType =
  | "Ambiguity"
  | "Missing Measure"
  | "Duplicate Meaning"
  | "Possible Conflict"
  | "Non-Testable Wording";

// Detection outcome per requirement (from Amyn Jiwani's `checks`).
export type DetectionState =
  "no_issues" | "has_findings" | "skipped" | "error" | "not_checked";

export type Requirement = {
  requirement_id: string;
  requirement_text: string;
  source: string;
  version: string;
  // Optional: only present when data comes from the detection API.
  detection_state?: DetectionState;
  detection_label?: string;
  findings_count?: number;
  rejected_claims?: number;
  test_count?: number;
  source_record?: import("./contract").ContractRequirement;
  testgen_label?: string;
  // Week 7: how this requirement changed in the latest revision (badge in the list).
  version_change?: "unchanged" | "modified" | "added" | null;
};

export type TestCase = {
  test_id: string;
  precondition: string;
  action: string;
  expected_result: string;
  linked_requirement_id: string;
  // Optional: richer fields from Amyn Jiwani's test-case contract.
  title?: string;
  preconditions?: string[];
  steps?: string[];
  status?: ReviewStatus;
  linked_finding_id?: string | null;
  // Week 10: values or readings this test chose for itself, pending reviewer confirmation.
  assumptions?: TestAssumption[];
};

export type TestAssumption = {
  kind: "threshold" | "interpretation";
  field: "preconditions" | "expected_result";
  text: string;
};

export type Finding = {
  finding_id: string;
  requirement_id: string;
  requirement_text: string;
  source: string;
  issue_type: IssueType;
  evidence: string;
  confidence: number;
  explanation: string;
  review_status: ReviewStatus;
  // null until a test case has been generated for this finding.
  test_case: TestCase | null; // legacy demo data compatibility
  test_cases?: TestCase[];
  source_record?: import("./contract").ContractRequirement;
  // Optional: from Amyn Jiwani's finding contract.
  evidence_char_start?: number;
  evidence_char_end?: number;
  related_requirement_id?: string | null;
  related_requirement_text?: string;
  model?: string;
  // Week 7: set when the requirement changed after this decision was made.
  rereview_reason?: string;
};

// Where the data on screen came from.
export type DataSource = {
  mode: "api" | "mock";
  label: string;
  detail?: string;
};
