"use client";

import TestCaseCard, { type TestEdits } from "./TestCaseCard";
import FindingCard from "@/components/FindingCard";
import type { Finding, ReviewStatus, TestCase } from "@/types/specflow";

type FindingsReviewProps = {
  findings: Finding[];
  editingFinding: string | null;
  onCancelEdit: () => void;
  onEditToggle: (findingId: string) => void;
  onStatusChange: (findingId: string, status: ReviewStatus) => void;
  onExplanationChange: (findingId: string, explanation: string) => void;
  onViewTraceability: () => void;
  onRegenerateTests?: () => void;
  isBusy?: boolean;
  navigationLocked?: boolean;
  tests?: TestCase[];
  onTestEditChange?: (open: boolean) => void;
  onTestSave?: (id: string, edits: TestEdits) => Promise<boolean>;
};

export default function FindingsReview({
  findings,
  editingFinding,
  onEditToggle,
  onCancelEdit,
  onStatusChange,
  onExplanationChange,
  onViewTraceability,
  onRegenerateTests,
  isBusy = false,
  navigationLocked,
  tests = [],
  onTestSave,
  onTestEditChange,
}: FindingsReviewProps) {
  const pendingCount = findings.filter(
    (finding) => finding.review_status === "pending",
  ).length;

  const acceptedCount = findings.filter(
    (finding) => finding.review_status === "accepted",
  ).length;

  const rejectedCount = findings.filter(
    (finding) => finding.review_status === "rejected",
  ).length;

  const changedCount = findings.filter(
    (finding) => finding.review_status === "changed",
  ).length;

  return (
    <section className="mt-8 space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">Pending</p>

          <p className="mt-2 text-3xl font-bold text-yellow-600">
            {pendingCount}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">Accepted</p>

          <p className="mt-2 text-3xl font-bold text-green-600">
            {acceptedCount}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">Changed</p>

          <p className="mt-2 text-3xl font-bold text-blue-600">
            {changedCount}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">Rejected</p>

          <p className="mt-2 text-3xl font-bold text-red-600">
            {rejectedCount}
          </p>
        </div>
      </div>

      <div className="rounded-xl border bg-white p-8">
        <h2 className="text-xl font-semibold text-gray-900">
          Findings & Reviewer Decisions
        </h2>

        <p className="mt-2 text-gray-500">
          Review detected requirement issues and the generated test cases.
        </p>

        {findings.length === 0 && (
          <div className="mt-6 rounded-xl border border-dashed bg-gray-50 p-8 text-center">
            <p className="font-medium text-gray-700">No findings</p>

            <p className="mt-1 text-sm text-gray-500">
              No findings are available. Check the requirements and traceability
              tabs for detection, skipped or error states.
            </p>
          </div>
        )}

        <div className="mt-6 space-y-6">
          {findings.map((finding) => (
            <FindingCard
              key={finding.finding_id}
              finding={finding}
              editingFinding={editingFinding}
              onEditToggle={onEditToggle}
              onCancelEdit={onCancelEdit}
              onStatusChange={onStatusChange}
              onExplanationChange={onExplanationChange}
              disabled={isBusy}
              onTestSave={onTestSave}
              onTestEditChange={onTestEditChange}
            />
          ))}
        </div>

        {tests.some((test) => !test.linked_finding_id) && (
          <div className="mt-6 space-y-3">
            <h3 className="font-semibold">Direct requirement tests</h3>
            {tests
              .filter((test) => !test.linked_finding_id)
              .map((test) => (
                <TestCaseCard
                  key={test.test_id}
                  test={test}
                  disabled={isBusy}
                  onSave={onTestSave}
                  onEditChange={onTestEditChange}
                />
              ))}
          </div>
        )}
        <div className="mt-6 flex flex-wrap justify-end gap-3">
          {onRegenerateTests && (
            <button
              onClick={onRegenerateTests}
              disabled={isBusy || navigationLocked}
              title="Re-run test generation from the current findings. Rejected findings lose their tests; reviewed tests are kept."
              className="rounded-lg border border-blue-300 px-5 py-2.5 text-sm font-medium text-blue-700 transition-all hover:bg-blue-50 active:scale-95 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isBusy ? "Regenerating…" : "Regenerate Test Cases"}
            </button>
          )}

          <button
            disabled={navigationLocked}
            onClick={onViewTraceability}
            className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
          >
            View Traceability
          </button>
        </div>
      </div>
    </section>
  );
}
