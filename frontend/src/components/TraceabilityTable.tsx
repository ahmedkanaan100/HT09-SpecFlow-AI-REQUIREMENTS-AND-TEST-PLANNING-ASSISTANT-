"use client";

import type {
  Finding,
  IssueType,
  ReviewStatus,
} from "@/types/specflow";

type TraceabilityTableProps = {
  findings: Finding[];
  onExport: () => void;
};

function getStatusClass(status: ReviewStatus) {
  if (status === "accepted") {
    return "bg-green-100 text-green-700";
  }

  if (status === "rejected") {
    return "bg-red-100 text-red-700";
  }

  if (status === "changed") {
    return "bg-blue-100 text-blue-700";
  }

  if (status === "approved") {
    return "bg-emerald-100 text-emerald-700";
  }

  return "bg-yellow-100 text-yellow-700";
}

function getIssueClass(issueType: IssueType) {
  if (issueType === "Ambiguity") {
    return "bg-purple-100 text-purple-700";
  }

  if (issueType === "Missing Measure") {
    return "bg-orange-100 text-orange-700";
  }

  if (issueType === "Duplicate Meaning") {
    return "bg-blue-100 text-blue-700";
  }

  if (issueType === "Possible Conflict") {
    return "bg-red-100 text-red-700";
  }

  return "bg-gray-200 text-gray-700";
}

export default function TraceabilityTable({
  findings,
  onExport,
}: TraceabilityTableProps) {
  return (
    <section className="mt-8 rounded-xl border bg-white p-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">
            Requirements-to-Tests Traceability
          </h2>

          <p className="mt-2 text-gray-500">
            Review the relationship between requirements, findings, generated
            tests and reviewer decisions.
          </p>
        </div>

        <button
          onClick={onExport}
          className="rounded-lg bg-gray-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-gray-800"
        >
          Export JSON
        </button>
      </div>

      <div className="mt-6 overflow-x-auto">
        <table className="w-full min-w-[1000px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b bg-gray-50 text-gray-600">
              <th className="p-4 font-semibold">
                Requirement
              </th>

              <th className="p-4 font-semibold">
                Issue
              </th>

              <th className="p-4 font-semibold">
                Confidence
              </th>

              <th className="p-4 font-semibold">
                Test Case
              </th>

              <th className="p-4 font-semibold">
                Expected Result
              </th>

              <th className="p-4 font-semibold">
                Review
              </th>
            </tr>
          </thead>

          <tbody>
            {findings.map((finding) => (
              <tr
                key={finding.finding_id}
                className="border-b align-top"
              >
                <td className="p-4">
                  <p className="font-semibold text-gray-900">
                    {finding.requirement_id}
                  </p>

                  <p className="mt-1 max-w-xs text-gray-600">
                    {finding.requirement_text}
                  </p>

                  <p className="mt-1 text-xs text-gray-500">{finding.source}</p>

                  {finding.related_requirement_id && (
                    <p className="mt-1 text-xs text-gray-500">
                      Related: {finding.related_requirement_id}
                    </p>
                  )}
                </td>

                <td className="p-4">
                  <span
                    className={`rounded-md px-2.5 py-1 text-xs font-semibold ${getIssueClass(
                      finding.issue_type,
                    )}`}
                  >
                    {finding.issue_type}
                  </span>
                </td>

                <td className="p-4 text-gray-700">
                  {Math.round(
                    finding.confidence * 100,
                  )}
                  %
                </td>

                <td className="p-4">
                  {finding.test_case ? (
                    <>
                      <p className="font-semibold text-blue-700">
                        {finding.test_case.test_id}
                      </p>

                      <p className="mt-1 text-gray-600">
                        {finding.test_case.title ??
                          finding.test_case.action}
                      </p>
                    </>
                  ) : (
                    <p className="text-gray-400">
                      No test yet
                    </p>
                  )}
                </td>

                <td className="p-4 text-gray-600">
                  {finding.test_case?.expected_result ?? "—"}
                </td>

                <td className="p-4">
                  <span
                    className={`rounded-md px-2.5 py-1 text-xs font-semibold capitalize ${getStatusClass(
                      finding.review_status,
                    )}`}
                  >
                    {finding.review_status}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}