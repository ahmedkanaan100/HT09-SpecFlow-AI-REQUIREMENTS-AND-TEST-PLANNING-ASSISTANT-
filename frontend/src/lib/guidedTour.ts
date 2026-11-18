// Guided demo (Week 12): the tour's steps, written from the workspace the demo run just produced, so every
// number and ID on screen is real. Pure: components/GuidedDemo.tsx renders the steps and moves through the tabs.

import type {
  ContractFinding,
  ContractIssueType,
  ContractWorkspace,
} from "@/types/contract";
import type { Tab } from "@/types/specflow";

export type TourTarget =
  | { kind: "status" }
  | { kind: "pdf"; requirementId: string }
  | { kind: "finding"; findingId: string }
  | { kind: "test"; testId: string }
  | { kind: "traceability"; requirementId: string }
  | { kind: "run"; historyId: number | null }
  | { kind: "assistant" };

export type TourStep = {
  id: string;
  tab: Tab | null; // null: stay where the reviewer is
  title: string;
  body: string;
  target: TourTarget;
};

export type TourRun = {
  workspace: ContractWorkspace;
  filename: string;
  pages: number;
  seconds: number;
  isMock: boolean;
  historyId: number | null;
};

const ISSUE_LABEL: Record<ContractIssueType, string> = {
  ambiguous: "ambiguous wording",
  missing_measure: "a missing measure",
  untestable: "non-testable wording",
  duplicate_meaning: "a duplicate meaning",
  potential_conflict: "a possible conflict",
};

// Quote a requirement as one sentence: no extra full stop after the closing quote; long text is shortened.
export function quoteText(text: string, max = 110): string {
  const short = text.length > max ? `${text.slice(0, max).trimEnd()}…` : text;
  return /[.!?…]$/.test(short) ? `"${short}"` : `"${short}."`;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

// The requirement the tour focuses on: a flagged one located on the PDF (highest-confidence finding first).
export function pickFocus(ws: ContractWorkspace): {
  requirementId: string | null;
  finding: ContractFinding | null;
} {
  const located = new Set(
    ws.requirements
      .filter((r) => r.highlight?.some((h) => h.boxes?.length))
      .map((r) => r.requirement_id),
  );
  const findings = [...ws.findings].sort((a, b) => b.confidence - a.confidence);
  const finding =
    findings.find((f) => located.has(f.requirement_id)) ?? findings[0] ?? null;
  const requirementId =
    finding?.requirement_id ??
    ws.requirements.find((r) => located.has(r.requirement_id))
      ?.requirement_id ??
    ws.requirements[0]?.requirement_id ??
    null;
  return { requirementId, finding };
}

export function buildTour(run: TourRun): TourStep[] {
  const ws = run.workspace;
  const { requirementId, finding } = pickFocus(ws);
  const req = ws.requirements.find((r) => r.requirement_id === requirementId);
  const page = req?.highlight?.find((h) => h.boxes?.length)?.page;
  const test =
    ws.test_cases.find((t) => finding && t.finding_id === finding.finding_id) ??
    ws.test_cases.find((t) => t.requirement_id === requirementId) ??
    null;
  const assumed = test?.assumptions?.length ?? 0;
  const mockNote = run.isMock
    ? " This was the quick run: the offline keyword detector, labelled mock, not the language model."
    : "";

  const steps: TourStep[] = [
    {
      id: "analysis",
      tab: "upload",
      title: "The analysis ran end to end",
      body:
        `SpecFlow read ${run.filename}${run.pages ? ` (${plural(run.pages, "page")})` : ""} and ran every stage in ` +
        `${run.seconds.toFixed(1)} s: extraction found ${plural(ws.requirements.length, "requirement")}, ` +
        `candidate detection paired related ones, detection raised ${plural(ws.findings.length, "finding")} ` +
        `and test generation proposed ${plural(ws.test_cases.length, "test case")}.${mockNote}`,
      target: { kind: "status" },
    },
  ];
  if (requirementId)
    steps.push({
      id: "requirements",
      tab: "requirements",
      title: "Every requirement keeps its source",
      body:
        `Each requirement is listed with where it came from. ${requirementId} is open on the original PDF` +
        `${page ? `, boxed on page ${page}` : ""}: ${quoteText(req?.text ?? "")} ` +
        `Use View on PDF or View extracted source on any requirement to check it yourself.`,
      target: { kind: "pdf", requirementId },
    });
  if (finding)
    steps.push({
      id: "finding",
      tab: "findings",
      title: "A finding, with its evidence",
      body:
        `Detection flagged ${finding.requirement_id} for ${ISSUE_LABEL[finding.issue_type] ?? finding.issue_type}. ` +
        `The quoted evidence ("${finding.evidence_quote}") is highlighted in the requirement, with an explanation ` +
        `and a confidence of ${Math.round(finding.confidence * 100)}%. Nothing is final until you Accept, Reject or Edit it.`,
      target: { kind: "finding", findingId: finding.finding_id },
    });
  if (test)
    steps.push({
      id: "test",
      tab: "findings",
      title: "Test cases, traced to the requirement",
      body:
        `"${test.title}" tests ${test.requirement_id}` +
        (assumed
          ? `. It rests on ${plural(assumed, "assumed value")} the requirement does not state, shown in the amber panel so you can confirm or correct them.`
          : ", with preconditions, steps and an expected result.") +
        ` Approve test, Edit test or Reject test: generated tests are proposals.`,
      target: { kind: "test", testId: test.test_case_id },
    });
  if (requirementId)
    steps.push({
      id: "traceability",
      tab: "traceability",
      title: "Everything in one matrix",
      body:
        `Traceability links each of the ${plural(ws.requirements.length, "requirement")} to its findings and tests, ` +
        `including requirements with no issues, so you can see coverage at a glance. Export JSON saves the full ` +
        `report, with the model and prompt versions behind it.`,
      target: { kind: "traceability", requirementId },
    });
  steps.push(
    {
      id: "runs",
      tab: "runs",
      title: "What just happened, stage by stage",
      body:
        `Live Runs records every analysis: each stage, who built it and how long it took, from extraction in the ` +
        `backend to the results appearing in your browser. ${run.isMock ? "On a live run" : "Here"}, detection and ` +
        `test generation are model calls, so they take most of the time.`,
      target: { kind: "run", historyId: run.historyId },
    },
    {
      id: "assistant",
      tab: null,
      title: "Ask me anything",
      body:
        `That's the tour. I stay in this corner on every tab: ask how to do something, or about this workspace, ` +
        `for example "Which findings are still pending?". I only read; every decision stays yours.`,
      target: { kind: "assistant" },
    },
  );
  return steps;
}

// CSS selector for a step's target. Traceability rows carry no requirement attribute, so that one is matched by
// text in the component; every other target has a unique attribute.
export function targetSelector(target: TourTarget): string | null {
  switch (target.kind) {
    case "status":
      return '[role="status"]';
    case "pdf":
      return `details[data-tour="pdf-view"][data-requirement-id="${target.requirementId}"]`;
    case "finding":
      return `[data-finding-id="${target.findingId}"]`;
    case "test":
      return `[data-test-id="${target.testId}"]`;
    case "traceability":
      return '[data-testid="traceability-row"]';
    case "run":
      return target.historyId === null
        ? "[data-run-id]"
        : `[data-run-id="${target.historyId}"]`;
    case "assistant":
      return '[data-tour="assistant-chat"]';
  }
}
