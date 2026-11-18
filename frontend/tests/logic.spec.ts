import { analysisGaps } from "../src/lib/analysisFeedback";
import { test, expect } from "@playwright/test";
import {
  traceabilityRows,
  buildTraceabilityReport,
  testExcluded,
} from "../src/lib/traceability";
import {
  toFindings,
  toRequirements,
  toTestCase,
} from "../src/lib/specflowAdapter";
import { evidenceParts } from "../src/lib/sourceHighlight";
import { hasPdfBoxes, pdfViewState, scaleBox } from "../src/lib/pdfHighlight";
import {
  buildTour,
  pickFocus,
  quoteText,
  targetSelector,
} from "../src/lib/guidedTour";
import { reflow } from "../src/lib/textFormat";
import type { SourceDocument } from "../src/lib/specflowApi";
import type { ContractRequirement } from "../src/types/contract";
import type {
  ContractWorkspace,
  ContractFinding,
  ContractTestCase,
} from "../src/types/contract";

function workspace(): ContractWorkspace {
  const finding: ContractFinding = {
    finding_id: "F1",
    requirement_id: "R1",
    related_requirement_id: "R2",
    issue_type: "potential_conflict",
    evidence_quote: "logs",
    evidence_char_start: 22,
    evidence_char_end: 26,
    confidence: 0.8,
    explanation: "Conflicting retention policies",
    status: "accepted",
  };
  const base: ContractTestCase = {
    test_case_id: "T1",
    requirement_id: "R1",
    finding_id: "F1",
    title: "Retention boundary",
    preconditions: [],
    steps: ["Create one log entry"],
    expected_result: "1 log is retained",
    status: "approved",
  };
  return {
    schema_version: "1.0.0",
    requirements: [
      {
        requirement_id: "R1",
        text: "The system shall keep logs.",
        version: "v1",
      },
      { requirement_id: "R2", text: "The system shall delete logs." },
      { requirement_id: "R3", text: "The system shall encrypt data." },
      { requirement_id: "R4", text: "" },
    ],
    findings: [finding],
    test_cases: [
      base,
      { ...base, test_case_id: "T2", status: "pending" },
      { ...base, test_case_id: "T3", requirement_id: "R3", finding_id: null },
    ],
    checks: [],
    testgen_checks: [],
    requirement_status: {},
    runs: { detection: null, testgen: null },
  };
}

test("matrix includes clean/unchecked requirements, every test and both pair members", () => {
  const ws = workspace();
  const rows = traceabilityRows(
    toRequirements(ws),
    toFindings(ws),
    ws.test_cases.map(toTestCase),
  );
  expect(rows).toHaveLength(4);
  expect(rows[0].tests.map((t) => t.test_id)).toEqual(["T1", "T2"]);
  expect(rows[1].tests.map((t) => t.test_id)).toEqual(["T1", "T2"]);
  expect(rows[2].findings).toEqual([]);
  expect(rows[2].tests[0].test_id).toBe("T3");
  expect(rows[3].tests).toEqual([]);
  expect(toFindings(ws)[0].test_cases).toHaveLength(2);
});

test("report preserves contracts, direct tests, review decisions and source locations", () => {
  const ws = workspace();
  ws.requirements[0] = {
    ...ws.requirements[0],
    source_text: "The system shall keep logs.",
    page: 2,
    char_start: 40,
    char_end: 66,
  };
  const report = buildTraceabilityReport(ws, "2026-11-04T15:00:00Z");
  expect(report.requirements).toEqual(ws.requirements);
  expect(report.test_cases).toEqual(ws.test_cases);
  expect(report.findings).toEqual(ws.findings);
  expect(report.traceability[2].test_case_ids).toEqual(["T3"]);
  expect(report.traceability[3].test_case_ids).toEqual([]);
  expect(report.provenance.validation_mode).toBe("not_run");
});

test("rejected tests and rejected finding tests remain visible but are excluded from eligible coverage", () => {
  const ws = workspace();
  ws.findings[0].status = "not_accepted";
  ws.test_cases[2].status = "not_accepted";
  expect(
    buildTraceabilityReport(ws).traceability.map(
      (r) => r.eligible_test_case_ids,
    ),
  ).toEqual([[], [], [], []]);
  expect(testExcluded(toTestCase(ws.test_cases[0]), toFindings(ws))).toBe(true);
  expect(buildTraceabilityReport(ws).test_cases).toHaveLength(3);
});

test("mock/live provenance follows the recorded run rather than the API connection", () => {
  const ws = workspace();
  ws.runs.detection = {
    run_id: "run-1",
    kind: "detection",
    model: "mock-heuristic",
    is_mock: true,
    started_at: null,
    finished_at: null,
    input_label: "fixture",
    prompt_version: "detect_v1",
    stats: {},
  };
  expect(buildTraceabilityReport(ws).provenance.validation_mode).toBe(
    "offline_mock",
  );
  ws.runs.detection.is_mock = false;
  expect(buildTraceabilityReport(ws).provenance.validation_mode).toBe(
    "live_model",
  );
});

test("source evidence handles Unicode code points and selects the supplied occurrence", () => {
  expect(evidenceParts("🔔 quickly then quickly", "quickly", 15, 22)).toEqual({
    before: "🔔 quickly then ",
    quote: "quickly",
    after: "",
    matched: true,
  });
  expect(evidenceParts("🔔 quickly", "quickly", 2, 9).matched).toBe(true);
});

test("incorrect offsets use an exact quote fallback and never invent a source match", () => {
  expect(evidenceParts("The display is fast", "fast", 0, 4).before).toBe(
    "The display is ",
  );
  expect(
    evidenceParts("source fragment", "restored lead-in", 0, 8).matched,
  ).toBe(false);
  expect(evidenceParts("source fragment", "", 0, 0).matched).toBe(false);
});

test("revision: findings and tests on a removed requirement move to the archived section", () => {
  const ws = workspace();
  // R2 removed by a revision; F1 (pair R1~R2) and its tests T1/T2 are kept and flagged for re-review.
  ws.requirements = ws.requirements.filter((r) => r.requirement_id !== "R2");
  ws.trace_flags = [
    {
      item_type: "finding",
      item_id: "F1",
      requirement_id: "R2",
      reason: "related_requirement_removed",
      detail: "R2 removed",
    },
  ];
  const report = buildTraceabilityReport(ws, "2026-11-04T15:00:00Z");
  expect(report.findings).toEqual([]);
  expect(report.test_cases.map((t) => t.test_case_id)).toEqual(["T3"]);
  expect(report.archived?.findings.map((f) => f.finding_id)).toEqual(["F1"]);
  expect(report.archived?.test_cases.map((t) => t.test_case_id)).toEqual([
    "T1",
    "T2",
  ]);
  expect(report.archived?.trace_flags).toHaveLength(1);
  expect(report.traceability.every((row) => row.finding_ids.length === 0)).toBe(
    true,
  );
  // No revision, no archived section: the report shape is unchanged.
  expect("archived" in buildTraceabilityReport(workspace())).toBe(false);
});

test("test assumptions survive the adapter so the reviewer sees them", () => {
  const ws = workspace();
  ws.test_cases[0] = {
    ...ws.test_cases[0],
    assumptions: [
      { kind: "threshold", field: "expected_result", text: "1 log" },
    ],
  };
  expect(toTestCase(ws.test_cases[0]).assumptions).toEqual([
    { kind: "threshold", field: "expected_result", text: "1 log" },
  ]);
  expect(toFindings(ws)[0].test_cases?.[0].assumptions).toHaveLength(1);
});

test("partial or failed pipeline outcomes remain distinct from successful completion", () => {
  const ws = workspace();
  ws.checks = [
    {
      check_key: "R1",
      kind: "requirement",
      status: "error",
      findings_count: 0,
      rejected_count: 0,
      detail: "timeout",
    },
  ];
  ws.testgen_checks = [
    {
      requirement_id: "R2",
      status: "partial",
      tests_count: 1,
      rejected_count: 1,
      detail: "missing test",
    },
  ];
  expect(analysisGaps(ws)).toEqual({
    detection: 1,
    generation: 1,
    text: "1 detection check(s) failed; test generation incomplete for 1 requirement(s)",
  });
  ws.checks = [];
  ws.testgen_checks[0].status = "skipped_reviewed";
  expect(analysisGaps(ws).text).toBe("");
});

// PDF highlighting: only draw on the PDF the requirement came from, at the right scale.
function pdfRecord(): ContractRequirement {
  return {
    requirement_id: "R9",
    text: "The system shall log events.",
    source_doc: "spec_v1.pdf",
    doc_id: "spec",
    version: "v1",
    highlight: [
      {
        page: 1,
        char_start: 90,
        char_end: 100,
        page_char_start: 90,
        page_char_end: 100,
        boxes: [[72, 700, 300, 712]],
      },
      {
        page: 2,
        char_start: 100,
        char_end: 120,
        page_char_start: 0,
        page_char_end: 20,
        boxes: [
          [72, 60, 200, 72],
          [72, 80, 150, 92],
        ],
      },
    ],
  };
}
function pdfDoc(over: Partial<SourceDocument> = {}): SourceDocument {
  return {
    available: true,
    has_text: true,
    has_file: true,
    matches_workspace: true,
    text_url: "/api/document",
    file_url: "/api/document/file",
    filename: "spec_v1.pdf",
    media_type: "application/pdf",
    format: ".pdf",
    source_doc: "spec_v1.pdf",
    doc_id: "spec",
    version: "v1",
    pages: [
      { page: 1, char_start: 0, char_end: 100, width: 612, height: 792 },
      { page: 2, char_start: 100, char_end: 200, width: 612, height: 792 },
    ],
    ...over,
  };
}

test("a requirement spanning two pages is drawn on both, in PDF points", () => {
  const view = pdfViewState(pdfRecord(), pdfDoc());
  expect(view.kind).toBe("ready");
  if (view.kind !== "ready") return;
  expect(view.pages.map((p) => [p.page, p.boxes.length])).toEqual([
    [1, 1],
    [2, 2],
  ]);
  expect(view.pages[0].boxes[0]).toEqual({
    left: 72,
    top: 700,
    width: 228,
    height: 12,
  });
  // half-size rendering halves the box; padding is added in pixels
  expect(scaleBox(view.pages[0].boxes[0], 612, 306, 0)).toEqual({
    left: 36,
    top: 350,
    width: 114,
    height: 6,
  });
  expect(
    scaleBox({ left: 10, top: 10, width: 10, height: 10 }, 100, 100, 2),
  ).toEqual({ left: 8, top: 8, width: 14, height: 14 });
});

test("boxes are never drawn on a document the requirement did not come from", () => {
  const rec = pdfRecord();
  expect(pdfViewState(rec, pdfDoc({ version: "v2" })).kind).toBe("unavailable");
  expect(pdfViewState(rec, pdfDoc({ doc_id: "other" })).kind).toBe(
    "unavailable",
  );
  expect(
    pdfViewState(rec, pdfDoc({ has_file: false, file_url: null })).kind,
  ).toBe("unavailable");
  expect(
    pdfViewState(
      rec,
      pdfDoc({ media_type: "text/plain; charset=utf-8", format: ".txt" }),
    ).kind,
  ).toBe("unavailable");
  expect(
    pdfViewState(rec, {
      available: false,
      has_text: false,
      has_file: false,
      matches_workspace: false,
      text_url: null,
      file_url: null,
    }).kind,
  ).toBe("unavailable");
  expect(pdfViewState(rec, pdfDoc({ pages: [] })).kind).toBe("unavailable");
});

test("text sources offer no PDF view", () => {
  const rec = pdfRecord();
  rec.highlight = [
    {
      page: null,
      char_start: 0,
      char_end: 5,
      page_char_start: null,
      page_char_end: null,
      boxes: null,
    },
  ];
  expect(hasPdfBoxes(rec)).toBe(false);
  expect(hasPdfBoxes(undefined)).toBe(false);
  expect(hasPdfBoxes(pdfRecord())).toBe(true);
  expect(pdfViewState(rec, pdfDoc()).kind).toBe("unavailable");
});

// Guided demo: the tour is written from the run that just happened and focuses on a flagged requirement on the PDF.
function tourWorkspace(): ContractWorkspace {
  const ws = workspace();
  ws.requirements = ws.requirements.map((r, i) => ({
    ...r,
    highlight:
      i === 1
        ? [
            {
              page: 2,
              char_start: 0,
              char_end: 5,
              page_char_start: 0,
              page_char_end: 5,
              boxes: [[72, 100, 200, 112]],
            },
          ]
        : [],
  }));
  return ws;
}

test("the tour focuses on a flagged requirement located on the PDF, with real numbers", () => {
  const ws = tourWorkspace();
  // F1 (R1, not on the PDF) is more confident, but F2 on R2 can be shown on the PDF, so the tour uses R2.
  ws.findings = [
    { ...ws.findings[0], confidence: 0.99 },
    {
      ...ws.findings[0],
      finding_id: "F2",
      requirement_id: "R2",
      related_requirement_id: null,
      issue_type: "missing_measure",
      evidence_quote: "delete",
      confidence: 0.6,
    },
  ];
  ws.test_cases = [
    ...ws.test_cases,
    {
      ...ws.test_cases[0],
      test_case_id: "T2",
      requirement_id: "R2",
      finding_id: "F2",
      title: "Logs are deleted",
    },
  ];
  expect(pickFocus(ws)).toEqual({
    requirementId: "R2",
    finding: ws.findings[1],
  });
  const steps = buildTour({
    workspace: ws,
    filename: "spec.pdf",
    pages: 2,
    seconds: 37.2,
    isMock: false,
    historyId: 4,
  });
  expect(steps.map((s) => s.id)).toEqual([
    "analysis",
    "requirements",
    "finding",
    "test",
    "traceability",
    "runs",
    "assistant",
  ]);
  expect(steps[0].body).toContain(
    `extraction found ${ws.requirements.length} requirements`,
  );
  expect(steps[0].body).toContain("37.2 s");
  expect(steps[0].body).not.toContain("mock");
  expect(steps[1].body).toContain(
    "R2 is open on the original PDF, boxed on page 2",
  );
  expect(steps[2].body).toContain("a missing measure");
  expect(steps[2].target).toEqual({ kind: "finding", findingId: "F2" });
  expect(steps[3].target).toEqual({ kind: "test", testId: "T2" });
  expect(steps[5].target).toEqual({ kind: "run", historyId: 4 });
});

test("a quick (mock) demo says so, and every target has a selector", () => {
  const steps = buildTour({
    workspace: tourWorkspace(),
    filename: "spec.pdf",
    pages: 2,
    seconds: 0.4,
    isMock: true,
    historyId: null,
  });
  expect(steps[0].body).toContain("labelled mock");
  for (const step of steps) expect(targetSelector(step.target)).toBeTruthy();
  expect(targetSelector({ kind: "pdf", requirementId: "R1" })).toBe(
    'details[data-tour="pdf-view"][data-requirement-id="R1"]',
  );
  expect(targetSelector({ kind: "run", historyId: null })).toBe(
    "[data-run-id]",
  );
});

test("an empty workspace still gives a short, valid tour", () => {
  const ws = workspace();
  ws.requirements = [];
  ws.findings = [];
  ws.test_cases = [];
  const steps = buildTour({
    workspace: ws,
    filename: "x.pdf",
    pages: 0,
    seconds: 1,
    isMock: true,
    historyId: null,
  });
  expect(steps.map((s) => s.id)).toEqual(["analysis", "runs", "assistant"]);
});

test("assistant answers reflow wrapped guide lines but keep paragraphs and lists", () => {
  expect(reflow("flagged so you\ncan check.\n\nNext:\n- one\n- two")).toBe(
    "flagged so you can check.\n\nNext:\n- one\n- two",
  );
  expect(
    reflow(
      "Run #2:\n- Extract: 3 ms\n- UI render: 19 ms\nTotals: 17 requirements",
    ),
  ).toBe(
    "Run #2:\n- Extract: 3 ms\n- UI render: 19 ms\nTotals: 17 requirements",
  );
  expect(reflow("- set\n  SPECFLOW_ASSISTANT=on\n- next")).toBe(
    "- set SPECFLOW_ASSISTANT=on\n- next",
  );
  expect(quoteText("The dashboard shall load quickly.")).toBe(
    '"The dashboard shall load quickly."',
  );
  expect(quoteText("No full stop")).toBe('"No full stop."');
  expect(quoteText("x".repeat(200), 10)).toBe(`"${"x".repeat(10)}…"`);
});
