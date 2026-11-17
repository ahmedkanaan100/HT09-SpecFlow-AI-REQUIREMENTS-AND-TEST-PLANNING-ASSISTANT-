"use client";

import { useState, type ChangeEvent, type DragEvent } from "react";

import type { DataSource } from "@/types/specflow";

export type AnalysisNotice = {
  type: "info" | "success" | "warning" | "error";
  text: string;
  detail?: string;
};

type UploadPanelProps = {
  selectedFile: string | null;
  onFileChange: (event: ChangeEvent<HTMLInputElement>) => void;
  onFileDrop: (file: File) => void;
  onViewRequirements: () => void;
  onLoadSample?: () => void;
  isAnalyzing?: boolean;
  notice?: AnalysisNotice | null;
  dataSource?: DataSource;
  asRevision?: boolean;
  onAsRevisionChange?: (value: boolean) => void;
};

function getNoticeClass(type: AnalysisNotice["type"]) {
  if (type === "error") {
    return "bg-red-50 text-red-700";
  }

  if (type === "warning") return "bg-amber-50 text-amber-900";

  if (type === "success") {
    return "bg-green-50 text-green-700";
  }

  return "bg-blue-50 text-blue-700";
}

export default function UploadPanel({
  selectedFile,
  onFileChange,
  onFileDrop,
  onViewRequirements,
  onLoadSample,
  isAnalyzing = false,
  notice = null,
  dataSource,
  asRevision = false,
  onAsRevisionChange,
}: UploadPanelProps) {
  const [isDragging, setIsDragging] = useState(false);

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();

    setIsDragging(true);
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();

    setIsDragging(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();

    setIsDragging(false);

    const file = event.dataTransfer.files?.[0];

    if (file && !isAnalyzing) {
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
          Upload a requirements document to begin the SpecFlow analysis
          workflow.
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
                isDragging ? "text-blue-700" : "text-gray-700"
              }`}
            >
              {isDragging
                ? "Drop your file here"
                : "Drop your requirements document here"}
            </p>

            <p className="mt-1 text-sm text-gray-500">
              PDF, DOCX, TXT or Markdown · or extraction output (.json)
            </p>

            <input
              id="requirements-file"
              type="file"
              accept=".pdf,.docx,.txt,.md,.json"
              className="hidden"
              onChange={onFileChange}
              disabled={isAnalyzing}
            />

            <label
              htmlFor="requirements-file"
              className={`mt-4 inline-block rounded-lg px-5 py-2.5 text-sm font-medium text-white ${
                isAnalyzing
                  ? "cursor-not-allowed bg-blue-300"
                  : "cursor-pointer bg-blue-600 hover:bg-blue-700"
              }`}
            >
              {isAnalyzing ? "Analysing…" : "Choose File"}
            </label>

            {onAsRevisionChange && (
              <label className="mt-4 flex items-center justify-center gap-2 text-sm text-gray-600">
                <input
                  type="checkbox"
                  checked={asRevision}
                  onChange={(event) =>
                    onAsRevisionChange(event.target.checked)
                  }
                  disabled={isAnalyzing}
                  className="h-4 w-4 accent-blue-600"
                />
                Upload as a revision of the current document
              </label>
            )}

            {selectedFile && (
              <p className="mt-4 text-sm font-medium text-green-700">
                Selected: {selectedFile}
              </p>
            )}
          </div>
        </div>

        {notice && (
          <div
            role={notice.type === "error" ? "alert" : "status"}
            className={`mt-6 rounded-lg px-4 py-3 text-sm ${getNoticeClass(
              notice.type,
            )}`}
          >
            <p className="font-medium">
              {isAnalyzing && (
                <span className="mr-2 inline-block h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent align-middle" />
              )}
              {notice.text}
            </p>

            {notice.detail && (
              <p className="mt-1 text-xs opacity-80">{notice.detail}</p>
            )}
          </div>
        )}

        <div className="mt-6 flex flex-wrap justify-end gap-3">
          {onLoadSample && (
            <button
              onClick={onLoadSample}
              disabled={isAnalyzing}
              className="rounded-lg border border-blue-300 px-5 py-2.5 text-sm font-medium text-blue-700 transition-all hover:bg-blue-50 active:scale-95 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Load Sample Set
            </button>
          )}

          <button
            onClick={onViewRequirements}
            disabled={isAnalyzing}
            className="rounded-lg bg-gray-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-gray-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            View Extracted Requirements
          </button>
        </div>

        <p className="mt-4 text-xs text-gray-500">
          {dataSource?.mode === "api"
            ? "Connected: documents go through extraction, automatic candidate detection, issue analysis and test generation. Legacy DOC files must be saved as DOCX."
            : "Offline demo records are illustrative. Connect the analysis service to analyse documents and save reviews."}
        </p>
      </div>

      <div className="rounded-xl border bg-white p-6">
        <h3 className="font-semibold text-gray-900">Team Integration</h3>

        <div className="mt-5 grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">Ali Aljasim — Ali</p>

            <p className="mt-1 text-sm text-gray-600">
              Document ingestion, requirement extraction, IDs, versions and
              source locations.
            </p>
          </div>

          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">
              Khalid Kanaan — Khalid
            </p>

            <p className="mt-1 text-sm text-gray-600">
              Rule-based quality checks, embedding duplicate/conflict candidates
              and confidence scoring.
            </p>
          </div>

          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">Amyn Jiwani — Amyn</p>

            <p className="mt-1 text-sm text-gray-600">
              LLM issue detection with grounded evidence, and structured test
              cases linked to requirement and finding IDs.
            </p>
          </div>

          <div className="rounded-lg border p-4">
            <p className="font-semibold text-gray-900">
              Ahmad Kanaan — Student D
            </p>

            <p className="mt-1 text-sm text-gray-600">
              Reviewer UI, Accept/Edit/Reject workflow, traceability, export and
              integration.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
