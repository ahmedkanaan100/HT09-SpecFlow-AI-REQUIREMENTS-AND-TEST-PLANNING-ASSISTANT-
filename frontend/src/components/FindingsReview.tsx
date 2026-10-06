"use client";

import FindingCard from "@/components/FindingCard";
import type {
  Finding,
  ReviewStatus,
} from "@/types/specflow";

type FindingsReviewProps = {
  findings: Finding[];
  editingFinding: string | null;
  onEditToggle: (findingId: string) => void;
  onStatusChange: (
    findingId: string,
    status: ReviewStatus,
  ) => void;
  onExplanationChange: (
    findingId: string,
    explanation: string,
  ) => void;
  onViewTraceability: () => void;
};

export default function FindingsReview({
  findings,
  editingFinding,
  onEditToggle,
  onStatusChange,
  onExplanationChange,
  onViewTraceability,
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

  return (
    <section className="mt-8 space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">
            Pending
          </p>

          <p className="mt-2 text-3xl font-bold text-yellow-600">
            {pendingCount}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">
            Accepted
          </p>

          <p className="mt-2 text-3xl font-bold text-green-600">
            {acceptedCount}
          </p>
        </div>

        <div className="rounded-xl border bg-white p-5">
          <p className="text-sm text-gray-500">
            Rejected
          </p>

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

        <div className="mt-6 space-y-6">
          {findings.map((finding) => (
            <FindingCard
              key={finding.finding_id}
              finding={finding}
              editingFinding={editingFinding}
              onEditToggle={onEditToggle}
              onStatusChange={onStatusChange}
              onExplanationChange={onExplanationChange}
            />
          ))}
        </div>

        <div className="mt-6 flex justify-end">
          <button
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