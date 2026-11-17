"use client";

import SourceExcerpt, { EvidenceText } from "./SourceExcerpt";
import TestCaseCard, { type TestEdits } from "./TestCaseCard";
import type { Finding, IssueType, ReviewStatus } from "@/types/specflow";

type FindingCardProps = {
  finding: Finding;
  editingFinding: string | null;
  onCancelEdit: () => void;
  onEditToggle: (findingId: string) => void;
  onStatusChange: (findingId: string, status: ReviewStatus) => void;
  disabled?: boolean;
  onTestEditChange?: (open: boolean) => void;
  onTestSave?: (id: string, edits: TestEdits) => Promise<boolean>;
  onExplanationChange: (findingId: string, explanation: string) => void;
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

export default function FindingCard({
  finding,
  editingFinding,
  onEditToggle,
  onCancelEdit,
  onStatusChange,
  onExplanationChange,
  disabled = false,
  onTestSave,
  onTestEditChange,
}: FindingCardProps) {
  const isEditing = editingFinding === finding.finding_id;

  return (
    <article
      data-finding-id={finding.finding_id}
      className="rounded-xl border p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-gray-900 px-3 py-1 text-xs font-semibold text-white">
            {finding.finding_id}
          </span>

          <span className="rounded-md border px-3 py-1 text-xs font-semibold text-gray-600">
            {finding.requirement_id}
          </span>

          <span
            className={`rounded-md px-3 py-1 text-xs font-semibold ${getIssueClass(
              finding.issue_type,
            )}`}
          >
            {finding.issue_type}
          </span>
        </div>

        <span
          className={`rounded-md px-3 py-1 text-xs font-semibold capitalize ${getStatusClass(
            finding.review_status,
          )}`}
        >
          {finding.review_status}
        </span>
      </div>

      {finding.rereview_reason && (
        <div className="mt-4 rounded-lg bg-orange-50 px-4 py-2 text-sm font-medium text-orange-700">
          Needs re-review: {finding.rereview_reason}
        </div>
      )}

      <div className="mt-5 rounded-lg bg-gray-50 p-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
          Source Requirement
        </p>

        <p className="mt-2 text-gray-800">
          <EvidenceText
            text={finding.requirement_text}
            quote={finding.evidence}
            start={finding.evidence_char_start}
            end={finding.evidence_char_end}
          />
        </p>

        <p className="mt-2 text-xs text-gray-500">{finding.source}</p>

        <SourceExcerpt record={finding.source_record} />

        {finding.related_requirement_id && (
          <div className="mt-4 border-t pt-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
              Related Requirement ·{" "}
              <span className="text-blue-700">
                {finding.related_requirement_id}
              </span>
            </p>

            {finding.related_requirement_text && (
              <p className="mt-2 text-gray-800">
                {finding.related_requirement_text}
              </p>
            )}
          </div>
        )}
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <div>
          <p className="text-sm font-semibold text-gray-900">Detection</p>

          <div className="mt-3 space-y-3 text-sm">
            <div>
              <span className="font-medium text-gray-700">Evidence:</span>{" "}
              <span className="text-gray-600">{finding.evidence}</span>
            </div>

            <div>
              <span className="font-medium text-gray-700">Confidence:</span>{" "}
              <span className="text-gray-600">
                {Math.round(finding.confidence * 100)}%
              </span>
            </div>

            {finding.model && (
              <div>
                <span className="font-medium text-gray-700">Detected by:</span>{" "}
                <span className="text-gray-600">
                  {finding.model === "mock-heuristic"
                    ? "offline mock (not an LLM result)"
                    : finding.model}
                </span>
              </div>
            )}
          </div>

          <div className="mt-4">
            <div className="mb-2 flex items-center justify-between">
              <p className="text-sm font-medium text-gray-700">Explanation</p>

              <button
                disabled={disabled}
                onClick={() => onEditToggle(finding.finding_id)}
                className="text-sm font-medium text-blue-600 hover:text-blue-700"
              >
                {isEditing ? "Done" : "Edit"}
              </button>
              {isEditing && (
                <button
                  type="button"
                  disabled={disabled}
                  onClick={onCancelEdit}
                  className="text-sm text-gray-700"
                >
                  Discard edit
                </button>
              )}
            </div>

            {isEditing ? (
              <textarea
                aria-label="Finding explanation"
                disabled={disabled}
                value={finding.explanation}
                onChange={(event) =>
                  onExplanationChange(finding.finding_id, event.target.value)
                }
                className="min-h-28 w-full rounded-lg border border-gray-300 p-3 text-sm text-gray-700 outline-none focus:border-blue-500"
              />
            ) : (
              <p className="rounded-lg bg-gray-50 p-3 text-sm leading-6 text-gray-600">
                {finding.explanation}
              </p>
            )}
          </div>
        </div>

        <div className="space-y-3">
          <h3 className="font-semibold">
            Linked test cases (
            {
              (
                finding.test_cases ??
                (finding.test_case ? [finding.test_case] : [])
              ).length
            }
            )
          </h3>
          {(
            finding.test_cases ?? (finding.test_case ? [finding.test_case] : [])
          ).map((test) => (
            <TestCaseCard
              key={test.test_id}
              test={test}
              excluded={
                finding.review_status === "rejected" ||
                test.status === "rejected"
              }
              disabled={disabled}
              onSave={onTestSave}
              onEditChange={onTestEditChange}
            />
          ))}
          {(
            finding.test_cases ?? (finding.test_case ? [finding.test_case] : [])
          ).length === 0 && (
            <p className="rounded border border-dashed p-4 text-sm text-gray-500">
              No test case for this finding. Check generation status in
              traceability.
            </p>
          )}
        </div>
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-3 border-t pt-5">
        <button
          onClick={() => onStatusChange(finding.finding_id, "accepted")}
          disabled={disabled || finding.review_status === "accepted"}
          aria-pressed={finding.review_status === "accepted"}
          className={`rounded-lg px-4 py-2 text-sm font-semibold text-white transition-all ${
            finding.review_status === "accepted"
              ? "cursor-default bg-green-700 ring-2 ring-green-300 ring-offset-2"
              : "bg-green-600 hover:bg-green-700 active:scale-95"
          }`}
        >
          {finding.review_status === "accepted" ? "✓ Accepted" : "Accept"}
        </button>

        <button
          disabled={disabled}
          onClick={() => onEditToggle(finding.finding_id)}
          className="rounded-lg border border-blue-300 px-4 py-2 text-sm font-medium text-blue-700 transition-all hover:bg-blue-50 active:scale-95"
        >
          Edit
        </button>

        <button
          onClick={() => onStatusChange(finding.finding_id, "rejected")}
          disabled={disabled || finding.review_status === "rejected"}
          aria-pressed={finding.review_status === "rejected"}
          className={`rounded-lg px-4 py-2 text-sm font-semibold text-white transition-all ${
            finding.review_status === "rejected"
              ? "cursor-default bg-red-700 ring-2 ring-red-300 ring-offset-2"
              : "bg-red-600 hover:bg-red-700 active:scale-95"
          }`}
        >
          {finding.review_status === "rejected" ? "✓ Rejected" : "Reject"}
        </button>

        <button
          onClick={() => onStatusChange(finding.finding_id, "pending")}
          disabled={disabled || finding.review_status === "pending"}
          className={`rounded-lg border px-4 py-2 text-sm font-medium transition-all ${
            finding.review_status === "pending"
              ? "cursor-not-allowed border-gray-200 bg-gray-100 text-gray-400"
              : "border-gray-300 text-gray-600 hover:bg-gray-50 active:scale-95"
          }`}
        >
          Reset
        </button>

        {finding.review_status === "accepted" && (
          <span className="ml-2 text-sm font-medium text-green-700">
            Decision saved: Accepted
          </span>
        )}

        {finding.review_status === "rejected" && (
          <span className="ml-2 text-sm font-medium text-red-700">
            Decision saved: Rejected
          </span>
        )}

        {finding.review_status === "changed" && (
          <span className="ml-2 text-sm font-medium text-blue-700">
            Decision saved: Changed
          </span>
        )}
      </div>
    </article>
  );
}
