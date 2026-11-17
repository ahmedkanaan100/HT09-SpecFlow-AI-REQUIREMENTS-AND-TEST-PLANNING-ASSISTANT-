"""Run history and live stage tracking for analyses made through the API (Week 12).

Why it exists
-------------
The FLC asked to see the whole system working together, frontend and backend, with end-to-end data. Each
module already reported its own numbers; nothing recorded one analysis as it passed through all four. This
module does that, for every analysis made through the API:

  stage             owner                what is timed
  extract           Student A (Ali)      file -> requirement records (specflow_extract)
  candidate_pairs   Student B (Khalid)   automatic candidate detection (or "supplied" pairs)
  detection         Student C (Amyn)     LLM calls + validator, single and pair mode
  test_generation   Student C (Amyn)     LLM calls + test validator
  store_export      Student C (Amyn)     SQLite writes + JSON exports
  frontend          Student D (Ahmed)    reported by the browser: request round trip and render time

The record is appended to `run_history` in the store, which re-runs and new documents never wipe, so the
reviewer UI can list live and past runs and the report can cite a real run.

While a run is in progress, `TRACKER.snapshot()` shows the stages finished so far, which is what the UI's
Live Runs tab polls.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from .util import utc_now_iso

STAGES: list[tuple[str, str, str]] = [
    ("extract", "Extract requirements", "Student A (Ali)"),
    ("candidate_pairs", "Find candidate pairs", "Student B (Khalid)"),
    ("detection", "Detect issues (LLM + validator)", "Student C (Amyn)"),
    ("test_generation", "Generate test cases", "Student C (Amyn)"),
    ("store_export", "Store and export", "Student C (Amyn)"),
    ("frontend", "Show in reviewer UI", "Student D (Ahmed)"),
]
_LABEL = {k: (label, owner) for k, label, owner in STAGES}


def _stage(key: str, seconds: float | None, state: str = "finished", **detail: Any) -> dict:
    label, owner = _LABEL[key]
    return {"key": key, "label": label, "owner": owner, "state": state,
            "seconds": None if seconds is None else round(float(seconds), 4),
            "detail": {k: v for k, v in detail.items() if v is not None}}


class RunTracker:
    """The one analysis running now (the API allows one at a time). Thread-safe: the run happens in a worker
    thread while the UI polls from the event loop."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: dict | None = None
        self._t0 = 0.0

    def start(self, label: str, mode_hint: str, client: str, model: str | None,
              extract_s: float | None, extract_detail: dict) -> None:
        with self._lock:
            self._t0 = time.perf_counter()
            self._active = {
                "status": "running", "label": label, "mode": mode_hint, "client": client, "model": model,
                "started_at": utc_now_iso(),
                "stages": [_stage("extract", extract_s, **extract_detail)],
                "current": "detection",
            }

    def progress(self, stage: str, state: str, seconds: float | None, detail: dict) -> None:
        with self._lock:
            if self._active is None:
                return
            if state == "started":
                self._active["current"] = stage
                return
            # detection includes Khalid's candidate detection; it is split out when the run finishes
            self._active["stages"].append(_stage(stage, seconds, **detail))

    def snapshot(self) -> dict | None:
        with self._lock:
            if self._active is None:
                return None
            return {**self._active, "elapsed_s": round(time.perf_counter() - self._t0, 3),
                    "stages": [dict(s) for s in self._active["stages"]]}

    def finish(self) -> float:
        with self._lock:
            self._active = None
            return time.perf_counter() - self._t0


TRACKER = RunTracker()


def build_record(*, label: str, mode: str, client: str, model: str | None, started_at: str,
                 backend_s: float, extract_s: float | None, extract_detail: dict,
                 summary: dict | None, timings: dict | None, workspace_counts: dict | None,
                 error: str | None = None) -> dict:
    """One run_history record. `summary` is PipelineResult/RevisionResult.summary(); `timings` their timings."""
    timings = timings or {}
    det = (summary or {}).get("detection") or {}
    tg = (summary or {}).get("testgen") or {}
    dstats, tstats = det.get("stats") or {}, tg.get("stats") or {}
    cand_s = dstats.get("candidate_detection_s")
    both = timings.get("detection_and_pairs")
    stages = [_stage("extract", extract_s, **extract_detail)]
    if both is not None:
        stages.append(_stage("candidate_pairs", cand_s if cand_s is not None else 0.0,
                             source=dstats.get("candidate_pairs_source"), pairs=dstats.get("pairs_total")))
        stages.append(_stage("detection", max(both - (cand_s or 0.0), 0.0), llm_calls=dstats.get("llm_calls"),
                             findings=dstats.get("accepted_findings"),
                             ungrounded_rejections=dstats.get("ungrounded_rejections"),
                             prompt=det.get("prompt_version")))
    if "test_generation" in timings:
        stages.append(_stage("test_generation", timings["test_generation"], llm_calls=tstats.get("llm_calls"),
                             tests=(workspace_counts or {}).get("test_cases"),
                             prompt=tg.get("prompt_version")))
    if "store_export" in timings:
        stages.append(_stage("store_export", timings["store_export"]))
    stages.append(_stage("frontend", None, state="waiting for the browser"))
    calls = (dstats.get("llm_calls") or 0) + (tstats.get("llm_calls") or 0)
    return {
        "status": "error" if error else "ok",
        "error": error,
        "label": label,
        "mode": mode,
        "client": client,
        "model": det.get("model") or model,
        "is_mock": bool(det.get("is_mock", client == "mock")),
        "started_at": started_at,
        "finished_at": utc_now_iso(),
        "backend_s": round(backend_s, 4),
        "stages": stages,
        "counts": {
            **(workspace_counts or {}),
            "llm_calls": calls,
            "input_tokens": (dstats.get("input_tokens") or 0) + (tstats.get("input_tokens") or 0),
            "output_tokens": (dstats.get("output_tokens") or 0) + (tstats.get("output_tokens") or 0),
            "ungrounded_rejections": dstats.get("ungrounded_rejections"),
        },
        "detection_run_id": det.get("run_id"),
        "testgen_run_id": tg.get("run_id"),
        "revision": (summary or {}).get("revision"),
        "client_timing": None,
    }


def with_client_timing(record: dict, round_trip_ms: float, render_ms: float) -> dict:
    """The browser reports how long the request took end to end and how long the workspace took to render."""
    out = dict(record)
    out["client_timing"] = {"round_trip_ms": round(float(round_trip_ms), 1), "render_ms": round(float(render_ms), 1),
                            "reported_at": utc_now_iso()}
    out["stages"] = [s if s["key"] != "frontend" else
                     _stage("frontend", float(render_ms) / 1000.0, round_trip_s=round(float(round_trip_ms) / 1000.0, 3))
                     for s in record.get("stages", [])]
    # The round trip already contains the upload, extraction and every backend stage (they all happen inside
    # the one request), so end to end = round trip + render.
    out["end_to_end_s"] = round((float(round_trip_ms) + float(render_ms)) / 1000.0, 3)
    return out
