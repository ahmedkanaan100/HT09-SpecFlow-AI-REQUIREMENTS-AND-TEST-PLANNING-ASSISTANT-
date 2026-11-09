"use client";
import type { Finding, Requirement, TestCase } from "@/types/specflow";
import { traceabilityRows, testExcluded } from "@/lib/traceability";
import SourceExcerpt from "./SourceExcerpt";
import TestCaseCard, { type TestEdits } from "./TestCaseCard";

type Props = {
  requirements: Requirement[];
  findings: Finding[];
  tests: TestCase[];
  onExport: () => void;
  exportDisabled?: boolean;
  isBusy?: boolean;
  onTestSave?: (id: string, edits: TestEdits) => Promise<boolean>;
};
export default function TraceabilityTable({
  requirements,
  findings,
  tests,
  onExport,
  exportDisabled,
  isBusy,
  onTestSave,
}: Props) {
  const rows = traceabilityRows(requirements, findings, tests);
  return (
    <section className="mt-8 rounded-xl border bg-white p-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">
            Requirements-to-Tests Traceability
          </h2>
          <p className="mt-2 text-gray-500">
            All requirements, findings, reviewer decisions and tests, including
            direct requirement tests.
          </p>
          <p className="mt-2 text-sm text-gray-600">
            {requirements.length} requirements · {findings.length} findings ·{" "}
            {tests.length} unique tests
          </p>
        </div>
        <button
          disabled={exportDisabled || isBusy}
          onClick={onExport}
          className="rounded-lg bg-gray-900 px-5 py-2.5 text-sm font-medium text-white disabled:opacity-50"
        >
          Export JSON
        </button>
      </div>
      {!requirements.length ? (
        <p className="mt-6 rounded border border-dashed p-8 text-center text-gray-500">
          No requirements analysed yet. Upload a document to create a
          traceability report.
        </p>
      ) : (
        <div className="mt-6 overflow-x-auto">
          <table className="w-full min-w-[1000px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b bg-gray-50 text-gray-600">
                <th className="p-4">Requirement & source</th>
                <th className="p-4">Findings & review</th>
                <th className="p-4">Linked tests & review</th>
                <th className="p-4">Coverage</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(
                ({ requirement, findings: linked, tests: linkedTests }) => (
                  <tr
                    key={requirement.requirement_id}
                    data-testid="traceability-row"
                    className="border-b align-top"
                  >
                    <td className="max-w-sm p-4">
                      <p className="font-semibold text-gray-900">
                        {requirement.requirement_id}
                      </p>
                      <p className="mt-2">
                        {requirement.requirement_text || "(empty requirement)"}
                      </p>
                      <p className="mt-2 text-xs text-gray-500">
                        {requirement.source}
                      </p>
                      <SourceExcerpt record={requirement.source_record} />
                    </td>
                    <td className="max-w-sm space-y-3 p-4">
                      {linked.length ? (
                        linked.map((f) => (
                          <div
                            key={f.finding_id}
                            className="rounded border p-3"
                          >
                            <p className="font-semibold">{f.finding_id}</p>
                            <p>
                              {f.issue_type} · {Math.round(f.confidence * 100)}%
                            </p>
                            <p className="mt-1 font-semibold capitalize">
                              Finding review: {f.review_status}
                            </p>
                            <p className="mt-1">{f.explanation}</p>
                            {f.related_requirement_id && (
                              <p className="mt-1 text-xs text-blue-700">
                                Pair: {f.requirement_id} ↔{" "}
                                {f.related_requirement_id}
                              </p>
                            )}
                          </div>
                        ))
                      ) : (
                        <p className="text-gray-500">
                          {requirement.detection_state === "no_issues"
                            ? "Checked · no issues found"
                            : requirement.detection_label || "Not checked yet"}
                        </p>
                      )}
                    </td>
                    <td className="max-w-md space-y-3 p-4">
                      {linkedTests.length ? (
                        linkedTests.map((test) => (
                          <details
                            key={test.test_id}
                            className="rounded border p-3"
                          >
                            <summary className="cursor-pointer">
                              <span className="font-semibold text-blue-700">
                                {test.test_id}
                              </span>
                              <span className="ml-2 capitalize">
                                {test.status ?? "pending"}
                              </span>
                              <p className="mt-1">{test.title}</p>
                              {testExcluded(test, findings) && (
                                <span className="text-red-700">
                                  Excluded from eligible coverage
                                </span>
                              )}
                            </summary>
                            <TestCaseCard
                              test={test}
                              excluded={testExcluded(test, findings)}
                              disabled={isBusy}
                              onSave={onTestSave}
                            />
                          </details>
                        ))
                      ) : (
                        <p className="text-gray-500">No tests generated</p>
                      )}
                    </td>
                    <td className="p-4">
                      <p>{requirement.detection_label || "Not checked yet"}</p>
                      <p className="mt-2">
                        Generation: {requirement.testgen_label || "Unknown"}
                      </p>
                      <p className="mt-2">
                        {
                          linkedTests.filter(
                            (test) => !testExcluded(test, findings),
                          ).length
                        }{" "}
                        eligible tests
                      </p>
                      <p className="mt-1 text-xs text-gray-500">
                        Eligibility reflects review decisions; it does not mean
                        a test has been executed.
                      </p>
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
