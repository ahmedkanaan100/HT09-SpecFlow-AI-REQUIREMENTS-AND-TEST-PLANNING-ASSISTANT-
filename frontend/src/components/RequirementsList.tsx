import type { Requirement } from "@/types/specflow";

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
              </div>

              <span className="text-xs text-gray-500">
                {requirement.source}
              </span>
            </div>

            <p className="mt-4 text-gray-800">
              {requirement.requirement_text}
            </p>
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