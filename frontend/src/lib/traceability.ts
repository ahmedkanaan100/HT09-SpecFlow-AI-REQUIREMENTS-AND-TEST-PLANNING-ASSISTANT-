import type { ContractWorkspace } from "../types/contract";
import type { Finding, Requirement, TestCase } from "../types/specflow";

export function traceabilityRows(
  requirements: Requirement[],
  findings: Finding[],
  tests: TestCase[],
) {
  return requirements.map((requirement) => {
    const linkedFindings = findings.filter(
      (f) =>
        f.requirement_id === requirement.requirement_id ||
        f.related_requirement_id === requirement.requirement_id,
    );
    const findingIds = new Set(linkedFindings.map((f) => f.finding_id));
    const linkedTests = tests.filter(
      (t) =>
        t.linked_requirement_id === requirement.requirement_id ||
        (t.linked_finding_id && findingIds.has(t.linked_finding_id)),
    );
    return { requirement, findings: linkedFindings, tests: linkedTests };
  });
}

export function testExcluded(test: TestCase, findings: Finding[]) {
  return (
    test.status === "rejected" ||
    findings.some(
      (f) =>
        f.finding_id === test.linked_finding_id &&
        f.review_status === "rejected",
    )
  );
}

// Keep the agreed requirement/finding/test shapes intact. Report metadata and
// cross-reference lists live in an explicit, versioned report envelope.
export function buildTraceabilityReport(
  workspace: ContractWorkspace,
  exportedAt = new Date().toISOString(),
) {
  // Week 7 revisions: a reviewed finding (and its tests) is kept when its requirement is
  // removed, flagged for re-review, so the decision stays in the audit trail. Those records
  // no longer belong to any current requirement, so they go in `archived`, not the live matrix.
  const current = new Set(workspace.requirements.map((r) => r.requirement_id));
  const isCurrentFinding = (f: ContractWorkspace["findings"][number]) =>
    current.has(f.requirement_id) &&
    (!f.related_requirement_id || current.has(f.related_requirement_id));
  const liveFindings = workspace.findings.filter(isCurrentFinding);
  const liveFindingIds = new Set(liveFindings.map((f) => f.finding_id));
  const isCurrentTest = (t: ContractWorkspace["test_cases"][number]) =>
    current.has(t.requirement_id) &&
    (!t.finding_id || liveFindingIds.has(t.finding_id));
  const archivedFindings = workspace.findings.filter((f) => !isCurrentFinding(f));
  const archivedTests = workspace.test_cases.filter((t) => !isCurrentTest(t));
  workspace = {
    ...workspace,
    findings: liveFindings,
    test_cases: workspace.test_cases.filter(isCurrentTest),
  };
  const archived =
    archivedFindings.length || archivedTests.length
      ? {
          archived: {
            findings: archivedFindings,
            test_cases: archivedTests,
            trace_flags: workspace.trace_flags ?? [],
          },
        }
      : {};
  return {
    ...archived,
    report_schema_version: "1.0.0",
    schema_version: workspace.schema_version,
    exported_at: exportedAt,
    provenance: {
      detection: workspace.runs.detection,
      testgen: workspace.runs.testgen,
      validation_mode: !workspace.runs.detection
        ? "not_run"
        : workspace.runs.detection.is_mock
          ? "offline_mock"
          : "live_model",
    },
    requirements: workspace.requirements,
    findings: workspace.findings,
    test_cases: workspace.test_cases,
    checks: workspace.checks,
    testgen_checks: workspace.testgen_checks,
    traceability: workspace.requirements.map((r) => {
      const findings = workspace.findings.filter(
        (f) =>
          f.requirement_id === r.requirement_id ||
          f.related_requirement_id === r.requirement_id,
      );
      const fids = new Set(findings.map((f) => f.finding_id));
      const tests = workspace.test_cases.filter(
        (t) =>
          t.requirement_id === r.requirement_id ||
          (t.finding_id && fids.has(t.finding_id)),
      );
      return {
        requirement_id: r.requirement_id,
        detection:
          workspace.requirement_status[r.requirement_id]?.detection ?? null,
        testgen:
          workspace.requirement_status[r.requirement_id]?.testgen ?? null,
        finding_ids: findings.map((f) => f.finding_id),
        test_case_ids: tests.map((t) => t.test_case_id),
        eligible_test_case_ids: tests
          .filter(
            (t) =>
              t.status !== "not_accepted" &&
              !workspace.findings.some(
                (f) =>
                  f.finding_id === t.finding_id && f.status === "not_accepted",
              ),
          )
          .map((t) => t.test_case_id),
      };
    }),
  };
}
