"use client";

// Guided demo (Week 12): analyses the pre-loaded specification, then walks the reviewer through each tab,
// highlighting what to look at. Steps and numbers come from lib/guidedTour.ts and the run that just happened.

import { useEffect, useState } from "react";
import {
  fetchDemoInfo,
  type AnalyzeResponse,
  type DemoInfo,
} from "@/lib/specflowApi";
import {
  buildTour,
  targetSelector,
  type TourStep,
  type TourTarget,
} from "@/lib/guidedTour";
import type { Tab } from "@/types/specflow";

export type DemoMode = "auto" | "mock";
export type TourProgress = { step: number; total: number } | null;

const RING = ["outline", "outline-4", "outline-blue-500", "outline-offset-4"];
const ROW = ["bg-blue-50"];

function findTarget(target: TourTarget): HTMLElement | null {
  const selector = targetSelector(target);
  if (!selector) return null;
  const all = Array.from(document.querySelectorAll<HTMLElement>(selector));
  if (target.kind === "traceability")
    return (
      all.find((el) => el.textContent?.includes(target.requirementId)) ?? null
    );
  if (target.kind === "status")
    return (
      all.find((el) =>
        /Analysed|Revision applied/.test(el.textContent ?? ""),
      ) ?? null
    );
  return all[0] ?? null;
}

// Highlight the step's target once it has rendered, and remove the highlight when the step changes.
function useHighlight(step: TourStep | null) {
  useEffect(() => {
    if (!step) return;
    let element: HTMLElement | null = null;
    let added: string[] = [];
    let tries = 0;
    const timer = window.setInterval(() => {
      element = findTarget(step.target);
      if (!element && ++tries < 40) return;
      window.clearInterval(timer);
      if (!element) return;
      if (element instanceof HTMLDetailsElement && !element.open)
        element.open = true;
      const classes = element.tagName === "TR" ? ROW : RING;
      added = classes.filter((c) => !element!.classList.contains(c));
      element.classList.add(...added);
      element.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 100);
    return () => {
      window.clearInterval(timer);
      element?.classList.remove(...added);
    };
  }, [step]);
}

export default function GuidedDemo({
  apiOnline,
  isBusy,
  locked,
  onLoad,
  onNavigate,
  onProgress,
  onFinish,
}: {
  apiOnline: boolean;
  isBusy: boolean;
  locked: boolean; // an edit is open: the tour must not switch tabs
  onLoad: (mode: DemoMode) => Promise<AnalyzeResponse | null>;
  onNavigate: (tab: Tab) => void;
  onProgress: (progress: TourProgress) => void;
  onFinish: () => void;
}) {
  const [info, setInfo] = useState<DemoInfo | null>(null);
  const [infoError, setInfoError] = useState<string | null>(null);
  const [mode, setMode] = useState<DemoMode | null>(null);
  const [phase, setPhase] = useState<"intro" | "loading" | "tour">("intro");
  const [steps, setSteps] = useState<TourStep[]>([]);
  const [index, setIndex] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const step = phase === "tour" ? (steps[index] ?? null) : null;
  useHighlight(step);

  useEffect(() => {
    if (!apiOnline) return;
    let cancelled = false;
    fetchDemoInfo()
      .then((d) => !cancelled && setInfo(d))
      .catch(
        (e: unknown) =>
          !cancelled &&
          setInfoError(e instanceof Error ? e.message : String(e)),
      );
    return () => {
      cancelled = true;
    };
  }, [apiOnline]);

  const chosen: DemoMode = mode ?? (info?.live_available ? "auto" : "mock");

  useEffect(() => {
    if (step?.tab && !locked) onNavigate(step.tab);
    onProgress(step ? { step: index + 1, total: steps.length } : null);
    // onNavigate/onProgress are stable setters from the page
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, locked]);

  async function start() {
    setError(null);
    setPhase("loading");
    const started = performance.now();
    const result = await onLoad(chosen);
    if (!result) {
      setPhase("intro");
      setError(
        "The demo could not run. See the message on the page, then try again.",
      );
      return;
    }
    setSteps(
      buildTour({
        workspace: result.workspace,
        filename: info?.filename ?? "the demo specification",
        pages: result.document?.pages?.length ?? 0,
        seconds: (performance.now() - started) / 1000,
        isMock: Boolean(result.summary.detection?.is_mock),
        historyId:
          typeof result.history_id === "number" ? result.history_id : null,
      }),
    );
    setIndex(0);
    setPhase("tour");
  }

  function end() {
    setPhase("intro");
    setSteps([]);
    onProgress(null);
  }

  if (phase === "tour" && step) {
    const last = index === steps.length - 1;
    return (
      <div className="p-4" aria-live="polite" data-testid="guided-demo-step">
        <p className="text-xs font-medium uppercase tracking-wide text-blue-700">
          Step {index + 1} of {steps.length}
        </p>
        <h3 className="mt-1 font-semibold text-gray-900">{step.title}</h3>
        <p className="mt-2 text-sm leading-6 text-gray-700">{step.body}</p>
        {locked && (
          <p className="mt-2 text-xs text-amber-800">
            An edit is open. Save or discard it so the tour can switch tabs.
          </p>
        )}
        <div className="mt-4 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={end}
            className="text-sm text-gray-500 underline"
          >
            End tour
          </button>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={index === 0}
              onClick={() => setIndex((i) => i - 1)}
              className="rounded-lg border px-3 py-1.5 text-sm text-gray-700 disabled:opacity-40"
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => {
                if (last) {
                  end();
                  onFinish();
                } else setIndex((i) => i + 1);
              }}
              className="rounded-lg bg-blue-600 px-4 py-1.5 text-sm font-medium text-white"
            >
              {last ? "Finish" : "Next"}
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (phase === "loading")
    return (
      <div className="p-4" aria-live="polite">
        <h3 className="font-semibold text-gray-900">
          Analysing {info?.filename ?? "the demo specification"}…
        </h3>
        <p className="mt-2 text-sm leading-6 text-gray-700">
          Extraction, candidate pairs, detection and test generation are running
          now, exactly as for an upload.{" "}
          {chosen === "auto" && info?.live_available
            ? "On the live model this takes about 40 seconds."
            : "The quick run takes a moment."}
        </p>
        <button
          type="button"
          onClick={() => onNavigate("runs")}
          className="mt-3 text-sm font-medium text-blue-700 underline"
        >
          Watch it in Live Runs
        </button>
      </div>
    );

  return (
    <div className="p-4">
      <h3 className="font-semibold text-gray-900">Guided demo</h3>
      <p className="mt-2 text-sm leading-6 text-gray-700">
        See SpecFlow work end to end on a pre-loaded specification
        {info ? ` (${info.filename}, a two-page PDF)` : ""}. I&rsquo;ll run the
        analysis, then take you through each tab and point out what to look at.
        About two minutes.
      </p>
      {!apiOnline ? (
        <p className="mt-3 rounded bg-yellow-50 p-3 text-sm text-yellow-800">
          The analysis service is not running, so the demo cannot load. Start
          the backend, then use Retry connection on the page.
        </p>
      ) : infoError ? (
        <p className="mt-3 rounded bg-yellow-50 p-3 text-sm text-yellow-800">
          Demo unavailable: {infoError}
        </p>
      ) : info && !info.available ? (
        <p className="mt-3 rounded bg-yellow-50 p-3 text-sm text-yellow-800">
          The demo document ({info.filename}) is missing on the server.
        </p>
      ) : (
        <fieldset className="mt-3 space-y-2 text-sm">
          <legend className="sr-only">How the demo runs</legend>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="demo-mode"
              checked={chosen === "auto"}
              disabled={!info?.live_available}
              onChange={() => setMode("auto")}
              className="mt-1"
            />
            <span>
              <span className="font-medium">Live model</span>{" "}
              <span className="text-gray-500">
                {info?.live_available
                  ? "(about 40 s, real model findings)"
                  : "(not configured on this server)"}
              </span>
            </span>
          </label>
          <label className="flex items-start gap-2">
            <input
              type="radio"
              name="demo-mode"
              checked={chosen === "mock"}
              onChange={() => setMode("mock")}
              className="mt-1"
            />
            <span>
              <span className="font-medium">Quick run</span>{" "}
              <span className="text-gray-500">
                (instant, offline keyword detector, labelled mock)
              </span>
            </span>
          </label>
        </fieldset>
      )}
      <p className="mt-3 text-xs text-gray-500">
        This replaces the current workspace. A different previous workspace is
        archived first; re-running the demo keeps your decisions.
      </p>
      {error && (
        <p role="alert" className="mt-2 text-sm text-red-700">
          {error}
        </p>
      )}
      <button
        type="button"
        onClick={() => void start()}
        disabled={
          !apiOnline || !info?.available || isBusy || locked || !!infoError
        }
        className="mt-3 w-full rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
      >
        Start guided demo
      </button>
    </div>
  );
}
