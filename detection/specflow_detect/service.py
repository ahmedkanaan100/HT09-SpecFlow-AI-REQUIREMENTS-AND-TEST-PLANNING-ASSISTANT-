"""One function for the whole Amyn Jiwani detection chain, shared by the CLI and API.

  requirements (Ali Aljasim) + candidate pairs (Khalid Kanaan)
  -> detection (findings + checks) -> test-case generation (test cases + testgen checks)
  -> SQLite store + JSON exports -> Ahmed Kanaan's UI
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import constants as C
from .llm_client import LLMClient
from .pipeline import DetectConfig, Detector, RunResult
from .storage import FindingStore
from .testgen import TestCaseGenerator, TestgenConfig, TestgenResult
from .versioning import VersionDiff


# Week 12: the API passes a callback so the UI can show a run's stages live. Signature:
#   progress(stage, state, seconds, detail)   stage in STAGES, state "started" | "finished"
Progress = Optional[Callable[[str, str, Optional[float], dict], None]]


def _emit(progress: Progress, stage: str, state: str, seconds: float | None = None, **detail) -> None:
    if progress is not None:
        try:
            progress(stage, state, seconds, detail)
        except Exception:  # a display hook must never break a run
            pass


@dataclass
class PipelineResult:
    detection: RunResult
    testgen: TestgenResult | None
    timings: dict = field(default_factory=dict)   # stage -> seconds (Week 12, E2E evidence)

    def summary(self) -> dict:
        d = self.detection
        out = {
            "detection": {"run_id": d.run_id, "model": d.model, "is_mock": d.is_mock,
                          "prompt_version": d.prompt_version, "stats": d.stats},
            "testgen": None,
        }
        if self.testgen:
            t = self.testgen
            out["testgen"] = {"run_id": t.run_id, "model": t.model, "is_mock": t.is_mock,
                              "prompt_version": t.prompt_version, "stats": t.stats}
        return out


def run_full_pipeline(
    requirements: list[dict],
    candidate_pairs: list[dict] | None,
    client: LLMClient,
    store: FindingStore,
    *,
    detect_config: DetectConfig | None = None,
    testgen_config: TestgenConfig | None = None,
    call_log_path: str | Path | None = None,
    input_label: str = "",
    generate_tests: bool = True,
    findings_json: str | Path | None = None,
    test_cases_json: str | Path | None = None,
    progress: Progress = None,
) -> PipelineResult:
    # Replace the requirements first so the API can show source text even when
    # detection later skips a malformed record.
    store.replace_requirements(requirements)
    timings: dict = {}
    _emit(progress, "detection", "started", requirements=len(requirements))
    t0 = time.perf_counter()
    det = Detector(client, detect_config, store=store, call_log_path=call_log_path).run(
        requirements, candidate_pairs, input_label=input_label
    )
    store.record_run("detection", det.to_dict())
    timings["detection_and_pairs"] = time.perf_counter() - t0
    _emit(progress, "detection", "finished", timings["detection_and_pairs"], findings=len(det.findings),
          llm_calls=det.stats.get("llm_calls"))

    tg = None
    if generate_tests:
        # Only requirements that completed detection are eligible for test
        # generation; skipped and errored inputs must remain visible as gaps.
        _emit(progress, "test_generation", "started")
        t0 = time.perf_counter()
        checked = {c["check_key"] for c in store.get_checks() if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
        tg = TestCaseGenerator(client, testgen_config, store=store, call_log_path=call_log_path).run(
            requirements, store.get_findings(), checked_ids=checked
        )
        store.record_run("testgen", {**tg.to_dict(), "input": input_label})
        timings["test_generation"] = time.perf_counter() - t0
        _emit(progress, "test_generation", "finished", timings["test_generation"],
              tests=len(store.get_test_cases()))

    _emit(progress, "store_export", "started")
    t0 = time.perf_counter()
    if findings_json:
        store.export_json(findings_json)
    if test_cases_json:
        store.export_test_cases_json(test_cases_json)
    timings["store_export"] = time.perf_counter() - t0
    _emit(progress, "store_export", "finished", timings["store_export"])
    return PipelineResult(det, tg, timings)


# --------------------------------------------------------------------------- Week 7: document revisions
@dataclass
class RevisionResult:
    diff: "VersionDiff"
    detection: RunResult | None
    testgen: TestgenResult | None
    retired: dict
    flagged: dict
    timings: dict = field(default_factory=dict)

    def summary(self) -> dict:
        out = {
            "revision": {"counts": self.diff.counts, "retired": self.retired, "flagged": self.flagged},
            "detection": None,
            "testgen": None,
        }
        if self.detection:
            d = self.detection
            out["detection"] = {"run_id": d.run_id, "model": d.model, "is_mock": d.is_mock,
                                "prompt_version": d.prompt_version, "stats": d.stats}
        if self.testgen:
            t = self.testgen
            out["testgen"] = {"run_id": t.run_id, "model": t.model, "is_mock": t.is_mock,
                              "prompt_version": t.prompt_version, "stats": t.stats}
        return out


def run_revision(
    new_requirements: list[dict],
    candidate_pairs: list[dict] | None,
    client: LLMClient,
    store: FindingStore,
    *,
    detect_config: DetectConfig | None = None,
    testgen_config: TestgenConfig | None = None,
    call_log_path: str | Path | None = None,
    input_label: str = "",
    generate_tests: bool = True,
    findings_json: str | Path | None = None,
    test_cases_json: str | Path | None = None,
    progress: Progress = None,
) -> RevisionResult:
    """Apply a revised version of the document already in the store.

    Only added and modified requirements (and candidate pairs touching them) go to the LLM. Unchanged
    requirements keep their findings, tests and reviewer decisions untouched. Removed requirements lose
    their pending items; reviewed items of removed/modified requirements are flagged for re-review."""
    from .versioning import (CH_ADDED, CH_MODIFIED, CH_REMOVED, CH_UNCHANGED, FLAG_REQUIREMENT_MODIFIED,
                             classify_changes, filter_pairs_for_revision, flag_reason_for_finding,
                             flag_reason_for_test)

    diff = classify_changes(store.get_requirements(), new_requirements)
    new_reqs = diff.new_requirements
    changed_ids = diff.ids(CH_ADDED) | diff.ids(CH_MODIFIED)
    live_ids = {r["requirement_id"] for r in new_reqs}
    changed = [r for r in new_reqs if r["requirement_id"] in changed_ids]
    context = [r for r in new_reqs if r["requirement_id"] in diff.ids(CH_UNCHANGED)]
    # None = let Khalid Kanaan's automatic candidate detection find pairs (the Detector keeps only pairs that
    # touch a changed requirement); an explicit list is filtered the same way here.
    pairs = None if candidate_pairs is None else filter_pairs_for_revision(candidate_pairs, changed_ids, live_ids)

    if store.get_requirements():
        store.archive_current()   # same audit trail as the default path (`versions`, GET /api/versions)
    retired = store.retire_requirements(diff.ids(CH_REMOVED))
    det = None
    timings: dict = {}
    _emit(progress, "detection", "started", requirements=len(changed))
    t0 = time.perf_counter()
    if changed or pairs:  # pairs None (auto) only matters when something changed
        det = Detector(client, detect_config, store=store, call_log_path=call_log_path).run(
            changed, pairs, input_label=input_label, pair_context=context
        )
        store.record_run("detection", det.to_dict())
    timings["detection_and_pairs"] = time.perf_counter() - t0
    _emit(progress, "detection", "finished", timings["detection_and_pairs"],
          findings=len(det.findings) if det else 0, llm_calls=det.stats.get("llm_calls") if det else 0)
    store.replace_requirements(new_reqs, reconcile=False)
    run_id = det.run_id if det else "revision"
    store.set_requirement_changes(diff.changes, run_id)

    # pending pair findings on a modified requirement that this run did not re-confirm are stale
    reproduced = {f["finding_id"] for f in (det.findings if det else [])}
    modified = diff.ids(CH_MODIFIED)
    for f in store.get_findings():
        if (f["status"] == "pending" and f.get("related_requirement_id") and f["finding_id"] not in reproduced
                and (f["requirement_id"] in modified or f["related_requirement_id"] in modified)):
            store.delete_pending_finding(f["finding_id"])
            retired["findings_deleted"] = retired.get("findings_deleted", 0) + 1

    # flag reviewed items whose requirement changed after the decision
    new_texts = {r["requirement_id"]: r.get("text") or "" for r in new_reqs}
    flagged = {"findings": 0, "test_cases": 0}
    stale: set = set()   # reviewed findings that no longer describe the current text -> no new tests for them
    for f in store.get_findings():
        if f["status"] == "pending":
            continue
        reason = flag_reason_for_finding(f, diff, reproduced, new_texts)
        if reason:
            store.flag_item("finding", f["finding_id"], f["requirement_id"], reason, f"status was {f['status']!r}", run_id)
            flagged["findings"] += 1
            if reason != FLAG_REQUIREMENT_MODIFIED:
                stale.add(f["finding_id"])

    tg = None
    if generate_tests and changed_ids:
        _emit(progress, "test_generation", "started")
        t0 = time.perf_counter()
        checked = {c["check_key"] for c in store.get_checks()
                   if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED and c["check_key"] in changed_ids}
        tg = TestCaseGenerator(client, testgen_config, store=store, call_log_path=call_log_path).run(
            new_reqs, [f for f in store.get_findings() if f["finding_id"] not in stale], checked_ids=checked
        )
        store.record_run("testgen", {**tg.to_dict(), "input": input_label})
        timings["test_generation"] = time.perf_counter() - t0
        _emit(progress, "test_generation", "finished", timings["test_generation"],
              tests=len(store.get_test_cases()))
    for t in store.get_test_cases():
        if t["status"] == "pending":
            continue
        reason = flag_reason_for_test(t, diff)
        if reason:
            store.flag_item("test_case", t["test_case_id"], t["requirement_id"], reason, f"status was {t['status']!r}", run_id)
            flagged["test_cases"] += 1

    _emit(progress, "store_export", "started")
    t0 = time.perf_counter()
    if findings_json:
        store.export_json(findings_json)
    if test_cases_json:
        store.export_test_cases_json(test_cases_json)
    timings["store_export"] = time.perf_counter() - t0
    _emit(progress, "store_export", "finished", timings["store_export"])
    return RevisionResult(diff, det, tg, retired, flagged, timings)
