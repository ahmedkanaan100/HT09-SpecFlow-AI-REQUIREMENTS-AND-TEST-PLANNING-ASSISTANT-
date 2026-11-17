"""REST API that Ahmed Kanaan's reviewer UI (frontend/) reads from.

Run from detection/:
    uvicorn specflow_detect.api:app --reload --port 8000
    (or: python scripts/serve_api.py)

Everything served here is exactly the contract in docs/schema_contract.md - the API adds no new
shapes for findings or test cases, only a `workspace` envelope that bundles them for one fetch.
Reviewer decisions (PATCH) are written to the same SQLite store detection writes to, so they survive
page reloads and re-runs (Ahmed Kanaan, Week 6).

Environment
    SPECFLOW_DB            SQLite store              (default output/specflow_findings.db)
    SPECFLOW_CLIENT        mock | anthropic          (default: anthropic if ANTHROPIC_API_KEY is set, else mock)
    SPECFLOW_MODEL         model id for anthropic
    SPECFLOW_CALL_LOG      call log path             (default results/call_log.jsonl)
    SPECFLOW_OUTPUT_DIR    JSON exports              (default output/)
    SPECFLOW_CORS_ORIGINS  comma-separated origins   (default http://localhost:3000,http://127.0.0.1:3000)
"""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from specflow_extract import SUPPORTED as EXTRACT_SUPPORTED, ExtractionError, extract_bytes

from . import constants as C
from .evaluation import load_gold, requirement_records
from .llm_client import LLMClient, make_client
from .pipeline import load_pairs_file
from .service import run_full_pipeline
from .storage import FindingStore
from .schemas import errors_for_requirement, errors_for_pair
from .testgen import TestCaseGenerator

ROOT = Path(__file__).resolve().parent.parent
Status = Literal["pending", "accepted", "not_accepted", "changed", "approved"]


# --------------------------------------------------------------------------- settings
def _settings() -> dict:
    client = os.environ.get("SPECFLOW_CLIENT") or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "mock")
    return {
        "db": os.environ.get("SPECFLOW_DB", str(ROOT / "output/specflow_findings.db")),
        "client": client,
        "model": os.environ.get("SPECFLOW_MODEL"),
        "call_log": os.environ.get("SPECFLOW_CALL_LOG", str(ROOT / "results/call_log.jsonl")),
        "output_dir": os.environ.get("SPECFLOW_OUTPUT_DIR", str(ROOT / "output")),
        "cors": [o.strip() for o in os.environ.get(
            "SPECFLOW_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()],
    }


_run_lock = threading.Lock()   # one pipeline run at a time
_client_override: LLMClient | None = None  # tests inject a ScriptedClient/MockClient here


def set_client_for_tests(client: LLMClient | None) -> None:
    global _client_override
    _client_override = client


def _client() -> LLMClient:
    if _client_override is not None:
        return _client_override
    s = _settings()
    try:
        return make_client(s["client"], s["model"])
    except Exception as exc:  # e.g. anthropic package missing / no key
        raise HTTPException(503, f"LLM client {s['client']!r} unavailable: {exc}") from exc


@contextmanager
def _store():
    st = FindingStore(_settings()["db"])
    try:
        yield st
    finally:
        st.close()


# --------------------------------------------------------------------------- app
app = FastAPI(title="SpecFlow detection API (Amyn Jiwani)", version=C.SCHEMA_VERSION)
app.add_middleware(
    CORSMiddleware, allow_origins=_settings()["cors"], allow_methods=["GET", "POST", "PATCH", "OPTIONS"], allow_headers=["*"],
)


def _workspace(st: FindingStore) -> dict:
    # Bundle all UI data into one response so the frontend does not need to
    # coordinate several requests before it can render traceability.
    reqs = st.get_requirements()
    checks = st.get_checks()
    tg_checks = st.get_testgen_checks()
    req_checks = {c["check_key"]: c for c in checks if c["kind"] == "requirement"}
    tg_by_req = {c["requirement_id"]: c for c in tg_checks}
    return {
        "schema_version": C.SCHEMA_VERSION,
        "requirements": reqs,
        "findings": st.get_findings(),
        "checks": checks,
        "test_cases": st.get_test_cases(),
        "testgen_checks": tg_checks,
        "requirement_status": {
            r["requirement_id"]: {
                "detection": req_checks.get(r["requirement_id"]),
                "testgen": tg_by_req.get(r["requirement_id"]),
            } for r in reqs
        },
        "runs": {"detection": st.latest_run("detection"), "testgen": st.latest_run("testgen")},
    }


@app.get("/api/health")
def health() -> dict:
    s = _settings()
    with _store() as st:
        n = len(st.get_requirements())
    client_kind = "custom" if _client_override is not None else s["client"]
    return {"status": "ok", "schema_version": C.SCHEMA_VERSION, "client": client_kind,
            "is_mock": client_kind != "anthropic", "requirements_loaded": n}


@contextmanager
def _workspace_access():
    # Do not read a half-written snapshot or apply reviews while a run replaces it.
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "Another workspace operation is in progress. Try again shortly.")
    try:
        with _store() as st:
            yield st
    finally:
        _run_lock.release()


@app.get("/api/workspace")
def workspace() -> dict:
    with _workspace_access() as st:
        return _workspace(st)


@app.get("/api/versions")
def versions() -> list[dict]:
    with _store() as st:
        return st.get_versions()


@app.get("/api/requirements")
def requirements() -> list[dict]:
    with _store() as st:
        return st.get_requirements()


@app.get("/api/findings")
def findings(requirement_id: Optional[str] = None, status: Optional[Status] = None) -> list[dict]:
    with _store() as st:
        return st.get_findings(requirement_id=requirement_id, status=status)


@app.get("/api/checks")
def checks() -> dict:
    with _store() as st:
        return {"checks": st.get_checks(), "testgen_checks": st.get_testgen_checks()}


@app.get("/api/test-cases")
def test_cases(requirement_id: Optional[str] = None, finding_id: Optional[str] = None) -> list[dict]:
    with _store() as st:
        return st.get_test_cases(requirement_id=requirement_id, finding_id=finding_id)


class FindingPatch(BaseModel):
    status: Optional[Status] = None
    explanation: Optional[str] = Field(None, min_length=1)


@app.patch("/api/findings/{finding_id}")
def patch_finding(finding_id: str, body: FindingPatch) -> dict:
    if body.status is None and body.explanation is None:
        raise HTTPException(422, "send status and/or explanation")
    with _workspace_access() as st:
        try:
            out = st.update_finding(finding_id, status=body.status, explanation=body.explanation)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if out is None:
            raise HTTPException(404, f"finding {finding_id!r} not found")
        st.export_json(Path(_settings()["output_dir"]) / "findings.json")
        return out


class TestCasePatch(BaseModel):
    status: Optional[Status] = None
    title: Optional[str] = None
    preconditions: Optional[list[str]] = None
    steps: Optional[list[str]] = None
    expected_result: Optional[str] = None


@app.patch("/api/test-cases/{test_case_id}")
def patch_test_case(test_case_id: str, body: TestCasePatch) -> dict:
    edits = body.model_dump(exclude={"status"}, exclude_none=True)
    if body.status is None and not edits:
        raise HTTPException(422, "send status and/or an edited field")
    with _workspace_access() as st:
        try:
            out = st.update_test_case(test_case_id, status=body.status, **edits)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if out is None:
            raise HTTPException(404, f"test case {test_case_id!r} not found")
        st.export_test_cases_json(Path(_settings()["output_dir"]) / "test_cases.json")
        return out


# --------------------------------------------------------------------------- running the pipeline
def _run(requirements: list[dict], pairs: list[dict] | None, label: str, generate_tests: bool = True) -> dict:
    if not requirements:
        raise HTTPException(422, "no requirements found in the input")
    for input_group, records, validate in (("requirements", requirements, errors_for_requirement),
                                   ("candidate_pairs", pairs, errors_for_pair)):
        if records is None:
            continue
        if not isinstance(records, list):
            raise HTTPException(422, f"{input_group} must be an array")
        for index, record in enumerate(records):
            errors = validate(record)
            if errors:
                raise HTTPException(422, f"{input_group}[{index}]: {'; '.join(errors)}")
    ids = [r["requirement_id"] for r in requirements]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "duplicate requirement_id in requirements")
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "an analysis is already running")
    try:
        # The lock prevents concurrent runs from interleaving writes to the
        # shared SQLite database and producing mixed reviewer state.
        s = _settings()
        client = _client()
        with _store() as st:
            out_dir = Path(s["output_dir"])
            res = run_full_pipeline(
                requirements, pairs, client, st, call_log_path=s["call_log"], input_label=label,
                generate_tests=generate_tests, findings_json=out_dir / "findings.json",
                test_cases_json=out_dir / "test_cases.json",
            )
            return {"summary": res.summary(), "workspace": _workspace(st)}
    finally:
        _run_lock.release()


def _parse_upload(filename: str, raw: bytes) -> tuple[list[dict], list[dict] | None, str]:
    """Returns (requirements, candidate_pairs, note)."""
    ext = Path(filename).suffix.lower()
    if ext == ".json":
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(422, f"invalid JSON: {exc}") from exc
        if isinstance(data, list):
            return data, None, "Ali Aljasim extraction output (JSON array)"
        if isinstance(data, dict) and isinstance(data.get("requirements"), list):
            pairs = data.get("candidate_pairs", data.get("pairs"))
            return data["requirements"], pairs, "Ali Aljasim/B JSON bundle"
        raise HTTPException(422, "JSON must be an array of requirement records or {requirements: [...], candidate_pairs: [...]}")
    if ext in EXTRACT_SUPPORTED:
        try:
            reqs = extract_bytes(raw, filename).records
        except ExtractionError as exc:
            raise HTTPException(422, f"could not extract requirements from {filename}: {exc}") from exc
        return reqs, None, (
            "Ali Aljasim extraction (extract_v1) + automatic candidate detection (Khalid Kanaan)")
    raise HTTPException(
        415, f"{ext or 'this'} files are not supported. Upload .pdf, .docx, .txt or .md, "
             "or Ali Aljasim's extraction output as .json (legacy .doc: save as .docx first).")


@app.post("/api/analyze")
async def analyze(
    file: UploadFile = File(...),
    pairs_file: Optional[UploadFile] = File(None),
    generate_tests: bool = Form(True),
) -> dict:
    raw = await file.read()
    reqs, pairs, note = await run_in_threadpool(_parse_upload, file.filename or "upload.txt", raw)
    if pairs_file is not None:
        try:
            pairs = json.loads((await pairs_file.read()).decode("utf-8-sig"))
            if isinstance(pairs, dict):
                pairs = pairs.get("pairs", pairs.get("candidate_pairs", []))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(422, f"invalid pairs JSON: {exc}") from exc
    out = await run_in_threadpool(_run, reqs, pairs, f"upload:{file.filename}", generate_tests)
    out["input_note"] = note
    return out


class AnalyzeJson(BaseModel):
    requirements: list[dict[str, Any]]
    candidate_pairs: list[dict[str, Any]] | None = None
    label: str = "api:json"
    generate_tests: bool = True


@app.post("/api/analyze/json")
def analyze_json(body: AnalyzeJson) -> dict:
    """For Ali Aljasim's / B's modules to push their outputs directly (no file upload)."""
    return _run(body.requirements, body.candidate_pairs, body.label, body.generate_tests)


@app.post("/api/analyze/sample")
def analyze_sample() -> dict:
    """Week 3 hand-tagged set in Ali Aljasim's format + stub candidate pairs (Khalid Kanaan's format)."""
    gold = load_gold(ROOT / "data/week3_hand_tagged_set.json")
    pairs = load_pairs_file(ROOT / "stubs/candidate_pairs_stub.json")
    out = _run(requirement_records(gold), pairs, "sample:week3_hand_tagged_set")
    out["input_note"] = "Week 3 hand-tagged set (stub inputs)"
    return out


@app.post("/api/test-cases/regenerate")
def regenerate_tests() -> dict:
    """Re-run test generation only, from the current findings (e.g. after reviewer decisions).
    Reviewed tests are kept; rejected findings get no tests."""
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "an analysis is already running")
    try:
        s = _settings()
        with _store() as st:
            reqs = st.get_requirements()
            if not reqs:
                raise HTTPException(422, "nothing analysed yet")
            checked = {c["check_key"] for c in st.get_checks() if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
            tg = TestCaseGenerator(_client(), store=st, call_log_path=s["call_log"]).run(reqs, st.get_findings(), checked)
            st.record_run("testgen", {**tg.to_dict(), "input": "regenerate"})
            st.export_test_cases_json(Path(s["output_dir"]) / "test_cases.json")
            return {"stats": tg.stats, "workspace": _workspace(st)}
    finally:
        _run_lock.release()
