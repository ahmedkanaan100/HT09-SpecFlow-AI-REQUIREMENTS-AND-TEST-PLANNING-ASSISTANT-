"use client";

import { useState, type ChangeEvent } from "react";

import FindingsReview from "@/components/FindingsReview";
import NavigationTabs from "@/components/NavigationTabs";
import RequirementsList from "@/components/RequirementsList";
import TraceabilityTable from "@/components/TraceabilityTable";
import UploadPanel from "@/components/UploadPanel";

import {
  initialFindings,
  requirements,
} from "@/data/mockData";

import type {
  Finding,
  ReviewStatus,
  Tab,
} from "@/types/specflow";

export default function Home() {
  const [activeTab, setActiveTab] =
    useState<Tab>("upload");

  const [selectedFile, setSelectedFile] =
    useState<string | null>(null);

  const [findings, setFindings] =
    useState<Finding[]>(initialFindings);

  const [editingFinding, setEditingFinding] =
    useState<string | null>(null);

  function handleFileChange(
    event: ChangeEvent<HTMLInputElement>,
  ) {
    const file = event.target.files?.[0];

    if (file) {
      setSelectedFile(file.name);
    }
  }

  function handleFileDrop(file: File) {
    setSelectedFile(file.name);
  }

  function updateFindingStatus(
    findingId: string,
    status: ReviewStatus,
  ) {
    setFindings((currentFindings) =>
      currentFindings.map((finding) =>
        finding.finding_id === findingId
          ? {
              ...finding,
              review_status: status,
            }
          : finding,
      ),
    );
  }

  function updateExplanation(
    findingId: string,
    explanation: string,
  ) {
    setFindings((currentFindings) =>
      currentFindings.map((finding) =>
        finding.finding_id === findingId
          ? {
              ...finding,
              explanation,
            }
          : finding,
      ),
    );
  }

  function toggleEditingFinding(
    findingId: string,
  ) {
    setEditingFinding((currentFinding) =>
      currentFinding === findingId
        ? null
        : findingId,
    );
  }

  function exportTraceability() {
    const traceabilityData = findings.map(
      (finding) => ({
        requirement_id:
          finding.requirement_id,

        requirement_text:
          finding.requirement_text,

        issue_type:
          finding.issue_type,

        evidence:
          finding.evidence,

        confidence:
          finding.confidence,

        explanation:
          finding.explanation,

        review_status:
          finding.review_status,

        test_case:
          finding.test_case,
      }),
    );

    const file = new Blob(
      [
        JSON.stringify(
          traceabilityData,
          null,
          2,
        ),
      ],
      {
        type: "application/json",
      },
    );

    const url =
      URL.createObjectURL(file);

    const link =
      document.createElement("a");

    link.href = url;

    link.download =
      "specflow-traceability.json";

    document.body.appendChild(link);

    link.click();

    document.body.removeChild(link);

    URL.revokeObjectURL(url);
  }

  return (
    <main className="min-h-screen bg-gray-50">
      <header className="border-b bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">
              SpecFlow
            </h1>

            <p className="mt-1 text-sm text-gray-500">
              AI Requirements and Test-Planning Assistant
            </p>
          </div>

          <div className="rounded-lg bg-blue-50 px-4 py-2 text-sm font-medium text-blue-700">
            Reviewer Workspace
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-7xl px-6 py-8">
        <NavigationTabs
          activeTab={activeTab}
          onTabChange={setActiveTab}
        />

        {activeTab === "upload" && (
          <UploadPanel
            selectedFile={selectedFile}
            onFileChange={handleFileChange}
            onFileDrop={handleFileDrop}
            onViewRequirements={() =>
              setActiveTab("requirements")
            }
          />
        )}

        {activeTab === "requirements" && (
          <RequirementsList
            requirements={requirements}
            onReviewFindings={() =>
              setActiveTab("findings")
            }
          />
        )}

        {activeTab === "findings" && (
          <FindingsReview
            findings={findings}
            editingFinding={editingFinding}
            onEditToggle={toggleEditingFinding}
            onStatusChange={updateFindingStatus}
            onExplanationChange={updateExplanation}
            onViewTraceability={() =>
              setActiveTab("traceability")
            }
          />
        )}

        {activeTab === "traceability" && (
          <TraceabilityTable
            findings={findings}
            onExport={exportTraceability}
          />
        )}
      </div>
    </main>
  );
}