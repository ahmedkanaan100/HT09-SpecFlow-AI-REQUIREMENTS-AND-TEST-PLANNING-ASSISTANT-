export type Tab =
  | "upload"
  | "requirements"
  | "findings"
  | "traceability";

export type ReviewStatus =
  | "pending"
  | "accepted"
  | "rejected";

export type IssueType =
  | "Ambiguity"
  | "Missing Measure"
  | "Duplicate Meaning"
  | "Possible Conflict"
  | "Non-Testable Wording";

export type Requirement = {
  requirement_id: string;
  requirement_text: string;
  source: string;
  version: string;
};

export type TestCase = {
  test_id: string;
  precondition: string;
  action: string;
  expected_result: string;
  linked_requirement_id: string;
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
  test_case: TestCase;
};