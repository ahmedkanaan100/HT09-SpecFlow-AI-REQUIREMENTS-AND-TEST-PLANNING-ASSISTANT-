"use client";

import {
  useState,
  type ChangeEvent,
  type DragEvent,
} from "react";

type UploadPanelProps = {
  selectedFile: string | null;
  onFileChange: (
    event: ChangeEvent<HTMLInputElement>,
  ) => void;
  onFileDrop: (file: File) => void;
  onViewRequirements: () => void;
};

export default function UploadPanel({
  selectedFile,
  onFileChange,
  onFileDrop,
  onViewRequirements,
}: UploadPanelProps) {
  const [isDragging, setIsDragging] =
    useState(false);

  function handleDragOver(
    event: DragEvent<HTMLDivElement>,
  ) {
    event.preventDefault();
    event.stopPropagation();

    setIsDragging(true);
  }

  function handleDragLeave(
    event: DragEvent<HTMLDivElement>,
  ) {
    event.preventDefault();
    event.stopPropagation();

    setIsDragging(false);
  }

  function handleDrop(
    event: DragEvent<HTMLDivElement>,
  ) {
    event.preventDefault();
    event.stopPropagation();

    setIsDragging(false);

    const file =
      event.dataTransfer.files?.[0];

    if (file) {
      onFileDrop(file);
    }
  }

  return (
    <section className="mt-8 space-y-6">
      <div className="rounded-xl border bg-white p-8">
        <h2 className="text-xl font-semibold text-gray-900">
          Upload Requirements Document
        </h2>

        <p className="mt-2 text-gray-500">
          Upload a requirements document to begin the
          SpecFlow analysis workflow.
        </p>

        <div
          onDragOver={handleDragOver}
          onDragEnter={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className={`mt-6 flex min-h-64 items-center justify-center rounded-xl border-2 border-dashed transition-all ${
            isDragging
              ? "border-blue-500 bg-blue-50"
              : "border-gray-300 bg-gray-50"
          }`}
        >
          <div className="text-center">
            <p
              className={`font-medium ${
                isDragging
                  ? "text-blue-700"
                  : "text-gray-700"
              }`}
            >
              {isDragging
                ? "Drop your file here"
                : "Drop your requirements document here"}
            </p>

            <p className="mt-1 text-sm text-gray-500">
              PDF, DOC, DOCX or TXT
            </p>

            <input
              id="requirements-file"
              type="file"
              accept=".pdf,.doc,.docx,.txt"
              className="hidden"
              onChange={onFileChange}
            />

            <label
              htmlFor="requirements-file"
              className="mt-4 inline-block cursor-pointer rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-700"
            >
              Choose File
            </label>

            {selectedFile && (
              <p className="mt-4 text-sm font-medium text-green-700">
                Selected: {selectedFile}
              </p>
            )}
          </div>
        </div>

        <div className="mt-6 flex justify-end">
          <button
            onClick={onViewRequirements}
            className="rounded-lg bg-gray-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-gray-800"
          >
            View Extracted Requirements
          </button>
        </div>

        <p className="mt-4 text-xs text-gray-500">
          Frontend prototype currently uses shared mock JSON
          data until the ingestion backend is connected.
        </p>
      </div>

      <div className="rounded-xl border bg-white p-6">
        <h3 className="font-semibold text-gray-900">
          Team Integration
        </h3>

        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">
              Student A — Ali
            </p>

            <p className="mt-1 text-sm text-gray-600">
              Document ingestion, requirement extraction,
              IDs, versions and source locations.
            </p>
          </div>

          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">
              Student B — Khalid
            </p>

            <p className="mt-1 text-sm text-gray-600">
              Issue detection, evidence, confidence,
              duplicate and conflict analysis.
            </p>
          </div>

          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">
              Student C — Amyn
            </p>

            <p className="mt-1 text-sm text-gray-600">
              LLM-generated structured test cases linked
              to requirement IDs.
            </p>
          </div>

          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">
              Student D — Ahmad
            </p>

            <p className="mt-1 text-sm text-gray-600">
              Reviewer UI, Accept/Edit/Reject workflow,
              traceability, export and integration.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}