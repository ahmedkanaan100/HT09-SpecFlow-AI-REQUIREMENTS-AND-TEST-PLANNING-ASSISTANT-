"use client";

// Week 12 (Amyn): the read-only reviewer assistant, shown in the corner dock (AssistantDock) on every tab.
// "How do I..." questions are answered from a product guide (pre-loaded, or one the user uploads here);
// workspace and run questions from the stored findings, tests and run history. It cannot change anything.

import { useEffect, useRef, useState, type FormEvent } from "react";
import { StageBar, formatSeconds } from "@/components/RunsPanel";
import { reflow } from "@/lib/textFormat";
import {
  askAssistant,
  fetchAssistantStatus,
  resetGuide,
  uploadGuide,
  type AssistantAnswer,
  type AssistantStatus,
} from "@/lib/specflowApi";

type Exchange = {
  id: number;
  question: string;
  reply: AssistantAnswer | null;
  failed?: string;
};

export const QUICK_QUESTIONS = [
  "How do I upload a revised version?",
  "How long did the last run take?",
  "Which tests rest on an assumption?",
  "Which findings are still pending?",
  "What changed in the last revision?",
  "What does the amber panel on a test mean?",
];

function SourceChip({ kind, id }: { kind: string; id: string }) {
  const label =
    kind === "guide" ? `Guide: ${id}` : kind === "run" ? `Run #${id}` : id;
  return (
    <span className="rounded bg-white px-2 py-0.5 text-xs text-gray-700 ring-1 ring-gray-200">
      {label}
    </span>
  );
}

export default function AssistantPanel({
  isBusy,
  online = true,
  onStartDemo,
}: {
  isBusy: boolean;
  online?: boolean; // re-check when the analysis service comes back (Retry connection)
  onStartDemo?: () => void;
}) {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<Exchange[]>([]);
  const [asking, setAsking] = useState(false);
  const [guideMessage, setGuideMessage] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const nextId = useRef(1);

  useEffect(() => {
    let cancelled = false;
    fetchAssistantStatus()
      .then((next) => {
        if (cancelled) return;
        setStatus(next);
        setStatusError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const offline = err instanceof TypeError || !(err instanceof Error);
        setStatusError(
          offline
            ? "the analysis service is not running. Start the backend, then use Retry connection."
            : err.message,
        );
      });
    return () => {
      cancelled = true;
    };
  }, [online]);

  // Keep the newest exchange in view, like a chat.
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [history]);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || asking) return;
    const id = nextId.current++;
    setAsking(true);
    setQuestion("");
    setHistory((h) => [...h, { id, question: q, reply: null }]);
    const settle = (patch: Partial<Exchange>) =>
      setHistory((h) =>
        h.map((ex) => (ex.id === id ? { ...ex, ...patch } : ex)),
      );
    try {
      settle({ reply: await askAssistant(q) });
    } catch (err) {
      settle({
        failed:
          err instanceof Error ? err.message : "The assistant did not answer.",
      });
    } finally {
      setAsking(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  // The picker is created on demand and never added to the page, so the upload tab's file input stays the only one.
  function chooseGuide() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = ".md,.markdown,.txt";
    input.onchange = () => {
      const file = input.files?.[0];
      if (file) void onGuideChosen(file);
    };
    input.click();
  }

  async function onGuideChosen(file: File) {
    try {
      const guide = await uploadGuide(file);
      setStatus((s) => (s ? { ...s, guide } : s));
      setGuideMessage(
        `Using ${guide.name}: ${guide.sections.length} sections.`,
      );
    } catch (err) {
      setGuideMessage(
        `Guide not loaded: ${err instanceof Error ? err.message : "error"}`,
      );
    }
  }

  async function onGuideReset() {
    try {
      const guide = await resetGuide();
      setStatus((s) => (s ? { ...s, guide } : s));
      setGuideMessage("Back to the built-in SpecFlow guide.");
    } catch (err) {
      setGuideMessage(
        `Could not reset: ${err instanceof Error ? err.message : "error"}`,
      );
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 border-b px-4 py-2">
        <p className="text-xs text-gray-500">
          Reads only: never accepts, rejects or edits.
        </p>
        {status && (
          <span
            className={`shrink-0 rounded px-2 py-0.5 text-xs font-medium ${status.mode === "model" ? "bg-green-100 text-green-800" : "bg-slate-100 text-slate-700"}`}
            title={status.detail}
          >
            {status.mode === "model"
              ? `Model: ${status.model}`
              : "Offline mode"}
          </span>
        )}
      </div>

      <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {statusError && (
          <p
            role="alert"
            className="rounded bg-yellow-50 p-3 text-sm text-yellow-800"
          >
            Assistant unavailable: {statusError}
          </p>
        )}
        {history.length === 0 && !statusError && (
          <div className="rounded-lg bg-gray-50 p-3 text-sm text-gray-700">
            <p>
              Hi! Ask me how to use SpecFlow, or about this workspace and its
              runs. Answers cite the guide section or the IDs they come from.
            </p>
            {onStartDemo && (
              <p className="mt-2">
                New here?{" "}
                <button
                  type="button"
                  onClick={onStartDemo}
                  className="font-medium text-blue-700 underline"
                >
                  Take the guided demo
                </button>{" "}
                on a pre-loaded specification.
              </p>
            )}
          </div>
        )}
        <ol className="space-y-3" aria-live="polite">
          {history.map((ex) => (
            <li
              key={ex.id}
              data-testid="assistant-exchange"
              className="space-y-2"
            >
              <p className="ml-8 rounded-2xl rounded-br-sm bg-blue-600 px-3 py-2 text-sm text-white">
                {ex.question}
              </p>
              <div className="mr-4 rounded-2xl rounded-bl-sm bg-gray-100 px-3 py-2 text-sm text-gray-800">
                {!ex.reply && !ex.failed && (
                  <p className="text-gray-500">Looking it up…</p>
                )}
                {ex.failed && <p className="text-red-700">{ex.failed}</p>}
                {ex.reply && (
                  <>
                    <p className="whitespace-pre-wrap leading-6">
                      {reflow(ex.reply.answer ?? ex.reply.error ?? "")}
                    </p>
                    {ex.reply.run && (
                      <div className="mt-2">
                        <StageBar stages={ex.reply.run.stages} />
                        <p className="mt-1 text-xs text-gray-500">
                          Run #{ex.reply.run.history_id} · backend{" "}
                          {formatSeconds(ex.reply.run.backend_s)}
                          {ex.reply.run.end_to_end_s !== undefined &&
                            ` · end to end ${formatSeconds(ex.reply.run.end_to_end_s)}`}{" "}
                          · details on Live Runs
                        </p>
                      </div>
                    )}
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <span className="rounded bg-slate-200 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {ex.reply.mode === "model"
                          ? "Answered by the model"
                          : "Answered offline"}
                      </span>
                      {(ex.reply.sources ?? []).map((s) => (
                        <SourceChip
                          key={`${s.kind}-${s.id}`}
                          kind={s.kind}
                          id={s.id}
                        />
                      ))}
                    </div>
                    {ex.reply.note && (
                      <p className="mt-1 text-xs text-gray-500">
                        {ex.reply.note}
                      </p>
                    )}
                  </>
                )}
              </div>
            </li>
          ))}
        </ol>
      </div>

      <div className="border-t px-4 pb-3 pt-2">
        <div
          data-tour="assistant-suggestions"
          className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-2"
        >
          {QUICK_QUESTIONS.map((q) => (
            <button
              key={q}
              onClick={() => void ask(q)}
              disabled={asking || !!statusError}
              className="shrink-0 rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs text-blue-800 hover:bg-blue-100 disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>
        <form onSubmit={onSubmit} className="flex gap-2">
          <label htmlFor="assistant-question" className="sr-only">
            Question for the assistant
          </label>
          <input
            id="assistant-question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={2000}
            placeholder="e.g. How do I approve a test?"
            className="min-w-0 flex-1 rounded-lg border px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={asking || !question.trim() || !!statusError}
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {asking ? "Thinking…" : "Ask"}
          </button>
        </form>
        {isBusy && (
          <p className="mt-1 text-xs text-gray-500">
            An analysis is running; answers describe the workspace as it was
            when you asked.
          </p>
        )}

        <details className="mt-2 text-xs text-gray-600">
          <summary className="cursor-pointer text-gray-500">
            Guide file
            {status ? `: ${status.guide.name}` : ""}
          </summary>
          <p className="mt-1">
            &ldquo;How do I&hellip;&rdquo; answers come from this file
            {status
              ? ` (${status.guide.source === "built-in" ? "built-in SpecFlow guide" : `uploaded ${status.guide.uploaded_at ?? ""}`}, ${status.guide.sections.length} sections)`
              : ""}
            . Replace it with your own guide (.md or .txt) to fit your
            team&rsquo;s process.
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              onClick={chooseGuide}
              className="rounded-lg border px-2.5 py-1 text-gray-700 hover:bg-gray-50"
            >
              Upload guide
            </button>
            {status?.guide.source === "uploaded" && (
              <button
                onClick={() => void onGuideReset()}
                className="rounded-lg border px-2.5 py-1 text-gray-700 hover:bg-gray-50"
              >
                Use built-in guide
              </button>
            )}
          </div>
          {guideMessage && <p className="mt-1">{guideMessage}</p>}
          <p className="mt-2 text-gray-500">
            Model mode needs SPECFLOW_ASSISTANT=on and an API key on the server.
            Offline mode always works and never calls a model.
          </p>
        </details>
      </div>
    </div>
  );
}
