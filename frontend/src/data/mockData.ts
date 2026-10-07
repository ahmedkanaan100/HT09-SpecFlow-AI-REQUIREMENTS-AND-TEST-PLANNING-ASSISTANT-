import type { Finding, Requirement } from "@/types/specflow";

export const requirements: Requirement[] = [
  {
    requirement_id: "REQ-001",
    requirement_text: "The system should respond quickly.",
    source: "sample_requirements.docx · Paragraph 3",
    version: "v1",
  },
  {
    requirement_id: "REQ-002",
    requirement_text: "The interface should be user-friendly.",
    source: "sample_requirements.docx · Paragraph 5",
    version: "v1",
  },
  {
    requirement_id: "REQ-003",
    requirement_text: "The system shall keep audit logs for 30 days.",
    source: "sample_requirements.docx · Paragraph 8",
    version: "v1",
  },
  {
    requirement_id: "REQ-004",
    requirement_text: "The system shall delete all logs after 7 days.",
    source: "sample_requirements.docx · Paragraph 9",
    version: "v1",
  },
  {
    requirement_id: "REQ-005",
    requirement_text:
      "Users shall be able to reset their password by email.",
    source: "sample_requirements.docx · Paragraph 12",
    version: "v1",
  },
  {
    requirement_id: "REQ-006",
    requirement_text:
      "The system shall provide email-based password recovery.",
    source: "sample_requirements.docx · Paragraph 13",
    version: "v1",
  },
];

export const initialFindings: Finding[] = [
  {
    finding_id: "F-001",
    requirement_id: "REQ-001",
    requirement_text: "The system should respond quickly.",
    source: "sample_requirements.docx · Paragraph 3",
    issue_type: "Ambiguity",
    evidence: "quickly",
    confidence: 0.92,
    explanation:
      'The word "quickly" is ambiguous because it does not define an exact response-time expectation.',
    review_status: "pending",
    test_case: {
      test_id: "TC-001",
      precondition:
        "The system is operational and a response-time threshold has been approved.",
      action: "Submit a valid user request.",
      expected_result:
        "The system responds within the approved response-time threshold.",
      linked_requirement_id: "REQ-001",
    },
  },
  {
    finding_id: "F-002",
    requirement_id: "REQ-001",
    requirement_text: "The system should respond quickly.",
    source: "sample_requirements.docx · Paragraph 3",
    issue_type: "Missing Measure",
    evidence: "quickly",
    confidence: 0.95,
    explanation:
      "The requirement does not provide a measurable maximum response time.",
    review_status: "pending",
    test_case: {
      test_id: "TC-002",
      precondition:
        "A measurable maximum response time has been defined.",
      action: "Measure the response time for a valid request.",
      expected_result:
        "The measured response time does not exceed the defined maximum.",
      linked_requirement_id: "REQ-001",
    },
  },
  {
    finding_id: "F-003",
    requirement_id: "REQ-002",
    requirement_text: "The interface should be user-friendly.",
    source: "sample_requirements.docx · Paragraph 5",
    issue_type: "Non-Testable Wording",
    evidence: "user-friendly",
    confidence: 0.9,
    explanation:
      'The term "user-friendly" cannot be objectively tested without a defined usability criterion.',
    review_status: "pending",
    test_case: {
      test_id: "TC-003",
      precondition:
        "A measurable usability criterion has been defined.",
      action: "Conduct the defined usability evaluation.",
      expected_result:
        "The interface satisfies the approved usability criterion.",
      linked_requirement_id: "REQ-002",
    },
  },
  {
    finding_id: "F-004",
    requirement_id: "REQ-003",
    requirement_text:
      "The system shall keep audit logs for 30 days.",
    source: "sample_requirements.docx · Paragraphs 8-9",
    issue_type: "Possible Conflict",
    evidence: "30 days",
    confidence: 0.88,
    explanation:
      "This requirement may conflict with REQ-004, which states that all logs must be deleted after 7 days.",
    review_status: "pending",
    test_case: {
      test_id: "TC-004",
      precondition:
        "The approved audit-log retention policy has been clarified.",
      action:
        "Create an audit log and evaluate its retention period.",
      expected_result:
        "The audit log is retained for the approved retention period.",
      linked_requirement_id: "REQ-003",
    },
  },
  {
    finding_id: "F-005",
    requirement_id: "REQ-004",
    requirement_text:
      "The system shall delete all logs after 7 days.",
    source: "sample_requirements.docx · Paragraphs 8-9",
    issue_type: "Possible Conflict",
    evidence: "7 days",
    confidence: 0.88,
    explanation:
      "This requirement may conflict with REQ-003, which requires audit logs to be kept for 30 days.",
    review_status: "pending",
    test_case: {
      test_id: "TC-005",
      precondition:
        "The approved log-deletion policy has been clarified.",
      action:
        "Create a log and monitor it until the approved deletion time.",
      expected_result:
        "The log is deleted according to the approved retention policy.",
      linked_requirement_id: "REQ-004",
    },
  },
  {
    finding_id: "F-006",
    requirement_id: "REQ-005",
    requirement_text:
      "Users shall be able to reset their password by email.",
    source: "sample_requirements.docx · Paragraphs 12-13",
    issue_type: "Duplicate Meaning",
    evidence: "reset their password by email",
    confidence: 0.94,
    explanation:
      "REQ-005 and REQ-006 appear to describe the same email-based password recovery capability.",
    review_status: "pending",
    test_case: {
      test_id: "TC-006",
      precondition:
        "A registered user has access to the email address linked to the account.",
      action: "Request an email-based password reset.",
      expected_result:
        "The system sends password-recovery instructions to the registered email address.",
      linked_requirement_id: "REQ-005",
    },
  },
];