"use client";

// Week 12 (Amyn): the read-only reviewer assistant.
// "How do I..." questions are answered from a product guide (pre-loaded, or one the user uploads here);
// workspace and run questions from the stored findings, tests and run history. It cannot change anything.

import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { StageBar, formatSeconds } from "@/components/RunsPanel";
import {
  askAssistant,
  fetchAssistantStatus,
  resetGuide,
  uploadGuide,
  type AssistantAnswer,
  type AssistantStatus,
} from "@/lib/specflowApi";

type Exchange = { question: string; reply: AssistantAnswer | null; failed?: string };

const QUICK_QUESTIONS = [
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
    <span className="rounded bg-gray-100 px-2 py-0.5 text-xs text-gray-700">
      {label}
    </span>
  );
}

export default function AssistantPanel({ isBusy }: { isBusy: boolean }) {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<Exchange[]>([]);
  const [asking, setAsking] = useState(false);
  const [guideMessage, setGuideMessage] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetchAssistantStatus()
      .then(setStatus)
      .catch((err: unknown) =>
        setStatusError(err instanceof Error ? err.message : "Unavailable"),
      );
  }, []);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || asking) return;
    setAsking(true);
    setQuestion("");
    setHistory((h) => [{ question: q, reply: null }, ...h]);
    try {
      const reply = await askAssistant(q);
      setHistory((h) => [{ question: q, reply }, ...h.slice(1)]);
    } catch (err) {
      const failed = err instanceof Error ? err.message : "The assistant did not answer.";
      setHistory((h) => [{ question: q, reply: null, failed }, ...h.slice(1)]);
    } finally {
      setAsking(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }

  async function onGuideChosen(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      const guide = await uploadGuide(file);
      setStatus((s) => (s ? { ...s, guide } : s));
      setGuideMessage(`Using ${guide.name}: ${guide.sections.length} sections.`);
    } catch (err) {
      setGuideMessage(`Guide not loaded: ${err instanceof Error ? err.message : "error"}`);
    }
  }

  async function onGuideReset() {
    try {
      const guide = await resetGuide();
      setStatus((s) => (s ? { ...s, guide } : s));
      setGuideMessage("Back to the built-in SpecFlow guide.");
    } catch (err) {
      setGuideMessage(`Could not reset: ${err instanceof Error ? err.message : "error"}`);
    }
  }

  return (
    <div className="mt-6 grid gap-6 lg:grid-cols-[2fr_1fr]">
      <section className="rounded-lg border bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">Assistant</h2>
            <p className="mt-1 text-sm text-gray-600">
              Ask how to use SpecFlow, or about this workspace and its runs.
              It reads; it never accepts, rejects or edits anything.
            </p>
          </div>
          {status && (
            <span
              className={`rounded px-2 py-1 text-xs font-medium ${status.mode === "model" ? "bg-green-100 text-green-800" : "bg-slate-100 text-slate-700"}`}
              title={status.detail}
            >
              {status.mode === "model"
                ? `Model: ${status.model}`
                : "Offline mode: guide and stored records, no model"}
            </span>
          )}
        </div>
        {statusError && (
          <p role="alert" className="mt-3 rounded bg-yellow-50 p-3 text-sm text-yellow-800">
            Assistant unavailable: {statusError}
          </p>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          {QUICK_QUESTIONS.map((q) => (
            <button
              key={q}
              onClick={() => void ask(q)}
              disabled={asking || !!statusError}
              className="rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs text-blue-800 hover:bg-blue-100 disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>

        <form onSubmit={onSubmit} className="mt-4 flex gap-2">
          <label htmlFor="assistant-question" className="sr-only">
            Question for the assistant
          </label>
          <input
            id="assistant-question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={2000}
            placeholder="e.g. How do I approve a test?"
            className="flex-1 rounded-lg border px-3 py-2 text-sm"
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
          <p className="mt-2 text-xs text-gray-500">
            An analysis is running; answers describe the workspace as it was
            when you asked.
          </p>
        )}

        <ol className="mt-5 space-y-4" aria-live="polite">
          {history.map((ex, i) => (
            <li key={`${history.length - i}-${ex.question}`} className="rounded-lg border p-4">
              <p className="text-sm font-medium text-gray-900">{ex.question}</p>
              {!ex.reply && !ex.failed && (
                <p className="mt-2 text-sm text-gray-500">Looking it up…</p>
              )}
              {ex.failed && (
                <p className="mt-2 text-sm text-red-700">{ex.failed}</p>
              )}
              {ex.reply && (
                <>
                  <p className="mt-2 whitespace-pre-wrap text-sm leading-6 text-gray-800">
                    {ex.reply.answer ?? ex.reply.error}
                  </p>
                  {ex.reply.run && (
                    <div className="mt-2">
                      <StageBar stages={ex.reply.run.stages} />
                      <p className="mt-1 text-xs text-gray-500">
                        Run #{ex.reply.run.history_id} · backend{" "}
                        {formatSeconds(ex.reply.run.backend_s)}
                        {ex.reply.run.end_to_end_s !== undefined &&
                          ` · end to end ${formatSeconds(ex.reply.run.end_to_end_s)}`}
                        {" "}· details on the Live Runs tab
                      </p>
                    </div>
                  )}
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                      {ex.reply.mode === "model" ? "Answered by the model" : "Answered offline"}
                    </span>
                    {(ex.reply.sources ?? []).map((s) => (
                      <SourceChip key={`${s.kind}-${s.id}`} kind={s.kind} id={s.id} />
                    ))}
                  </div>
                  {ex.reply.note && (
                    <p className="mt-2 text-xs text-gray-500">{ex.reply.note}</p>
                  )}
                </>
              )}
            </li>
          ))}
        </ol>
      </section>

      <aside className="h-fit rounded-lg border bg-white p-5 shadow-sm">
        <h3 className="font-semibold text-gray-900">Guide file</h3>
        <p className="mt-1 text-sm text-gray-600">
          &ldquo;How do I&hellip;&rdquo; answers come from this file. Replace it
          with your own guide (.md or .txt) to fit your team&rsquo;s process.
        </p>
        {status && (
          <div className="mt-3 rounded bg-gray-50 p-3 text-sm">
            <p className="font-medium text-gray-900">{status.guide.name}</p>
            <p className="mt-1 text-xs text-gray-500">
              {status.guide.source === "built-in"
                ? "Built-in SpecFlow guide"
                : `Uploaded ${status.guide.uploaded_at ?? ""}`}{" "}
              · {status.guide.sections.length} sections
            </p>
            <ul className="mt-2 max-h-48 space-y-0.5 overflow-auto text-xs text-gray-600">
              {status.guide.sections.map((s) => (
                <li key={s}>· {s}</li>
              ))}
            </ul>
          </div>
        )}
        <input
          ref={fileInput}
          type="file"
          accept=".md,.markdown,.txt"
          className="hidden"
          onChange={(e) => void onGuideChosen(e)}
        />
        <div className="mt-3 flex flex-wrap gap-2">
          <button
            onClick={() => fileInput.current?.click()}
            className="rounded-lg border px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50"
          >
            Upload guide
          </button>
          {status?.guide.source === "uploaded" && (
            <button
              onClick={() => void onGuideReset()}
              className="rounded-lg border px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50"
            >
              Use built-in guide
            </button>
          )}
        </div>
        {guideMessage && (
          <p role="status" className="mt-2 text-xs text-gray-600">
            {guideMessage}
          </p>
        )}
        <p className="mt-4 text-xs text-gray-500">
          The model mode needs SPECFLOW_ASSISTANT=on and an API key on the
          server. Offline mode always works and never calls a model.
        </p>
      </aside>
    </div>
  );
}
