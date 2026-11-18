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

import hashlib
import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from specflow_extract import EXTRACTOR_VERSION, SUPPORTED as EXTRACT_SUPPORTED, ExtractionError, extract_bytes

from . import constants as C
from .evaluation import load_gold, requirement_records
from .llm_client import LLMClient, MockClient, make_client
from .pipeline import load_pairs_file
from .run_history import STAGES, TRACKER, build_record, with_client_timing
from .service import run_full_pipeline, run_revision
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
    CORSMiddleware, allow_origins=_settings()["cors"], allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"], allow_headers=["*"],
)


def _workspace(st: FindingStore) -> dict:
    # Bundle all UI data into one response so the frontend does not need to
    # coordinate several requests before it can render traceability.
    reqs = st.get_requirements()
    checks = st.get_checks()
    tg_checks = st.get_testgen_checks()
    req_checks = {c["check_key"]: c for c in checks if c["kind"] == "requirement"}
    tg_by_req = {c["requirement_id"]: c for c in tg_checks}
    changes = st.get_requirement_changes()
    change_by_req = {c["requirement_id"]: c["change_type"] for c in changes}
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
                "version": change_by_req.get(r["requirement_id"]),
            } for r in reqs
        },
        "version_changes": changes,
        "trace_flags": st.get_trace_flags(),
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


@app.get("/api/document")
def source_document(include_text: bool = True) -> dict:
    """The document behind the current requirements: document_text, pages (each page's slice of the text and
    its width/height in PDF points) and where to fetch the original file. Each requirement's `highlight`
    entries index into document_text (char_start/char_end) and, for PDFs, carry `boxes` on that page."""
    with _workspace_access() as st:
        return _document_summary(st, include_text=include_text)


@app.get("/api/document/file")
def source_document_file() -> Response:
    """The original upload (PDF, DOCX, TXT or MD), byte for byte, for the UI's viewer (e.g. PDF.js)."""
    with _workspace_access() as st:
        stored = st.get_document_file()
    if stored is None:
        raise HTTPException(404, "no original file for the current requirements: upload a .pdf, .docx, .txt or "
                                 ".md through /api/analyze (JSON inputs and the sample set have none)")
    name, media_type, data = stored
    ascii_name = name.encode("ascii", "replace").decode("ascii").replace('"', "'")
    return Response(data, media_type=media_type, headers={
        "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}",
        "ETag": f'"{hashlib.sha256(data).hexdigest()}"', "Cache-Control": "no-cache"})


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
def _run(requirements: list[dict], pairs: list[dict] | None, label: str, generate_tests: bool = True,
         as_revision: Optional[bool] = None, extract_s: float | None = None,
         extract_detail: Optional[dict] = None, document: Optional[dict] = None,
         force_mock: bool = False) -> dict:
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
    extract_detail = {"requirements": len(requirements), **(extract_detail or {})}
    s = _settings()
    started_at, t0 = None, time.perf_counter()
    summary = timings = counts = None
    mode, error, client = ("revision" if as_revision else "full"), None, None
    try:
        # The lock prevents concurrent runs from interleaving writes to the
        # shared SQLite database and producing mixed reviewer state.
        client = MockClient() if force_mock and _client_override is None else _client()
        client_kind = "mock" if getattr(client, "is_mock", False) else s["client"]
        TRACKER.start(label, mode, client_kind, getattr(client, "model", None), extract_s, extract_detail)
        started_at = TRACKER.snapshot()["started_at"]
        with _store() as st:
            out_dir = Path(s["output_dir"])
            common = dict(call_log_path=s["call_log"], input_label=label, generate_tests=generate_tests,
                          findings_json=out_dir / "findings.json", test_cases_json=out_dir / "test_cases.json",
                          progress=TRACKER.progress)
            if as_revision and st.get_requirements():
                # Week 7 (Amyn): incremental revision. Only added/modified requirements (and candidate pairs
                # touching them) go to the LLM; reviewed decisions on changed requirements are kept and flagged
                # for re-review. The previous state is archived in `versions` first, as in the default path.
                res = run_revision(requirements, pairs, client, st, **common)
                mode = "revision"
            else:
                # Default (Ahmed, Week 7): full run; replace_requirements archives the previous version and keeps
                # reviews only for requirements whose identity and text are unchanged.
                res = run_full_pipeline(requirements, pairs, client, st, **common)
                mode = "full"
            summary, timings = res.summary(), res.timings
            # The document behind these requirements, for highlighting in the UI. Inputs without one (JSON
            # records, the sample set) clear it, so the UI never draws boxes on a document they did not come from.
            if document is not None:
                st.set_document(document["filename"], document["media_type"], document["meta"],
                                document.get("document_text"), document.get("file"))
            else:
                st.clear_document()
            ws = _workspace(st)
            counts = {"requirements": len(ws["requirements"]), "findings": len(ws["findings"]),
                      "test_cases": len(ws["test_cases"])}
            history_id = _save_history(st, label, mode, client_kind, started_at, t0, extract_s, extract_detail,
                                       summary, timings, counts, None)
            return {"mode": mode, "summary": summary, "workspace": ws, "history_id": history_id,
                    "document": _document_summary(st, include_text=False)}
    except HTTPException:
        raise
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        with _store() as st:
            _save_history(st, label, mode, s["client"], started_at, t0, extract_s, extract_detail,
                          summary, timings, counts, error)
        raise
    finally:
        TRACKER.finish()
        _run_lock.release()


def _save_history(st: FindingStore, label: str, mode: str, client: str, started_at: str | None, t0: float,
                  extract_s: float | None, extract_detail: dict, summary: dict | None, timings: dict | None,
                  counts: dict | None, error: str | None) -> int | None:
    """Append one record to run_history. Never lets a bookkeeping failure fail the analysis itself."""
    try:
        record = build_record(label=label, mode=mode, client=client, model=_settings()["model"],
                              started_at=started_at or "", backend_s=time.perf_counter() - t0 + (extract_s or 0.0),
                              extract_s=extract_s, extract_detail=extract_detail, summary=summary,
                              timings=timings, workspace_counts=counts, error=error)
        return st.add_history(record)
    except Exception:
        return None


_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def _document_meta(source_doc, doc_id, version, document_text: str | None, pages, sha256, fmt: str,
                   raw: bytes | None, extractor_version=None, warnings=None) -> dict:
    return {"source_doc": source_doc, "doc_id": doc_id, "version": version, "format": fmt,
            "document_sha256": sha256, "file_sha256": hashlib.sha256(raw).hexdigest() if raw is not None else None,
            "document_length": len(document_text) if document_text is not None else None,
            "pages": pages or [], "extractor_version": extractor_version, "warnings": warnings or [],
            "box_units": "PDF points, origin at the page's top-left: [x0, top, x1, bottom]; "
                         "scale by rendered_width / pages[i].width"}


def _parse_upload(filename: str, raw: bytes) -> tuple[list[dict], list[dict] | None, str]:
    """Returns (requirements, candidate_pairs, note)."""
    reqs, pairs, note, _ = _parse_upload_with_document(filename, raw)
    return reqs, pairs, note


def _parse_upload_with_document(filename: str, raw: bytes) -> tuple[list[dict], list[dict] | None, str, dict | None]:
    """As _parse_upload, plus the source document for highlighting (None when the input carries none):
    {filename, media_type, meta, document_text, file}."""
    ext = Path(filename).suffix.lower()
    if ext == ".json":
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(422, f"invalid JSON: {exc}") from exc
        if isinstance(data, list):
            return data, None, "Ali Aljasim extraction output (JSON array)", None
        if isinstance(data, dict) and isinstance(data.get("requirements"), list):
            pairs = data.get("candidate_pairs", data.get("pairs"))
            return data["requirements"], pairs, "Ali Aljasim/B JSON bundle", _bundle_document(filename, data)
        raise HTTPException(422, "JSON must be an array of requirement records or {requirements: [...], candidate_pairs: [...]}")
    if ext in EXTRACT_SUPPORTED:
        try:
            res = extract_bytes(raw, filename)
        except ExtractionError as exc:
            raise HTTPException(422, f"could not extract requirements from {filename}: {exc}") from exc
        meta = _document_meta(res.source_doc, res.doc_id, res.version, res.document_text, res.pages,
                              res.document_sha256, ext, raw, EXTRACTOR_VERSION, res.warnings)
        document = {"filename": Path(filename).name, "media_type": _MEDIA_TYPES.get(ext, "application/octet-stream"),
                    "meta": meta, "document_text": res.document_text, "file": raw}
        return res.records, None, (
            "Ali Aljasim extraction (extract_v1) + automatic candidate detection (Khalid Kanaan)"), document
    raise HTTPException(
        415, f"{ext or 'this'} files are not supported. Upload .pdf, .docx, .txt or .md, "
             "or Ali Aljasim's extraction output as .json (legacy .doc: save as .docx first).")


def _bundle_document(filename: str, data: dict) -> dict | None:
    """A JSON bundle from `specflow_extract --include-text` carries document_text and pages, but not the file."""
    text = data.get("document_text")
    if not isinstance(text, str):
        return None
    meta = _document_meta(data.get("source_doc"), data.get("doc_id"), data.get("version"), text, data.get("pages"),
                          data.get("document_sha256"), ".json", None, data.get("extractor_version"),
                          data.get("warnings"))
    return {"filename": Path(filename).name, "media_type": "application/json", "meta": meta,
            "document_text": text, "file": None}


def _document_summary(st: FindingStore, include_text: bool = False) -> dict:
    doc = st.get_document(include_text=include_text)
    if doc is None:
        return {"available": False, "has_text": False, "has_file": False, "matches_workspace": False,
                "text_url": None, "file_url": None}
    reqs = st.get_requirements()
    keys = {(r.get("doc_id"), r.get("version")) for r in reqs}
    doc["matches_workspace"] = bool(reqs) and keys == {(doc.get("doc_id"), doc.get("version"))}
    doc["available"] = True
    doc["text_url"] = "/api/document" if doc["has_text"] else None
    doc["file_url"] = "/api/document/file" if doc["has_file"] else None
    return doc


def _form_bool(value: Optional[str], default: bool) -> bool:
    if value is None or not value.strip():
        return default
    v = value.strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    raise HTTPException(422, f"expected true/false, got {value!r}")


@app.post("/api/analyze")
async def analyze(
    file: UploadFile = File(...),
    pairs_file: Optional[UploadFile] = File(None),
    # Strings, parsed by _form_bool: newer FastAPI versions treat an omitted bool form field as False
    # (checkbox semantics), which silently disabled test generation for uploads that did not send it.
    generate_tests: Optional[str] = Form(None),
    as_revision: Optional[str] = Form(None),
) -> dict:
    raw = await file.read()
    t_extract = time.perf_counter()
    # main: parse in a worker thread too, so a large PDF does not block the event loop
    reqs, pairs, note, document = await run_in_threadpool(_parse_upload_with_document,
                                                          file.filename or "upload.txt", raw)
    extract_s = time.perf_counter() - t_extract
    extract_detail = {"file": file.filename, "bytes": len(raw), "format": Path(file.filename or "").suffix.lower()}
    if pairs_file is not None:
        try:
            pairs = json.loads((await pairs_file.read()).decode("utf-8-sig"))
            if isinstance(pairs, dict):
                pairs = pairs.get("pairs", pairs.get("candidate_pairs", []))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(422, f"invalid pairs JSON: {exc}") from exc
    # In a worker thread, so the event loop keeps answering GET /api/runs while the run is in progress.
    out = await run_in_threadpool(_run, reqs, pairs, f"upload:{file.filename}", _form_bool(generate_tests, True),
                                  _form_bool(as_revision, False), extract_s, extract_detail, document)
    out["input_note"] = note
    return out


# ------------------------------------------------------------------ guided demo (Week 12)
def _demo_document() -> Path:
    """The pre-loaded document the guided demo analyses: Ali's door-controller SRS (a 2-page PDF), so the tour
    can show every stage, including the requirement highlighted on the PDF. SPECFLOW_DEMO_DOC overrides it."""
    return Path(os.environ.get("SPECFLOW_DEMO_DOC") or ROOT.parent / "extraction" / "samples" / "door_controller_spec_v1.pdf")


@app.get("/api/demo")
def demo_info() -> dict:
    path = _demo_document()
    s = _settings()
    live = _client_override is None and s["client"] == "anthropic"
    return {"available": path.is_file(), "filename": path.name,
            "bytes": path.stat().st_size if path.is_file() else None,
            "default_mode": "live" if live else "mock", "live_available": live,
            "note": "The guided demo analyses this pre-loaded specification and replaces the current workspace "
                    "(a different previous workspace is archived first)."}


class DemoRequest(BaseModel):
    # "auto": the server's client (the live model when configured). "mock": instant offline run for presenting.
    mode: Literal["auto", "mock"] = "auto"


@app.post("/api/analyze/demo")
async def analyze_demo(body: DemoRequest | None = None) -> dict:
    """Guided demo: run the full pipeline on the pre-loaded specification, exactly as an upload would."""
    path = _demo_document()
    if not path.is_file():
        raise HTTPException(404, f"demo document not found: {path.name}")
    raw = path.read_bytes()
    t_extract = time.perf_counter()
    reqs, pairs, note, document = await run_in_threadpool(_parse_upload_with_document, path.name, raw)
    extract_s = time.perf_counter() - t_extract
    extract_detail = {"file": path.name, "bytes": len(raw), "format": path.suffix.lower(), "demo": True}
    force_mock = (body or DemoRequest()).mode == "mock"
    out = await run_in_threadpool(_run, reqs, pairs, f"demo:{path.name}", True, False, extract_s, extract_detail,
                                  document, force_mock)
    out["input_note"] = f"Guided demo: pre-loaded {path.name}. {note}"
    return out


class AnalyzeJson(BaseModel):
    requirements: list[dict[str, Any]]
    candidate_pairs: list[dict[str, Any]] | None = None
    label: str = "api:json"
    generate_tests: bool = True
    as_revision: Optional[bool] = None


@app.post("/api/analyze/json")
def analyze_json(body: AnalyzeJson) -> dict:
    """For Ali Aljasim's / B's modules to push their outputs directly (no file upload)."""
    return _run(body.requirements, body.candidate_pairs, body.label, body.generate_tests, body.as_revision,
                0.0, {"format": "json (no extraction)"})


@app.post("/api/analyze/sample")
def analyze_sample() -> dict:
    """Week 3 hand-tagged set in Ali Aljasim's format + stub candidate pairs (Khalid Kanaan's format)."""
    t_load = time.perf_counter()
    gold = load_gold(ROOT / "data/week3_hand_tagged_set.json")
    pairs = load_pairs_file(ROOT / "stubs/candidate_pairs_stub.json")
    load_s = time.perf_counter() - t_load
    out = _run(requirement_records(gold), pairs, "sample:week3_hand_tagged_set", True, None, load_s,
               {"format": "sample set (pre-extracted)"})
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


# --------------------------------------------------------------------------- run history (Week 12, E2E)
@app.get("/api/runs")
def runs(limit: int = Query(20, ge=1, le=200)) -> dict:
    """The analysis running now (stages finished so far) and the most recent finished ones, newest first.
    The UI's Live Runs tab polls this while an analysis is in progress."""
    with _store() as st:
        return {"active": TRACKER.snapshot(), "history": st.get_history(limit),
                "stages": [{"key": k, "label": label, "owner": owner} for k, label, owner in STAGES]}


@app.get("/api/runs/{history_id}")
def run_detail(history_id: int) -> dict:
    with _store() as st:
        item = st.get_history_item(history_id)
    if item is None:
        raise HTTPException(404, f"run {history_id} not found")
    return item


class ClientTiming(BaseModel):
    round_trip_ms: float = Field(ge=0, le=3_600_000)
    render_ms: float = Field(ge=0, le=600_000)


@app.post("/api/runs/{history_id}/client-timing")
def run_client_timing(history_id: int, body: ClientTiming) -> dict:
    """The reviewer UI reports what the person waited for: the request round trip and the render. This is the
    only number in the record measured in the browser, so frontend and backend appear in one timeline."""
    with _store() as st:
        item = st.get_history_item(history_id)
        if item is None:
            raise HTTPException(404, f"run {history_id} not found")
        updated = with_client_timing(item, body.round_trip_ms, body.render_ms)
        updated.pop("history_id", None)
        st.update_history(history_id, updated)
        return {**updated, "history_id": history_id}


# --------------------------------------------------------------------------- reviewer assistant
# Read-only: it cannot change a finding, a test or a decision. Two modes (Week 12):
#   model    the LangChain agent; only when SPECFLOW_ASSISTANT=on, langchain is installed and a key is set
#   offline  no model call: answers from the product guide and the stored records (assistant.answer_offline)
# Every answer says which mode produced it.
class AssistantQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal["auto", "offline"] = "auto"


@app.get("/api/assistant")
def assistant_status() -> dict:
    from .assistant import status
    from .guide import load_guide
    with _store() as st:
        return {**status(), "guide": load_guide(st).meta()}


@app.post("/api/assistant/ask")
def assistant_ask(body: AssistantQuestion) -> dict:
    from .assistant import Assistant, WorkspaceReader, answer_offline, status
    state = status()
    with _store() as st:
        if body.mode == "auto" and state["ready"]:
            try:
                return Assistant(st).ask(body.question)
            except Exception as exc:  # the assistant must never take the API down: fall back, and say so
                out = answer_offline(body.question, WorkspaceReader(st))
                out["note"] = f"The model call failed ({type(exc).__name__}); this answer is from offline mode."
                return out
        out = answer_offline(body.question, WorkspaceReader(st))
        if body.mode == "auto":
            out["note"] = f"Model not available ({state['detail']}); answered offline from the guide and stored records."
        return out


@app.get("/api/assistant/guide")
def assistant_guide(include_text: bool = False) -> dict:
    """The guide the assistant answers "how do I..." questions from: the built-in user guide, or an upload."""
    from .guide import load_guide
    with _store() as st:
        g = load_guide(st)
        meta = g.meta()
        if include_text:
            meta["text"] = "\n\n".join(f"## {sec.path}\n\n{sec.text}" for sec in g.sections)
        return meta


@app.post("/api/assistant/guide")
async def upload_assistant_guide(file: UploadFile = File(...)) -> dict:
    """Replace the built-in guide with the user's own (.md, .markdown or .txt). Stored with the workspace
    database; a new document upload does not remove it. DELETE resets to the built-in guide."""
    from .guide import check_upload, load_guide
    raw = await file.read()
    try:
        text = check_upload(file.filename or "guide.md", raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with _store() as st:
        st.set_guide(file.filename or "guide.md", text)
        return load_guide(st).meta()


@app.delete("/api/assistant/guide")
def reset_assistant_guide() -> dict:
    from .guide import load_guide
    with _store() as st:
        st.clear_guide()
        return load_guide(st).meta()
