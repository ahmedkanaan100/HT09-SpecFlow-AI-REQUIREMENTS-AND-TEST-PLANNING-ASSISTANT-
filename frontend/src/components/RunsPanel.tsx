"use client";

// Week 12 (Amyn): every analysis, stage by stage, across all four modules and this browser.
// Polls GET /api/runs: every 1.5 s while an analysis is running, every 15 s otherwise.

import { useEffect, useState } from "react";
import {
  fetchRuns,
  type ActiveRun,
  type RunRecord,
  type RunStage,
  type RunsResponse,
} from "@/lib/specflowApi";

// One colour per owning module, so the bar shows whose part of the run took the time.
const OWNER_STYLE: Record<string, { bar: string; dot: string; name: string }> = {
  A: { bar: "bg-sky-500", dot: "bg-sky-500", name: "Student A · extraction" },
  B: { bar: "bg-amber-500", dot: "bg-amber-500", name: "Student B · candidate pairs" },
  C: { bar: "bg-blue-700", dot: "bg-blue-700", name: "Student C · detection and tests" },
  D: { bar: "bg-emerald-600", dot: "bg-emerald-600", name: "Student D · reviewer UI" },
};

function ownerKey(owner: string) {
  const match = owner.match(/Student ([ABCD])/);
  return match ? match[1] : "C";
}

export function formatSeconds(seconds: number | null | undefined) {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  return `${seconds.toFixed(1)} s`;
}

function detailText(stage: RunStage) {
  const d = stage.detail ?? {};
  const parts: string[] = [];
  if (d.requirements !== undefined) parts.push(`${d.requirements} requirements`);
  if (d.format) parts.push(String(d.format));
  if (d.pairs !== undefined) parts.push(`${d.pairs} pairs (${d.source})`);
  if (d.llm_calls !== undefined) parts.push(`${d.llm_calls} model calls`);
  if (d.findings !== undefined) parts.push(`${d.findings} findings`);
  if (d.ungrounded_rejections) parts.push(`${d.ungrounded_rejections} rejected by validator`);
  if (d.tests !== undefined) parts.push(`${d.tests} tests`);
  if (d.round_trip_s !== undefined) parts.push(`request round trip ${formatSeconds(Number(d.round_trip_s))}`);
  return parts.join(" · ");
}

export function StageBar({ stages }: { stages: RunStage[] }) {
  const timed = stages.filter((s) => (s.seconds ?? 0) > 0);
  const total = timed.reduce((sum, s) => sum + (s.seconds ?? 0), 0);
  if (total === 0) return null;
  return (
    <div
      className="mt-3 flex h-4 w-full overflow-hidden rounded bg-gray-100"
      role="img"
      aria-label="Time spent per stage"
    >
      {timed.map((stage) => {
        const share = ((stage.seconds ?? 0) / total) * 100;
        return (
          <div
            key={stage.key}
            title={`${stage.label} (${stage.owner}): ${formatSeconds(stage.seconds)}`}
            className={`${OWNER_STYLE[ownerKey(stage.owner)].bar} h-full border-r border-white last:border-r-0`}
            style={{ width: `${Math.max(share, 0.8)}%` }}
          />
        );
      })}
    </div>
  );
}

function OwnerLegend() {
  return (
    <div className="flex flex-wrap gap-4 text-xs text-gray-600">
      {Object.entries(OWNER_STYLE).map(([key, style]) => (
        <span key={key} className="flex items-center gap-1.5">
          <span className={`inline-block h-2.5 w-2.5 rounded-sm ${style.dot}`} />
          {style.name}
        </span>
      ))}
    </div>
  );
}

function StageTable({ stages }: { stages: RunStage[] }) {
  return (
    <table className="mt-3 w-full text-left text-sm">
      <thead>
        <tr className="border-b text-xs uppercase tracking-wide text-gray-500">
          <th className="py-1.5 pr-3 font-medium">Stage</th>
          <th className="py-1.5 pr-3 font-medium">Module</th>
          <th className="py-1.5 pr-3 text-right font-medium">Time</th>
          <th className="py-1.5 font-medium">What happened</th>
        </tr>
      </thead>
      <tbody>
        {stages.map((stage) => (
          <tr key={stage.key} className="border-b last:border-b-0">
            <td className="py-1.5 pr-3 text-gray-900">{stage.label}</td>
            <td className="py-1.5 pr-3">
              <span className="flex items-center gap-1.5 text-gray-600">
                <span
                  className={`inline-block h-2 w-2 rounded-sm ${OWNER_STYLE[ownerKey(stage.owner)].dot}`}
                />
                {stage.owner}
              </span>
            </td>
            <td className="py-1.5 pr-3 text-right tabular-nums text-gray-900">
              {stage.seconds === null ? (
                <span className="text-gray-400">{stage.state}</span>
              ) : (
                formatSeconds(stage.seconds)
              )}
            </td>
            <td className="py-1.5 text-gray-600">{detailText(stage)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ActiveRunCard({ run }: { run: ActiveRun }) {
  return (
    <section
      className="rounded-lg border-2 border-blue-300 bg-blue-50 p-5"
      aria-live="polite"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold text-blue-900">
          Running now: {run.label}
        </h3>
        <span className="text-sm tabular-nums text-blue-800">
          {formatSeconds(run.elapsed_s)} elapsed · now: {run.current.replace("_", " ")}
        </span>
      </div>
      <StageTable stages={run.stages} />
    </section>
  );
}

function RunCard({ run, open, onToggle }: { run: RunRecord; open: boolean; onToggle: () => void }) {
  return (
    <section
      data-run-id={run.history_id}
      className="rounded-lg border bg-white p-5 shadow-sm"
    >
      <button
        onClick={onToggle}
        className="flex w-full flex-wrap items-center justify-between gap-3 text-left"
        aria-expanded={open}
      >
        <div>
          <h3 className="font-semibold text-gray-900">
            Run #{run.history_id} · {run.label}
          </h3>
          <p className="mt-1 text-xs text-gray-500">
            {run.started_at} · {run.mode} analysis ·{" "}
            {run.counts.requirements ?? 0} requirements,{" "}
            {run.counts.findings ?? 0} findings, {run.counts.test_cases ?? 0}{" "}
            tests, {run.counts.llm_calls ?? 0} model calls
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span
            className={`rounded px-2 py-0.5 text-xs font-medium ${run.is_mock ? "bg-yellow-100 text-yellow-800" : "bg-green-100 text-green-800"}`}
          >
            {run.is_mock ? "Offline mock" : `Live · ${run.model}`}
          </span>
          {run.status === "error" && (
            <span className="rounded bg-red-100 px-2 py-0.5 text-xs font-medium text-red-700">
              Failed
            </span>
          )}
          <span className="tabular-nums text-gray-700">
            Backend {formatSeconds(run.backend_s)}
          </span>
          {run.end_to_end_s !== undefined && (
            <span className="tabular-nums font-semibold text-gray-900">
              End to end {formatSeconds(run.end_to_end_s)}
            </span>
          )}
        </div>
      </button>
      <StageBar stages={run.stages} />
      {open && (
        <>
          {run.error && (
            <p className="mt-3 rounded bg-red-50 p-2 text-sm text-red-700">
              {run.error}
            </p>
          )}
          <StageTable stages={run.stages} />
        </>
      )}
    </section>
  );
}

export default function RunsPanel({ isAnalyzing }: { isAnalyzing: boolean }) {
  const [data, setData] = useState<RunsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const live = isAnalyzing || Boolean(data?.active);

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      fetchRuns()
        .then((next) => {
          if (cancelled) return;
          setData(next);
          setError(null);
        })
        .catch((err: unknown) => {
          if (!cancelled) setError(err instanceof Error ? err.message : "Unavailable");
        });
    void load();
    const timer = setInterval(load, live ? 1500 : 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [live]);

  const latest = data?.history[0];
  const shownOpen = openId ?? latest?.history_id ?? null;

  return (
    <div className="mt-6 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">Live Runs</h2>
          <p className="mt-1 max-w-3xl text-sm text-gray-600">
            Every analysis, newest first, timed across all four modules and
            this browser. The last stage is measured here, from sending the
            request to the screen updating.
          </p>
        </div>
        <OwnerLegend />
      </div>
      {error && (
        <p role="alert" className="rounded bg-yellow-50 p-3 text-sm text-yellow-800">
          Run history unavailable: {error}
        </p>
      )}
      {data?.active && <ActiveRunCard run={data.active} />}
      {data && data.history.length === 0 && !data.active && (
        <p className="rounded-lg border border-dashed bg-white p-6 text-sm text-gray-500">
          No runs yet. Upload a document or load the sample set, then come
          back here to watch it run.
        </p>
      )}
      {data?.history.map((run) => (
        <RunCard
          key={run.history_id}
          run={run}
          open={shownOpen === run.history_id}
          onToggle={() =>
            setOpenId(shownOpen === run.history_id ? -1 : run.history_id)
          }
        />
      ))}
    </div>
  );
}
