"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";

import FindingsReview from "@/components/FindingsReview";
import NavigationTabs from "@/components/NavigationTabs";
import RequirementsList from "@/components/RequirementsList";
import TraceabilityTable from "@/components/TraceabilityTable";
import UploadPanel, {
  type AnalysisNotice,
} from "@/components/UploadPanel";

import {
  initialFindings,
  requirements as mockRequirements,
} from "@/data/mockData";

import {
  analyzeFile,
  analyzeSample,
  API_BASE_URL,
  fetchWorkspace,
  patchFinding,
  regenerateTests,
  type AnalyzeResponse,
} from "@/lib/specflowApi";

import {
  toContractStatus,
  toDataSource,
  toFindings,
  toRequirements,
  toReviewStatus,
} from "@/lib/specflowAdapter";

import type { ContractWorkspace } from "@/types/contract";

import type {
  DataSource,
  Finding,
  Requirement,
  ReviewStatus,
  Tab,
} from "@/types/specflow";

const MOCK_SOURCE: DataSource = {
  mode: "mock",
  label: "Mock data",
  detail: `Detection API offline (${API_BASE_URL})`,
};

function errorText(error: unknown) {
  if (error instanceof Error) {
    return error.name === "AbortError"
      ? "The request timed out."
      : error.message;
  }

  return "Unexpected error.";
}

export default function Home() {
  const [activeTab, setActiveTab] =
    useState<Tab>("upload");

  const [selectedFile, setSelectedFile] =
    useState<string | null>(null);

  const [requirements, setRequirements] =
    useState<Requirement[]>(mockRequirements);

  const [findings, setFindings] =
    useState<Finding[]>(initialFindings);

  const [editingFinding, setEditingFinding] =
    useState<string | null>(null);

  const [dataSource, setDataSource] =
    useState<DataSource>(MOCK_SOURCE);

  const [isAnalyzing, setIsAnalyzing] =
    useState(false);

  const [notice, setNotice] =
    useState<AnalysisNotice | null>(null);

  // Last explanation saved in the backend, so "Done" only saves real edits.
  const savedExplanations = useRef<Map<string, string>>(
    new Map(),
  );

  const isLive = dataSource.mode === "api";

  const applyWorkspace = useCallback(
    (workspace: ContractWorkspace) => {
      setRequirements(toRequirements(workspace));
      setFindings(toFindings(workspace));
      setDataSource(toDataSource(workspace));

      savedExplanations.current = new Map(
        workspace.findings.map((finding) => [
          finding.finding_id,
          finding.explanation,
        ]),
      );
    },
    [],
  );

  useEffect(() => {
    let cancelled = false;

    fetchWorkspace()
      .then((workspace) => {
        if (cancelled) {
          return;
        }

        if (workspace.requirements.length > 0) {
          applyWorkspace(workspace);
        } else {
          // Connected, but nothing analysed yet: keep the mock data visible.
          setDataSource({
            mode: "api",
            label: "Detection API connected",
            detail: "No document analysed yet · showing mock data",
          });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setDataSource(MOCK_SOURCE);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [applyWorkspace]);

  function summarize(result: AnalyzeResponse) {
    const workspace = result.workspace;
    const mock = result.summary.detection.is_mock
      ? " (offline mock detection, not LLM results)"
      : "";

    return `Analysed ${workspace.requirements.length} requirements: ${workspace.findings.length} findings and ${workspace.test_cases.length} test cases${mock}.`;
  }

  async function runAnalysis(
    run: () => Promise<AnalyzeResponse>,
    label: string,
  ) {
    setIsAnalyzing(true);
    setNotice({
      type: "info",
      text: `Analysing ${label}…`,
    });

    try {
      const result = await run();

      applyWorkspace(result.workspace);
      setEditingFinding(null);
      setNotice({
        type: "success",
        text: summarize(result),
        detail: result.input_note,
      });
    } catch (error) {
      setNotice({
        type: "error",
        text: `Analysis failed: ${errorText(error)}`,
        detail: isLive
          ? undefined
          : `Start the detection API (see detection/README.md) at ${API_BASE_URL}.`,
      });
    } finally {
      setIsAnalyzing(false);
    }
  }

  function analyzeSelectedFile(file: File) {
    setSelectedFile(file.name);
    runAnalysis(() => analyzeFile(file), file.name);
  }

  function handleFileChange(
    event: ChangeEvent<HTMLInputElement>,
  ) {
    const file = event.target.files?.[0];

    if (file) {
      analyzeSelectedFile(file);
    }

    // Allow choosing the same file again.
    event.target.value = "";
  }

  function handleFileDrop(file: File) {
    analyzeSelectedFile(file);
  }

  function handleLoadSample() {
    setSelectedFile("week3_hand_tagged_set (sample)");
    runAnalysis(analyzeSample, "the Week 3 sample set");
  }

  async function handleRegenerateTests() {
    setIsAnalyzing(true);

    try {
      const result = await regenerateTests();

      applyWorkspace(result.workspace);
      setNotice({
        type: "success",
        text: `Test cases regenerated: ${result.workspace.test_cases.length} test cases.`,
      });
    } catch (error) {
      setNotice({
        type: "error",
        text: `Could not regenerate tests: ${errorText(error)}`,
      });
    } finally {
      setIsAnalyzing(false);
    }
  }

  function replaceFinding(
    findingId: string,
    changes: Partial<Finding>,
  ) {
    setFindings((currentFindings) =>
      currentFindings.map((finding) =>
        finding.finding_id === findingId
          ? {
              ...finding,
              ...changes,
            }
          : finding,
      ),
    );
  }

  async function updateFindingStatus(
    findingId: string,
    status: ReviewStatus,
  ) {
    const previous = findings.find(
      (finding) => finding.finding_id === findingId,
    )?.review_status;

    replaceFinding(findingId, {
      review_status: status,
    });

    if (!isLive) {
      return;
    }

    try {
      const saved = await patchFinding(findingId, {
        status: toContractStatus(status),
      });

      replaceFinding(findingId, {
        review_status: toReviewStatus(saved.status),
      });
    } catch (error) {
      if (previous) {
        replaceFinding(findingId, {
          review_status: previous,
        });
      }

      setNotice({
        type: "error",
        text: `Decision not saved for ${findingId}: ${errorText(error)}`,
      });
    }
  }

  function updateExplanation(
    findingId: string,
    explanation: string,
  ) {
    replaceFinding(findingId, {
      explanation,
    });
  }

  async function saveExplanation(findingId: string) {
    const finding = findings.find(
      (item) => item.finding_id === findingId,
    );

    if (!finding) {
      return;
    }

    const saved =
      savedExplanations.current.get(findingId);

    if (
      saved === undefined ||
      finding.explanation.trim() === saved.trim()
    ) {
      if (!isLive && saved === undefined) {
        savedExplanations.current.set(
          findingId,
          finding.explanation,
        );
      }

      return;
    }

    if (!finding.explanation.trim()) {
      replaceFinding(findingId, {
        explanation: saved,
      });
      setNotice({
        type: "error",
        text: "An explanation cannot be empty; the previous text was restored.",
      });
      return;
    }

    if (!isLive) {
      savedExplanations.current.set(
        findingId,
        finding.explanation,
      );
      replaceFinding(findingId, {
        review_status: "changed",
      });
      return;
    }

    try {
      const result = await patchFinding(findingId, {
        explanation: finding.explanation,
      });

      savedExplanations.current.set(
        findingId,
        result.explanation,
      );
      replaceFinding(findingId, {
        explanation: result.explanation,
        review_status: toReviewStatus(result.status),
      });
    } catch (error) {
      setNotice({
        type: "error",
        text: `Edit not saved for ${findingId}: ${errorText(error)}`,
      });
    }
  }

  function toggleEditingFinding(
    findingId: string,
  ) {
    if (editingFinding === findingId) {
      saveExplanation(findingId);
    } else if (!savedExplanations.current.has(findingId)) {
      const finding = findings.find(
        (item) => item.finding_id === findingId,
      );

      if (finding) {
        savedExplanations.current.set(
          findingId,
          finding.explanation,
        );
      }
    }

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

        source: finding.source,
        version: requirements.find((r) => r.requirement_id === finding.requirement_id)?.version ?? null,
        related_requirement_version: requirements.find((r) => r.requirement_id === finding.related_requirement_id)?.version ?? null,

        finding_id:
          finding.finding_id,

        issue_type:
          finding.issue_type,

        related_requirement_id:
          finding.related_requirement_id ?? null,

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
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-5">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">
              SpecFlow
            </h1>

            <p className="mt-1 text-sm text-gray-500">
              AI Requirements and Test-Planning Assistant
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div
              title={dataSource.detail}
              className={`rounded-lg px-4 py-2 text-sm font-medium ${
                dataSource.mode === "api"
                  ? "bg-green-50 text-green-700"
                  : "bg-yellow-50 text-yellow-700"
              }`}
            >
              {dataSource.label}

              {dataSource.detail && (
                <span className="ml-2 hidden text-xs font-normal opacity-80 md:inline">
                  {dataSource.detail}
                </span>
              )}
            </div>

            <div className="rounded-lg bg-blue-50 px-4 py-2 text-sm font-medium text-blue-700">
              Reviewer Workspace
            </div>
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-7xl px-6 py-8">
        <NavigationTabs
          activeTab={activeTab}
          onTabChange={setActiveTab}
        />

        {notice && activeTab !== "upload" && (
          <div
            className={`mt-6 flex items-start justify-between gap-4 rounded-lg px-4 py-3 text-sm ${
              notice.type === "error"
                ? "bg-red-50 text-red-700"
                : notice.type === "success"
                  ? "bg-green-50 text-green-700"
                  : "bg-blue-50 text-blue-700"
            }`}
          >
            <span>{notice.text}</span>

            <button
              onClick={() => setNotice(null)}
              className="text-xs font-medium opacity-70 hover:opacity-100"
            >
              Dismiss
            </button>
          </div>
        )}

        {activeTab === "upload" && (
          <UploadPanel
            selectedFile={selectedFile}
            onFileChange={handleFileChange}
            onFileDrop={handleFileDrop}
            onViewRequirements={() =>
              setActiveTab("requirements")
            }
            onLoadSample={handleLoadSample}
            isAnalyzing={isAnalyzing}
            notice={notice}
            dataSource={dataSource}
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
            onRegenerateTests={
              isLive ? handleRegenerateTests : undefined
            }
            isBusy={isAnalyzing}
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
