import SourceExcerpt from "./SourceExcerpt";
import type { DetectionState, Requirement } from "@/types/specflow";

function getDetectionClass(state: DetectionState) {
  if (state === "no_issues") {
    return "bg-green-100 text-green-700";
  }

  if (state === "has_findings") {
    return "bg-orange-100 text-orange-700";
  }

  if (state === "error") {
    return "bg-red-100 text-red-700";
  }

  return "bg-gray-200 text-gray-700";
}

type RequirementsListProps = {
  requirements: Requirement[];
  onReviewFindings: () => void;
};

export default function RequirementsList({
  requirements,
  onReviewFindings,
}: RequirementsListProps) {
  return (
    <section className="mt-8 rounded-xl border bg-white p-8">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-gray-900">
            Extracted Requirements
          </h2>

          <p className="mt-2 text-gray-500">
            Requirements received from the ingestion and extraction pipeline.
          </p>
        </div>

        <div className="rounded-lg bg-blue-50 px-4 py-2 text-sm font-medium text-blue-700">
          {requirements.length} requirements
        </div>
      </div>

      {requirements.length === 0 && (
        <p className="mt-6 rounded border border-dashed p-8 text-center text-gray-500">
          No requirements analysed yet. Upload a document to begin.
        </p>
      )}
      <div className="mt-6 space-y-4">
        {requirements.map((requirement) => (
          <div
            key={requirement.requirement_id}
            className="rounded-xl border p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="rounded-md bg-gray-900 px-3 py-1 text-xs font-semibold text-white">
                  {requirement.requirement_id}
                </span>

                <span className="text-xs font-medium text-gray-500">
                  {requirement.version}
                </span>

                {(requirement.version_change === "modified" ||
                  requirement.version_change === "added") && (
                  <span
                    className={`rounded-md px-2 py-0.5 text-xs font-semibold capitalize ${
                      requirement.version_change === "added"
                        ? "bg-green-100 text-green-700"
                        : "bg-blue-100 text-blue-700"
                    }`}
                  >
                    {requirement.version_change}
                  </span>
                )}
              </div>

              <span className="text-xs text-gray-500">
                {requirement.source}
              </span>
            </div>

            <p className="mt-4 text-gray-800">
              {requirement.requirement_text || (
                <span className="italic text-gray-400">
                  (empty requirement text)
                </span>
              )}
            </p>

            <SourceExcerpt record={requirement.source_record} />

            {requirement.detection_state && (
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-md px-2.5 py-1 text-xs font-semibold ${getDetectionClass(
                    requirement.detection_state,
                  )}`}
                >
                  {requirement.detection_label}
                </span>

                {typeof requirement.test_count === "number" &&
                  requirement.test_count > 0 && (
                    <span className="rounded-md bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700">
                      {requirement.test_count} test
                      {requirement.test_count === 1 ? "" : "s"}
                    </span>
                  )}

                {(requirement.rejected_claims ?? 0) > 0 && (
                  <span
                    title="The model reported findings for this requirement that the validator rejected (e.g. evidence not found verbatim). They are not shown as findings."
                    className="text-xs text-gray-500"
                  >
                    {requirement.rejected_claims} model claim
                    {requirement.rejected_claims === 1 ? "" : "s"} rejected by
                    validator
                  </span>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="mt-6 flex justify-end">
        <button
          onClick={onReviewFindings}
          className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
        >
          Review Findings
        </button>
      </div>
    </section>
  );
}
