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
  onTestEditChange?: (open: boolean) => void;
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
  onTestEditChange,
}: Props) {
  const rows = traceabilityRows(requirements, findings, tests);
  const approvedCount = tests.filter(
    (t) => t.status === "approved" && !testExcluded(t, findings),
  ).length;
  return (
    <section className="mt-8 rounded-xl border bg-white p-4 sm:p-8">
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
            {tests.length} unique tests · {approvedCount} approved and eligible
          </p>
          <p className="mt-1 text-xs text-gray-500">
            Approval records a review decision; tests have not been executed.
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
        <div className="mt-6">
          <table
            aria-label="Requirements-to-tests traceability"
            role="table"
            className="block w-full table-fixed text-left text-sm lg:table"
          >
            <thead
              role="rowgroup"
              className="sr-only lg:not-sr-only lg:table-header-group"
            >
              <tr role="row" className="border-b bg-gray-50 text-gray-600">
                <th scope="col" className="p-3">
                  Requirement & source
                </th>
                <th scope="col" className="p-3">
                  Findings & review
                </th>
                <th scope="col" className="p-3">
                  Linked tests & review
                </th>
                <th scope="col" className="p-3 lg:w-1/6">
                  Coverage
                </th>
              </tr>
            </thead>
            <tbody
              role="rowgroup"
              className="block space-y-4 lg:table-row-group lg:space-y-0"
            >
              {rows.map(
                ({ requirement, findings: linked, tests: linkedTests }) => (
                  <tr
                    key={requirement.requirement_id}
                    data-testid="traceability-row"
                    role="row"
                    className="block rounded-lg border border-gray-200 align-top lg:table-row lg:rounded-none lg:border-x-0"
                  >
                    <td
                      role="cell"
                      className="block space-y-2 p-3 break-words lg:table-cell"
                    >
                      <p className="font-semibold text-gray-500 lg:hidden">
                        Requirement & source
                      </p>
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
                    <td
                      role="cell"
                      className="block space-y-2 p-3 break-words lg:table-cell"
                    >
                      <p className="font-semibold text-gray-500 lg:hidden">
                        Findings & review
                      </p>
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
                    <td
                      role="cell"
                      className="block space-y-2 p-3 break-words lg:table-cell"
                    >
                      <p className="font-semibold text-gray-500 lg:hidden">
                        Linked tests & review
                      </p>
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
                              onEditChange={onTestEditChange}
                            />
                          </details>
                        ))
                      ) : (
                        <p className="text-gray-500">No tests generated</p>
                      )}
                    </td>
                    <td
                      role="cell"
                      className="block space-y-2 p-3 break-words lg:table-cell"
                    >
                      <p className="font-semibold text-gray-500 lg:hidden">
                        Coverage
                      </p>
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
                      <p className="text-xs text-gray-500">
                        Eligible tests may still need review.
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
