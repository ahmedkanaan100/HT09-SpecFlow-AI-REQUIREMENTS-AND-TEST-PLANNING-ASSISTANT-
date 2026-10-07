"""One function for the whole Amyn Jiwani detection chain, shared by the CLI and API.

  requirements (Ali Aljasim) + candidate pairs (Khalid Kanaan)
  -> detection (findings + checks) -> test-case generation (test cases + testgen checks)
  -> SQLite store + JSON exports -> Ahmed Kanaan's UI
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import constants as C
from .llm_client import LLMClient
from .pipeline import DetectConfig, Detector, RunResult
from .storage import FindingStore
from .testgen import TestCaseGenerator, TestgenConfig, TestgenResult


@dataclass
class PipelineResult:
    detection: RunResult
    testgen: TestgenResult | None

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
) -> PipelineResult:
    # Replace the requirements first so the API can show source text even when
    # detection later skips a malformed record.
    store.replace_requirements(requirements)
    det = Detector(client, detect_config, store=store, call_log_path=call_log_path).run(
        requirements, candidate_pairs or [], input_label=input_label
    )
    store.record_run("detection", det.to_dict())

    tg = None
    if generate_tests:
        # Only requirements that completed detection are eligible for test
        # generation; skipped and errored inputs must remain visible as gaps.
        checked = {c["check_key"] for c in store.get_checks() if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
        tg = TestCaseGenerator(client, testgen_config, store=store, call_log_path=call_log_path).run(
            requirements, store.get_findings(), checked_ids=checked
        )
        store.record_run("testgen", {**tg.to_dict(), "input": input_label})

    if findings_json:
        store.export_json(findings_json)
    if test_cases_json:
        store.export_test_cases_json(test_cases_json)
    return PipelineResult(det, tg)
