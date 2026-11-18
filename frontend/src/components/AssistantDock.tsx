"use client";

// Week 12: the assistant lives in the bottom-right corner on every tab, with two views: Chat (questions about
// the product and this workspace) and Guided demo (a tour on a pre-loaded specification). Nothing is mounted
// until it is first opened; after that both views stay mounted, so the conversation and the tour survive
// switching views, closing the panel and changing tabs.

import { useState } from "react";
import AssistantPanel from "@/components/AssistantPanel";
import GuidedDemo, {
  type DemoMode,
  type TourProgress,
} from "@/components/GuidedDemo";
import type { AnalyzeResponse } from "@/lib/specflowApi";
import type { Tab } from "@/types/specflow";

export type DockView = "closed" | "chat" | "demo";

function ChatIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className="h-5 w-5"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />
    </svg>
  );
}

export default function AssistantDock({
  view,
  onViewChange,
  isBusy,
  apiOnline,
  locked,
  onLoadDemo,
  onNavigate,
}: {
  view: DockView;
  onViewChange: (view: DockView) => void;
  isBusy: boolean;
  apiOnline: boolean;
  locked: boolean;
  onLoadDemo: (mode: DemoMode) => Promise<AnalyzeResponse | null>;
  onNavigate: (tab: Tab) => void;
}) {
  const [mounted, setMounted] = useState(view !== "closed");
  const [progress, setProgress] = useState<TourProgress>(null);
  const open = view !== "closed";
  if (open && !mounted) setMounted(true); // first open mounts the panel (render-time state update, no effect)

  const viewButton = (id: "chat" | "demo", label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={view === id}
      data-tour={id === "chat" ? "assistant-chat" : undefined}
      onClick={() => onViewChange(id)}
      className={`rounded-md px-3 py-1 text-sm font-medium ${view === id ? "bg-white text-blue-700 shadow-sm" : "text-gray-600 hover:text-gray-900"}`}
    >
      {label}
    </button>
  );

  return (
    <>
      {!open && (
        <button
          type="button"
          onClick={() => onViewChange(progress ? "demo" : "chat")}
          className="fixed bottom-6 right-6 z-40 flex items-center gap-2 rounded-full bg-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg hover:bg-blue-700 focus:outline-none focus:ring-4 focus:ring-blue-300"
        >
          <ChatIcon />
          {progress
            ? `Resume tour (${progress.step} of ${progress.total})`
            : "Ask SpecFlow"}
        </button>
      )}
      {mounted && (
        <section
          aria-label="SpecFlow assistant"
          data-testid="assistant-dock"
          className={`fixed bottom-6 right-6 z-40 flex w-[400px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl border bg-white shadow-2xl ${open ? "" : "hidden"} ${view === "chat" ? "h-[min(600px,calc(100vh-6rem))]" : "max-h-[calc(100vh-6rem)]"}`}
        >
          <header className="flex items-center justify-between gap-2 border-b bg-gray-50 px-3 py-2">
            <div className="flex items-center gap-2 text-blue-700">
              <ChatIcon />
              <h2 className="text-sm font-semibold text-gray-900">
                Ask SpecFlow
              </h2>
            </div>
            <div
              role="tablist"
              aria-label="Assistant view"
              className="flex gap-1 rounded-lg bg-gray-200 p-0.5"
            >
              {viewButton("chat", "Chat")}
              {viewButton("demo", "Guided demo")}
            </div>
            <button
              type="button"
              aria-label="Minimize assistant"
              onClick={() => onViewChange("closed")}
              className="rounded p-1 text-gray-500 hover:bg-gray-200 hover:text-gray-800"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                className="h-5 w-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
              >
                <path d="M6 12h12" />
              </svg>
            </button>
          </header>
          <div
            className={
              view === "chat" ? "flex min-h-0 flex-1 flex-col" : "hidden"
            }
          >
            <AssistantPanel
              isBusy={isBusy}
              online={apiOnline}
              onStartDemo={() => onViewChange("demo")}
            />
          </div>
          <div className={view === "demo" ? "overflow-y-auto" : "hidden"}>
            <GuidedDemo
              apiOnline={apiOnline}
              isBusy={isBusy}
              locked={locked}
              onLoad={onLoadDemo}
              onNavigate={onNavigate}
              onProgress={setProgress}
              onFinish={() => onViewChange("chat")}
            />
          </div>
        </section>
      )}
    </>
  );
}
