"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
} from "react";
import AssistantDock, { type DockView } from "@/components/AssistantDock";
import FindingsReview from "@/components/FindingsReview";
import NavigationTabs from "@/components/NavigationTabs";
import RequirementsList from "@/components/RequirementsList";
import RunsPanel from "@/components/RunsPanel";
import TraceabilityTable from "@/components/TraceabilityTable";
import UploadPanel, { type AnalysisNotice } from "@/components/UploadPanel";
import type { TestEdits } from "@/components/TestCaseCard";
import {
  initialFindings,
  requirements as mockRequirements,
} from "@/data/mockData";
import {
  analyzeDemo,
  analyzeFile,
  analyzeSample,
  ApiError,
  API_BASE_URL,
  fetchVersions,
  fetchWorkspace,
  patchFinding,
  patchTestCase,
  postClientTiming,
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
import { analysisGaps } from "@/lib/analysisFeedback";
import { buildTraceabilityReport } from "@/lib/traceability";
import type {
  ContractArchivedVersion,
  ContractWorkspace,
} from "@/types/contract";
import type { Tab, ReviewStatus } from "@/types/specflow";

function errorText(error: unknown) {
  return error instanceof Error
    ? error.name === "AbortError"
      ? "The request timed out."
      : error.message
    : "Unexpected error.";
}

// Week 7: a revision upload re-analyses only changed requirements, so detection may be null.
function summarize(result: AnalyzeResponse) {
  const workspace = result.workspace;
  const mock = result.summary.detection?.is_mock
    ? " (offline mock detection, not LLM results)"
    : "";
  const revision = result.summary.revision?.counts;
  if (result.mode === "revision" && revision) {
    return `Revision applied: ${revision.modified} modified, ${revision.added} added, ${revision.removed} removed, ${revision.unchanged} unchanged. Only changed requirements were re-analysed${mock}.`;
  }
  return `Analysed ${workspace.requirements.length} requirements: ${workspace.findings.length} findings and ${workspace.test_cases.length} test cases${mock}.`;
}

export default function Home() {
  const [activeTab, setActiveTab] = useState<Tab>("upload");
  const [selectedFile, setSelectedFile] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<ContractWorkspace | null>(null);
  const [offline, setOffline] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [workspaceBusy, setWorkspaceBusy] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const actionLock = useRef(false);
  const [editingFinding, setEditingFinding] = useState<string | null>(null);
  const [openTestEditors, setOpenTestEditors] = useState(0);
  const editOpen = editingFinding !== null || openTestEditors > 0;
  const trackTestEdit = (open: boolean) =>
    setOpenTestEditors((count) => Math.max(0, count + (open ? 1 : -1)));
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<AnalysisNotice | null>(null);
  const [asRevision, setAsRevision] = useState(false);
  // Week 12: the assistant and the guided demo live in the bottom-right dock, on every tab.
  const [dockView, setDockView] = useState<DockView>("closed");
  const [archivedVersions, setArchivedVersions] = useState<
    ContractArchivedVersion[]
  >([]);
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

  const gaps = workspace ? analysisGaps(workspace).text : "";

  const refreshVersions = useCallback(() => {
    // Best effort: the archived-version list is extra context, never a reason to fail the page.
    fetchVersions()
      .then(setArchivedVersions)
      .catch(() => setArchivedVersions([]));
  }, []);
  const applyWorkspace = useCallback(
    (data: ContractWorkspace) => {
      setWorkspace(data);
      setOffline(false);
      setWorkspaceBusy(false);
      refreshVersions();
    },
    [refreshVersions],
  );
  useEffect(() => {
    let cancelled = false;
    fetchWorkspace()
      .then((data) => {
        if (!cancelled) applyWorkspace(data);
      })
      .catch((error) => {
        if (cancelled) return;
        const busy = error instanceof ApiError && error.status === 409;
        setWorkspaceBusy(busy);
        setOffline(!busy);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [applyWorkspace, refresh]);

  useEffect(() => {
    if (!editOpen) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [editOpen]);

  async function runAnalysis(
    run: () => Promise<AnalyzeResponse>,
    label: string,
  ): Promise<AnalyzeResponse | null> {
    if (actionLock.current || loading) return null;
    if (editOpen) {
      setNotice({
        type: "error",
        text: "Save or discard open edits before analysing another document.",
      });
      return null;
    }
    actionLock.current = true;
    setIsBusy(true);
    setNotice({ type: "info", text: `Analysing ${label}…` });
    const started = performance.now();
    try {
      // Week 12: the same timing is also reported into the run's end-to-end record (Live Runs).
      const result = await run();
      const received = performance.now();
      const elapsed = Math.round(received - started);
      applyWorkspace(result.workspace);
      const historyId = result.history_id;
      if (typeof historyId === "number") {
        // Two frames later the new workspace has been committed and painted.
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            postClientTiming(
              historyId,
              received - started,
              performance.now() - received,
            ).catch(() => {
              // Best effort: a missing timing never affects the review itself.
            });
          }),
        );
      }
      setDrafts({});
      setNotice({
        type: analysisGaps(result.workspace).text ? "warning" : "success",
        text: summarize(result),
        detail: [
          result.input_note,
          `Response time: ${elapsed.toLocaleString()} ms (request through received results).`,
        ]
          .filter(Boolean)
          .join(" · "),
      });
      return result;
    } catch (error) {
      setNotice({
        type: "error",
        text: `Analysis failed: ${errorText(error)}`,
      });
      return null;
    } finally {
      actionLock.current = false;
      setIsBusy(false);
    }
  }
  function analyzeSelectedFile(file: File) {
    setSelectedFile(file.name);
    void runAnalysis(() => analyzeFile(file, asRevision), file.name);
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
        text:
          status === "rejected"
            ? "Finding rejected. Linked tests are excluded from eligible coverage. Regenerate tests to refresh proposals."
            : `Finding decision saved: ${status}.`,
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
    if (explanation === original?.explanation.trim()) {
      discardFindingDraft(id);
      return true;
    }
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
  function discardFindingDraft(id: string) {
    setDrafts((current) => {
      const next = { ...current };
      delete next[id];
      return next;
    });
  }
  function cancelFindingEdit() {
    if (editingFinding) discardFindingDraft(editingFinding);
    setEditingFinding(null);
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
    if (actionLock.current || editOpen) {
      setNotice({
        type: "error",
        text: "Save or discard open edits before regenerating tests.",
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
        type: analysisGaps(result.workspace).generation ? "warning" : "success",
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
    if (!workspace || editOpen || isBusy) return;
    const report = buildTraceabilityReport(workspace);
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.href = url;
    const documents = new Set(
      workspace.requirements.map((r) => r.source_doc).filter(Boolean),
    );
    const source =
      documents.size === 1
        ? [...documents][0]
            ?.replace(/\.[^.]+$/, "")
            .replace(/[^a-zA-Z0-9._-]+/g, "-")
        : "";
    link.download = source
      ? `specflow-traceability-${source}.json`
      : "specflow-traceability.json";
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
        <NavigationTabs
          activeTab={activeTab}
          navigationLocked={editOpen}
          onTabChange={setActiveTab}
        />
        {loading && (
          <p
            role="status"
            className="mt-6 rounded bg-blue-50 p-4 text-blue-700"
          >
            Loading saved workspace…
          </p>
        )}
        {(offline || workspaceBusy) && (
          <p
            role="alert"
            className="mt-6 rounded bg-yellow-50 p-4 text-yellow-800"
          >
            {workspaceBusy
              ? "The workspace is busy with another operation."
              : "Analysis service unavailable. Demo records are read only."}{" "}
            <button
              type="button"
              className="font-semibold underline"
              disabled={loading || isBusy}
              onClick={() => {
                setLoading(true);
                setRefresh((n) => n + 1);
              }}
            >
              Retry connection
            </button>
          </p>
        )}
        {gaps && (
          <p
            role="alert"
            className="mt-6 rounded bg-amber-50 p-4 text-amber-900"
          >
            Analysis needs attention: {gaps}. Review the check results before
            relying on this report.
          </p>
        )}
        {notice && activeTab !== "upload" && (
          <div
            role={notice.type === "error" ? "alert" : "status"}
            className={`mt-6 flex justify-between gap-4 rounded-lg px-4 py-3 text-sm ${notice.type === "error" ? "bg-red-50 text-red-700" : notice.type === "success" ? "bg-green-50 text-green-700" : notice.type === "warning" ? "bg-amber-50 text-amber-900" : "bg-blue-50 text-blue-700"}`}
          >
            <span>{notice.text}</span>
            <button onClick={() => setNotice(null)} className="text-xs">
              Dismiss
            </button>
          </div>
        )}
        {editOpen && (
          <p className="mt-4 text-sm text-blue-700">
            An edit is open. Save or discard it before switching views or
            exporting.
          </p>
        )}
        {activeTab === "upload" && workspace && (
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50 px-4 py-3">
            <p className="text-sm text-blue-900">
              <span className="font-semibold">New to SpecFlow?</span> Watch it
              analyse a pre-loaded specification, with a step-by-step tour of
              every tab.
            </p>
            <button
              type="button"
              onClick={() => setDockView("demo")}
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              Take the guided demo
            </button>
          </div>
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
            asRevision={asRevision}
            onAsRevisionChange={workspace ? setAsRevision : undefined}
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
            onCancelEdit={cancelFindingEdit}
            onStatusChange={updateFindingStatus}
            onExplanationChange={(id, explanation) =>
              setDrafts((current) => ({ ...current, [id]: explanation }))
            }
            onViewTraceability={() => {
              if (!editOpen) setActiveTab("traceability");
            }}
            navigationLocked={editOpen}
            onRegenerateTests={workspace ? handleRegenerateTests : undefined}
            isBusy={isBusy || !workspace}
            onTestSave={workspace ? saveTest : undefined}
            onTestEditChange={trackTestEdit}
          />
        )}
        {activeTab === "traceability" && archivedVersions.length > 0 && (
          <div className="mt-6 rounded-lg border border-slate-300 bg-slate-50 p-4">
            <p className="text-sm font-semibold text-slate-800">
              {archivedVersions.length === 1
                ? "1 earlier version of this document is archived"
                : `${archivedVersions.length} earlier versions of this document are archived`}
            </p>
            <ul className="mt-2 space-y-1 text-sm text-slate-600">
              {archivedVersions.map((version) => (
                <li key={version.version_id}>
                  Version {version.version_id} &middot;{" "}
                  {version.requirements.length} requirements &middot; archived{" "}
                  {version.archived_at}
                </li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-slate-500">
              Decisions made against an archived version are kept for the audit
              trail. Any that no longer apply are marked &ldquo;Needs
              re-review&rdquo; on the finding itself, and are never changed
              automatically.
            </p>
          </div>
        )}
        {activeTab === "runs" && <RunsPanel isAnalyzing={isBusy} />}
        {activeTab === "traceability" && (
          <TraceabilityTable
            requirements={requirements}
            findings={findings}
            tests={tests}
            onExport={exportTraceability}
            exportDisabled={!workspace || requirements.length === 0 || editOpen}
            isBusy={isBusy}
            onTestSave={workspace ? saveTest : undefined}
            onTestEditChange={trackTestEdit}
          />
        )}
      </div>
      <AssistantDock
        view={dockView}
        onViewChange={setDockView}
        isBusy={isBusy || loading}
        apiOnline={workspace !== null && !offline}
        locked={editOpen}
        onLoadDemo={(mode) => {
          setSelectedFile("door_controller_spec_v1.pdf (guided demo)");
          return runAnalysis(
            () => analyzeDemo(mode),
            "the guided demo specification",
          );
        }}
        onNavigate={setActiveTab}
      />
    </main>
  );
}
