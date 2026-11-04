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
import UploadPanel, { type AnalysisNotice } from "@/components/UploadPanel";
import type { TestEdits } from "@/components/TestCaseCard";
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
  patchTestCase,
  regenerateTests,
  type AnalyzeResponse,
} from "@/lib/specflowApi";
import {
  toContractStatus,
  toDataSource,
  toFindings,
  toRequirements,
  toTestCase,
} from "@/lib/specflowAdapter";
import { buildTraceabilityReport } from "@/lib/traceability";
import type { ContractWorkspace } from "@/types/contract";
import type { Tab, ReviewStatus } from "@/types/specflow";

function errorText(error: unknown) {
  return error instanceof Error
    ? error.name === "AbortError"
      ? "The request timed out."
      : error.message
    : "Unexpected error.";
}

export default function Home() {
  const [activeTab, setActiveTab] = useState<Tab>("upload");
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<ContractWorkspace | null>(null);
  const [offline, setOffline] = useState(false);
  const [loading, setLoading] = useState(true);
  const [isBusy, setIsBusy] = useState(false);
  const actionLock = useRef(false);
  const [editingFinding, setEditingFinding] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<AnalysisNotice | null>(null);
  const requirements = workspace
    ? toRequirements(workspace)
    : offline
      ? mockRequirements
      : [];
  const savedFindings = workspace
    ? toFindings(workspace)
    : offline
      ? initialFindings
      : [];
  const findings = savedFindings.map((finding) => ({
    ...finding,
    explanation: drafts[finding.finding_id] ?? finding.explanation,
  }));
  const tests = workspace
    ? workspace.test_cases.map(toTestCase)
    : offline
      ? initialFindings.flatMap((f) => (f.test_case ? [f.test_case] : []))
      : [];
  const dataSource = workspace
    ? toDataSource(workspace)
    : {
        mode: "mock" as const,
        label: loading ? "Connecting…" : "Offline demo · read only",
        detail: loading
          ? undefined
          : `Analysis service unavailable (${API_BASE_URL})`,
      };

  const applyWorkspace = useCallback((data: ContractWorkspace) => {
    setWorkspace(data);
    setOffline(false);
  }, []);
  useEffect(() => {
    let cancelled = false;
    fetchWorkspace()
      .then((data) => {
        if (!cancelled) applyWorkspace(data);
      })
      .catch(() => {
        if (!cancelled) setOffline(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [applyWorkspace]);

  async function runAnalysis(
    run: () => Promise<AnalyzeResponse>,
    label: string,
  ) {
    if (actionLock.current) return;
    if (editingFinding) {
      setNotice({
        type: "error",
        text: "Save the finding edit before analysing another document.",
      });
      return;
    }
    actionLock.current = true;
    setIsBusy(true);
    setNotice({ type: "info", text: `Analysing ${label}…` });
    try {
      const result = await run();
      applyWorkspace(result.workspace);
      setDrafts({});
      setNotice({
        type: "success",
        text: `Analysed ${result.workspace.requirements.length} requirements: ${result.workspace.findings.length} findings and ${result.workspace.test_cases.length} test cases${result.summary.detection.is_mock ? " (offline mock detection, not LLM results)" : ""}.`,
        detail: result.input_note,
      });
    } catch (error) {
      setNotice({
        type: "error",
        text: `Analysis failed: ${errorText(error)}`,
      });
    } finally {
      actionLock.current = false;
      setIsBusy(false);
    }
  }
  function analyzeSelectedFile(file: File) {
    setSelectedFile(file.name);
    void runAnalysis(() => analyzeFile(file), file.name);
  }
  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) analyzeSelectedFile(file);
    event.target.value = "";
  }

  async function updateFindingStatus(id: string, status: ReviewStatus) {
    if (!workspace || actionLock.current) return;
    actionLock.current = true;
    setIsBusy(true);
    try {
      const saved = await patchFinding(id, {
        status: toContractStatus(status),
      });
      setWorkspace(
        (current) =>
          current && {
            ...current,
            findings: current.findings.map((f) =>
              f.finding_id === id ? saved : f,
            ),
          },
      );
      setNotice({
        type: "success",
        text: `Finding decision saved: ${status}. Rejected findings and their tests are excluded from eligible coverage. Regenerate tests to refresh proposals.`,
      });
    } catch (error) {
      setNotice({
        type: "error",
        text: `Decision not saved: ${errorText(error)}`,
      });
    } finally {
      actionLock.current = false;
      setIsBusy(false);
    }
  }

  async function saveExplanation(id: string): Promise<boolean> {
    const original = savedFindings.find((f) => f.finding_id === id);
    const explanation = (drafts[id] ?? original?.explanation ?? "").trim();
    if (!explanation) {
      setNotice({ type: "error", text: "An explanation cannot be empty." });
      return false;
    }
    if (explanation === original?.explanation.trim()) return true;
    if (!workspace || actionLock.current) return false;
    actionLock.current = true;
    setIsBusy(true);
    try {
      const saved = await patchFinding(id, { explanation });
      setWorkspace(
        (current) =>
          current && {
            ...current,
            findings: current.findings.map((f) =>
              f.finding_id === id ? saved : f,
            ),
          },
      );
      setDrafts((current) => {
        const next = { ...current };
        delete next[id];
        return next;
      });
      setNotice({ type: "success", text: "Finding edit saved." });
      return true;
    } catch (error) {
      setNotice({ type: "error", text: `Edit not saved: ${errorText(error)}` });
      return false;
    } finally {
      actionLock.current = false;
      setIsBusy(false);
    }
  }
  async function toggleEditingFinding(id: string) {
    if (editingFinding && !(await saveExplanation(editingFinding))) return;
    setEditingFinding((current) => (current === id ? null : id));
  }
  async function saveTest(id: string, edits: TestEdits): Promise<boolean> {
    if (!workspace || actionLock.current) return false;
    actionLock.current = true;
    setIsBusy(true);
    try {
      const saved = await patchTestCase(id, edits);
      setWorkspace(
        (current) =>
          current && {
            ...current,
            test_cases: current.test_cases.map((test) =>
              test.test_case_id === id ? saved : test,
            ),
          },
      );
      setNotice({
        type: "success",
        text: `Test review saved: ${saved.status}.`,
      });
      return true;
    } catch (error) {
      setNotice({
        type: "error",
        text: `Test review not saved: ${errorText(error)}`,
      });
      return false;
    } finally {
      actionLock.current = false;
      setIsBusy(false);
    }
  }
  async function handleRegenerateTests() {
    if (actionLock.current || editingFinding) {
      setNotice({
        type: "error",
        text: "Save the finding edit before regenerating tests.",
      });
      return;
    }
    actionLock.current = true;
    setIsBusy(true);
    setNotice({ type: "info", text: "Regenerating test cases…" });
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
      actionLock.current = false;
      setIsBusy(false);
    }
  }
  function exportTraceability() {
    if (!workspace || editingFinding || isBusy) return;
    const report = buildTraceabilityReport(workspace);
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "specflow-traceability.json";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    setNotice({
      type: "success",
      text: `Traceability report exported: ${report.requirements.length} requirements and ${report.test_cases.length} tests. ${report.provenance.validation_mode === "offline_mock" ? "Offline mock analysis." : ""}`,
    });
  }

  return (
    <main className="min-h-screen bg-gray-50 text-gray-900">
      <header className="border-b bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-6 py-5">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">SpecFlow</h1>
            <p className="mt-1 text-sm text-gray-500">
              AI Requirements and Test-Planning Assistant
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <div
              title={dataSource.detail}
              className={`rounded-lg px-4 py-2 text-sm font-medium ${workspace ? "bg-green-50 text-green-700" : "bg-yellow-50 text-yellow-700"}`}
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
        <NavigationTabs activeTab={activeTab} onTabChange={setActiveTab} />
        {loading && (
          <p
            role="status"
            className="mt-6 rounded bg-blue-50 p-4 text-blue-700"
          >
            Loading saved workspace…
          </p>
        )}
        {offline && (
          <p
            role="alert"
            className="mt-6 rounded bg-yellow-50 p-4 text-yellow-800"
          >
            Analysis service unavailable. These demo records are read only;
            upload after reconnecting to save reviews and export a report.
          </p>
        )}
        {notice && activeTab !== "upload" && (
          <div
            role={notice.type === "error" ? "alert" : "status"}
            className={`mt-6 flex justify-between gap-4 rounded-lg px-4 py-3 text-sm ${notice.type === "error" ? "bg-red-50 text-red-700" : notice.type === "success" ? "bg-green-50 text-green-700" : "bg-blue-50 text-blue-700"}`}
          >
            <span>{notice.text}</span>
            <button onClick={() => setNotice(null)} className="text-xs">
              Dismiss
            </button>
          </div>
        )}
        {editingFinding && (
          <p className="mt-4 text-sm text-blue-700">
            Finding edit open. Choose Done to save before exporting or running
            analysis.
          </p>
        )}
        {activeTab === "upload" && (
          <UploadPanel
            selectedFile={selectedFile}
            onFileChange={handleFileChange}
            onFileDrop={analyzeSelectedFile}
            onViewRequirements={() => setActiveTab("requirements")}
            onLoadSample={() => {
              setSelectedFile("week3_hand_tagged_set (sample)");
              void runAnalysis(analyzeSample, "the Week 3 sample set");
            }}
            isAnalyzing={isBusy || loading}
            notice={notice}
            dataSource={dataSource}
          />
        )}
        {activeTab === "requirements" && (
          <RequirementsList
            requirements={requirements}
            onReviewFindings={() => setActiveTab("findings")}
          />
        )}
        {activeTab === "findings" && (
          <FindingsReview
            findings={findings}
            tests={tests}
            editingFinding={editingFinding}
            onEditToggle={toggleEditingFinding}
            onStatusChange={updateFindingStatus}
            onExplanationChange={(id, explanation) =>
              setDrafts((current) => ({ ...current, [id]: explanation }))
            }
            onViewTraceability={() => setActiveTab("traceability")}
            onRegenerateTests={workspace ? handleRegenerateTests : undefined}
            isBusy={isBusy || !workspace}
            onTestSave={workspace ? saveTest : undefined}
          />
        )}
        {activeTab === "traceability" && (
          <TraceabilityTable
            requirements={requirements}
            findings={findings}
            tests={tests}
            onExport={exportTraceability}
            exportDisabled={
              !workspace || requirements.length === 0 || editingFinding !== null
            }
            isBusy={isBusy}
            onTestSave={workspace ? saveTest : undefined}
          />
        )}
      </div>
    </main>
  );
}
