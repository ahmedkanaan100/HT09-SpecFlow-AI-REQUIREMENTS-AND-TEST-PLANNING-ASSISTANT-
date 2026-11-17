// Maps Amyn Jiwani's contract shapes (types/contract.ts) to the UI types the
// components already use (types/specflow.ts), so the interface did not need a
// redesign. All contract-specific knowledge lives here.

import type {
  ContractFinding,
  ContractIssueType,
  ContractRequirement,
  ContractRun,
  ContractStatus,
  ContractTestCase,
  ContractWorkspace,
} from "@/types/contract";
import type {
  DataSource,
  DetectionState,
  Finding,
  IssueType,
  Requirement,
  ReviewStatus,
  TestCase,
} from "@/types/specflow";

const ISSUE_LABELS: Record<ContractIssueType, IssueType> = {
  ambiguous: "Ambiguity",
  missing_measure: "Missing Measure",
  untestable: "Non-Testable Wording",
  duplicate_meaning: "Duplicate Meaning",
  potential_conflict: "Possible Conflict",
};

export function toIssueType(issueType: ContractIssueType): IssueType {
  return ISSUE_LABELS[issueType] ?? "Ambiguity";
}

export function toReviewStatus(
  status: ContractStatus | undefined,
): ReviewStatus {
  if (status === "not_accepted") {
    return "rejected";
  }

  if (status === "accepted" || status === "changed" || status === "approved") {
    return status;
  }

  return "pending";
}

export function toContractStatus(status: ReviewStatus): ContractStatus {
  return status === "rejected" ? "not_accepted" : status;
}

export function formatSource(
  requirement: ContractRequirement | undefined,
): string {
  if (!requirement) {
    return "Source unavailable";
  }

  const doc = `${requirement.source_doc || "Unknown document"}${requirement.version ? ` · ${requirement.version}` : ""}`;
  const section = requirement.page_section;

  if (
    section !== undefined &&
    section !== null &&
    section !== "" &&
    section !== "n/a"
  ) {
    return `${doc} · ${typeof section === "number" ? `Page ${section}` : section}`;
  }

  if (
    typeof requirement.char_start === "number" &&
    typeof requirement.char_end === "number"
  ) {
    return `${doc} · chars ${requirement.char_start}–${requirement.char_end}`;
  }

  return doc;
}

export function toTestCase(test: ContractTestCase): TestCase {
  return {
    test_id: test.test_case_id,
    precondition: test.preconditions.length
      ? test.preconditions.join("; ")
      : "None",
    action: test.steps.join(" → "),
    expected_result: test.expected_result,
    linked_requirement_id: test.requirement_id,
    title: test.title,
    preconditions: test.preconditions,
    steps: test.steps,
    status: toReviewStatus(test.status),
    linked_finding_id: test.finding_id,
    assumptions: (test.assumptions ?? []).map((a) => ({
      kind: a.kind,
      field: a.field,
      text: a.text,
    })),
  };
}

/** Tests whose expected result or setup rests on a value the requirement never gave. */
export function assumptionCount(workspace: ContractWorkspace) {
  let tests = 0;
  let thresholds = 0;
  let interpretations = 0;

  for (const test of workspace.test_cases) {
    const found = test.assumptions ?? [];
    if (found.length === 0) continue;
    tests += 1;
    for (const a of found) {
      if (a.kind === "threshold") thresholds += 1;
      else interpretations += 1;
    }
  }

  return { tests, thresholds, interpretations };
}

function detectionState(
  workspace: ContractWorkspace,
  requirementId: string,
): {
  state: DetectionState;
  label: string;
  findings: number;
  rejected: number;
} {
  const check = workspace.requirement_status[requirementId]?.detection;

  if (!check) {
    return {
      state: "not_checked",
      label: "Not checked yet",
      findings: 0,
      rejected: 0,
    };
  }

  const rejected = check.rejected_count ?? 0;

  if (check.status === "checked") {
    // Pair findings belong to both requirements, so count from the findings list.
    const findings = workspace.findings.filter(
      (finding) =>
        finding.requirement_id === requirementId ||
        finding.related_requirement_id === requirementId,
    ).length;

    return findings === 0
      ? {
          state: "no_issues",
          label: "Checked · no issues found",
          findings,
          rejected,
        }
      : {
          state: "has_findings",
          label: `${findings} finding${findings === 1 ? "" : "s"}`,
          findings,
          rejected,
        };
  }

  if (check.status === "skipped_heading") {
    return {
      state: "skipped",
      label: "Skipped · heading",
      findings: 0,
      rejected,
    };
  }

  if (check.status === "skipped_empty") {
    return {
      state: "skipped",
      label: "Skipped · empty text",
      findings: 0,
      rejected,
    };
  }

  if (check.status === "invalid_input") {
    return { state: "error", label: "Invalid input", findings: 0, rejected };
  }

  return { state: "error", label: "Detection error", findings: 0, rejected };
}

export function toRequirements(workspace: ContractWorkspace): Requirement[] {
  return workspace.requirements.map((requirement) => {
    const status = detectionState(workspace, requirement.requirement_id);

    return {
      requirement_id: requirement.requirement_id,
      requirement_text: requirement.text ?? "",
      source: formatSource(requirement),
      version: requirement.version || "Unspecified",
      source_record: requirement,
      testgen_label:
        workspace.requirement_status[requirement.requirement_id]?.testgen
          ?.status ?? "Not generated",
      detection_state: status.state,
      detection_label: status.label,
      findings_count: status.findings,
      rejected_claims: status.rejected,
      test_count: workspace.test_cases.filter(
        (test) => test.requirement_id === requirement.requirement_id,
      ).length,
      version_change:
        (workspace.requirement_status[requirement.requirement_id]?.version as
          | "unchanged"
          | "modified"
          | "added"
          | null
          | undefined) ?? null,
    };
  });
}

export function toFindings(workspace: ContractWorkspace): Finding[] {
  // Index related records once; findings and tests can then be joined without
  // repeated scans while the reviewer switches between requirements.
  const requirementsById = new Map(
    workspace.requirements.map((requirement) => [
      requirement.requirement_id,
      requirement,
    ]),
  );

  const reasons = rereviewReasons(workspace);

  return workspace.findings.map((finding: ContractFinding) => {
    const requirement = requirementsById.get(finding.requirement_id);
    const related = finding.related_requirement_id
      ? requirementsById.get(finding.related_requirement_id)
      : undefined;
    const tests = workspace.test_cases.filter(
      (test) => test.finding_id === finding.finding_id,
    );

    return {
      finding_id: finding.finding_id,
      requirement_id: finding.requirement_id,
      requirement_text: requirement?.text ?? finding.evidence_quote,
      source: formatSource(requirement),
      issue_type: toIssueType(finding.issue_type),
      evidence: finding.evidence_quote,
      confidence: finding.confidence,
      explanation: finding.explanation,
      review_status: toReviewStatus(finding.status),
      test_case: tests[0] ? toTestCase(tests[0]) : null,
      test_cases: tests.map(toTestCase),
      source_record: requirement,
      evidence_char_start: finding.evidence_char_start,
      evidence_char_end: finding.evidence_char_end,
      related_requirement_id: finding.related_requirement_id,
      related_requirement_text: related?.text,
      model: finding.model,
      rereview_reason: reasons.get(`finding:${finding.finding_id}`),
    };
  });
}

const REREVIEW_LABELS: Record<string, string> = {
  requirement_removed: "Requirement removed in the latest revision",
  related_requirement_removed: "Related requirement removed in the latest revision",
  evidence_no_longer_in_text: "Evidence no longer appears in the revised requirement",
  not_reproduced_after_change: "Not re-detected after the requirement changed",
  requirement_modified: "Requirement modified after this decision",
};

function rereviewReasons(workspace: ContractWorkspace) {
  const reasons = new Map<string, string>();

  for (const flag of workspace.trace_flags ?? []) {
    reasons.set(
      `${flag.item_type}:${flag.item_id}`,
      REREVIEW_LABELS[flag.reason] ?? flag.reason,
    );
  }

  return reasons;
}

function describeRun(run: ContractRun | null): string | undefined {
  if (!run) {
    return undefined;
  }

  const model = run.is_mock
    ? "offline mock (no LLM)"
    : (run.model ?? "unknown model");
  const finished = run.finished_at
    ? ` · ${run.finished_at.replace("T", " ").replace("Z", " UTC")}`
    : "";

  return `${model} · ${run.prompt_version ?? ""}${finished}`;
}

export function toDataSource(workspace: ContractWorkspace): DataSource {
  const run = workspace.runs.detection;

  if (!run) {
    return {
      mode: "api",
      label: "Detection API connected",
      detail: "No document analysed yet",
    };
  }

  return {
    mode: "api",
    label: run.is_mock
      ? "Live API · mock detection"
      : "Live API · LLM detection",
    detail: describeRun(run),
  };
}
