"""Week 6: test-case generation pipeline.

  requirements (Ali Aljasim) + validated findings (detection, minus reviewer-rejected ones)
  -> batches -> prompt testgen_v1 + LLM (forced tool use: propose_test_cases)
  -> test validator ("valid test" rules, docs/test_validity.md) -> storage (test_cases table) -> UI

Same philosophy as detection: the tool schema shapes the answer, the validator is the guarantee.
A proposed test is stored only if it is
  * traceable   - requirement id is in the batch; finding id is null or one of THAT requirement's findings,
  * complete    - title, >= 1 non-empty step, expected result (schemas/test_case.schema.json),
  * concrete    - no placeholders (TBD, TODO, "etc.", "...", <angle-bracket slots>), steps are real actions,
  * measurable  - expected result has a number or an observable state, and no vague wording,
  * not a copy  - the expected result is not just the requirement text repeated,
  * unique      - at most one test per (requirement, finding) key.

Test-case ids follow the contract convention TC-<requirement_id>-<n>. The number is allocated once
per (requirement, finding) key and reused on re-runs, so reviewer decisions stay attached to the
right test. Reviewed tests (status != pending) are never overwritten.
"""
from __future__ import annotations

import html
import json
import math
import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import constants as C
from .batching import chunk_requirements
from .llm_client import LLMClient, LLMResponse
from .preprocess import check_requirement_record
from .prompt import PromptTemplate, load_prompt, safe_text
from .schemas import errors_for_case, tool_definition
from .util import utc_now_iso

MODE_TESTGEN = "testgen"

# Per-requirement test-generation outcomes (stored in the `testgen_checks` table).
TG_GENERATED = "generated"           # every expected test was produced and validated
TG_PARTIAL = "partial"               # some expected tests are missing after retries
TG_ERROR = "error"                   # no valid test at all after retries
TG_SKIPPED_REVIEWED = "skipped_reviewed"  # every expected test already reviewed; not regenerated
TESTGEN_STATUSES = (TG_GENERATED, TG_PARTIAL, TG_ERROR, TG_SKIPPED_REVIEWED)

# Findings the reviewer rejected do not get tests.
EXCLUDED_FINDING_STATUSES = frozenset({"not_accepted"})

# ---- rejection reasons (stable strings: run JSON, call log, tests)
T_MALFORMED_OUTPUT = "malformed_output"
T_MALFORMED_TEST = "malformed_test"
T_ID_NOT_IN_BATCH = "id_not_in_batch"
T_UNKNOWN_FINDING = "unknown_finding"
T_DUPLICATE_TEST = "duplicate_test"
T_PLACEHOLDER = "placeholder_text"
T_VAGUE_EXPECTED = "vague_expected_result"
T_UNMEASURABLE = "unmeasurable_expected_result"
T_COPIES_REQUIREMENT = "expected_result_copies_requirement"
T_STEP_TOO_SHORT = "step_too_short"
T_SCHEMA = "schema_violation"

# ---- "valid test" heuristics (documented in docs/test_validity.md)
_PLACEHOLDER = re.compile(r"\bTBD\b|\bTODO\b|\bTBC\b|\?\?\?|\.\.\.|…|\betc\.?(?=\s|$)|<[^<>\n]{1,40}>", re.I)
_VAGUE = re.compile(
    r"\b(quickly|fast|user[- ]friendly|intuitive|appropriate(ly)?|reasonabl[ey]|correctly|properly|as expected|"
    r"acceptabl[ey]|adequate(ly)?|sufficient(ly)?|efficiently|seamless(ly)?|smoothly|works? well|without (any )?issues?)\b",
    re.I,
)
_OBSERVABLE = re.compile(
    r"\d"                                                         # any number: value, count, tolerance, code
    r"|\b(?:is|are|was|were|remains?|becomes?|be)\s+(?:not\s+)?(?:displayed|shown|returned|logged|recorded|sent|"
    r"received|stored|saved|deleted|locked|unlocked|rejected|denied|blocked|created|retained|removed|disabled|enabled|"
    r"present|absent|visible|hidden|encrypted|unchanged|empty|set to|equal to|identical)\b"
    r"|\b(?:returns?|displays?|shows?|contains?|equals?|matches?|logs?|records?)\b"
    r"|\bno\s+\w+(?:\s+\w+)?\s+(?:is|are)\b"                    # "no email is sent"
    r"|\b[A-Z][A-Z_]{2,}\b"                                       # explicit state values: LOCKED, HTTP_OK
    r"|[\"'][^\"']{2,}[\"']",                                     # quoted literal outputs
)
MIN_STEP_WORDS = 3

# --------------------------------------------------------------------------- assumptions a reviewer must confirm
# When a requirement gives no number, the generator proposes one and marks it; when a requirement is ambiguous,
# the generator states the reading it chose. Both are the test's own decision rather than the requirement's, so
# both have to be visible to the reviewer. These are DERIVED FROM THE TEXT on every read (see storage._test_row),
# never stored: if a reviewer edits the marker away after confirming the value, the flag clears by itself.
ASSUMPTION_THRESHOLD = "threshold"        # an invented number, e.g. "(assumed threshold - confirm with requirement owner)"
ASSUMPTION_INTERPRETATION = "interpretation"   # a chosen reading, e.g. "Interpretation: 'they' refers to the alarms"
_ASSUMED_PAREN = re.compile(r"\((?:assumed|assuming|assumption)\b[^)]*\)", re.I)
_INTERPRETATION = re.compile(r"^\s*(?:interpretation|assumed|assumption)\b\s*[:\-]\s*(.+)$", re.I | re.S)


def assumptions(test: dict) -> list[dict]:
    """Every value or reading this test chose for itself, as {kind, field, text}.

    Empty list means the test rests only on what the requirement actually says."""
    out = []
    for i, pre in enumerate(test.get("preconditions") or []):
        m = _INTERPRETATION.match(pre)
        if m:
            kind = ASSUMPTION_INTERPRETATION if pre.lower().lstrip().startswith("interp") else ASSUMPTION_THRESHOLD
            out.append({"kind": kind, "field": "preconditions", "index": i, "text": pre.strip()})
            continue
        for hit in _ASSUMED_PAREN.finditer(pre):
            out.append({"kind": ASSUMPTION_THRESHOLD, "field": "preconditions", "index": i, "text": hit.group(0)})
    for hit in _ASSUMED_PAREN.finditer(test.get("expected_result") or ""):
        out.append({"kind": ASSUMPTION_THRESHOLD, "field": "expected_result", "index": 0, "text": hit.group(0)})
    return out


def has_assumptions(test: dict) -> bool:
    return bool(assumptions(test))



def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s).strip().lower()


def quality_problem(test: dict, requirement_text: str) -> tuple[str, str] | None:
    """Return (reason, detail) if a schema-valid test is not a *valid* test, else None."""
    fields = [test["title"], test["expected_result"], *test["steps"], *test["preconditions"]]
    for s in fields:
        m = _PLACEHOLDER.search(s)
        if m:
            return T_PLACEHOLDER, f"placeholder {m.group(0)!r} in {s!r}"
    for s in test["steps"]:
        if len(s.split()) < MIN_STEP_WORDS:
            return T_STEP_TOO_SHORT, f"step {s!r} is not a concrete action (fewer than {MIN_STEP_WORDS} words)"
    exp = test["expected_result"]
    m = _VAGUE.search(exp)
    if m:
        return T_VAGUE_EXPECTED, f"expected result uses vague wording {m.group(0)!r}"
    if not _OBSERVABLE.search(exp):
        return T_UNMEASURABLE, "expected result has no value, count, tolerance or observable state"
    if _norm(exp) == _norm(requirement_text):
        return T_COPIES_REQUIREMENT, "expected result only repeats the requirement text"
    return None


# --------------------------------------------------------------------------- data classes
@dataclass
class TestRejection:
    __test__ = False  # not a pytest test class
    reason: str
    detail: str
    requirement_id: str | None = None
    finding_id: str | None = None
    raw: Any = None

    def to_dict(self) -> dict:
        return {"reason": self.reason, "detail": self.detail, "requirement_id": self.requirement_id,
                "finding_id": self.finding_id, "raw": self.raw}


@dataclass
class TestgenUnit:
    __test__ = False  # not a pytest test class
    """One requirement plus the findings its tests should cover."""
    requirement_id: str
    text: str
    findings: list  # contract-shaped findings owned by this requirement (minus reviewer-rejected)
    related_texts: dict = field(default_factory=dict)  # other requirement id -> text (pair findings)

    @property
    def expected_keys(self) -> set:
        """(requirement_id, finding_id) keys this requirement should end up with."""
        if not self.findings:
            return {(self.requirement_id, None)}
        return {(self.requirement_id, f["finding_id"]) for f in self.findings}


@dataclass
class TestValidationResult:
    __test__ = False  # not a pytest test class
    tests: list = field(default_factory=list)          # validated, WITHOUT test_case_id yet
    rejections: list = field(default_factory=list)
    raw_count: int = 0
    malformed: bool = False


# --------------------------------------------------------------------------- message
def build_testgen_message(units: list[TestgenUnit]) -> str:
    a = lambda v: html.escape(str(v), quote=True)  # noqa: E731  attribute-safe
    parts = [
        f'<task mode="{MODE_TESTGEN}">',
        "Propose test cases for each requirement below: exactly one per listed finding (finding_id = that id), "
        "or exactly one with finding_id null when a requirement has no findings. "
        "Call propose_test_cases once with every test.",
        "</task>",
        "<requirements>",
    ]
    for u in units:
        parts += [f'<requirement id="{u.requirement_id}">', "<text>", safe_text(u.text), "</text>", "<findings>"]
        for f in u.findings:
            rel = f' related_requirement_id="{a(f["related_requirement_id"])}"' if f.get("related_requirement_id") else ""
            parts.append(
                f'<finding id="{a(f["finding_id"])}" issue_type="{a(f["issue_type"])}"{rel} '
                f'evidence_quote="{a(f["evidence_quote"])}">{safe_text(f["explanation"])}</finding>'
            )
        parts.append("</findings>")
        for rid, text in u.related_texts.items():
            parts += [f'<related_requirement id="{rid}">', safe_text(text), "</related_requirement>"]
        parts.append("</requirement>")
    parts.append("</requirements>")
    return "\n".join(parts)


# --------------------------------------------------------------------------- validator
def validate_test_output(tool_input: Any, units: list[TestgenUnit], prompt_version: str, model: str,
                         created_at: str | None = None) -> TestValidationResult:
    res = TestValidationResult()
    created_at = created_at or utc_now_iso()
    if not isinstance(tool_input, dict) or not isinstance(tool_input.get("test_cases"), list):
        res.malformed = True
        res.rejections.append(TestRejection(T_MALFORMED_OUTPUT, "tool input must be an object with a 'test_cases' array", raw=tool_input))
        return res
    by_id = {u.requirement_id: u for u in units}
    seen: set = set()
    for raw in tool_input["test_cases"]:
        res.raw_count += 1
        test, rej = _validate_one(raw, by_id, seen, prompt_version, model, created_at)
        if rej:
            res.rejections.append(rej)
        else:
            res.tests.append(test)
    return res


def _str_list(v: Any) -> list[str] | None:
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        return None
    return [x.strip() for x in v if x.strip()]


def _validate_one(raw, by_id, seen, prompt_version, model, created_at):
    rid = raw.get("requirement_id") if isinstance(raw, dict) else None
    fid = raw.get("finding_id") if isinstance(raw, dict) else None
    if fid == "":
        fid = None

    def rej(reason, detail):
        return None, TestRejection(reason, detail, rid if isinstance(rid, str) else None,
                                   fid if isinstance(fid, str) else None, raw)

    if not isinstance(raw, dict):
        return rej(T_MALFORMED_TEST, "test case is not an object")
    if not isinstance(rid, str) or rid not in by_id:
        return rej(T_ID_NOT_IN_BATCH, f"requirement_id {rid!r} is not in this batch")
    unit = by_id[rid]
    if fid is not None:
        if not isinstance(fid, str):
            return rej(T_MALFORMED_TEST, "finding_id must be a string or null")
        if fid not in {f["finding_id"] for f in unit.findings}:
            return rej(T_UNKNOWN_FINDING, f"finding_id {fid!r} is not a finding of requirement {rid!r}")

    title, expected = raw.get("title"), raw.get("expected_result")
    pre, steps = _str_list(raw.get("preconditions", [])), _str_list(raw.get("steps"))
    if not isinstance(title, str) or not isinstance(expected, str) or pre is None or steps is None:
        return rej(T_MALFORMED_TEST, "title/expected_result must be strings; preconditions/steps must be string arrays")

    test = {
        "requirement_id": rid,
        "finding_id": fid,
        "title": title.strip(),
        "preconditions": pre,
        "steps": steps,
        "expected_result": expected.strip(),
        "status": "pending",
        "prompt_version": prompt_version,
        "model": model,
        "created_at": created_at,
    }
    errs = errors_for_case({"test_case_id": "TC-placeholder", **test})
    if errs:
        return rej(T_SCHEMA, "; ".join(errs))
    problem = quality_problem(test, unit.text)
    if problem:
        return rej(*problem)
    key = (rid, fid)
    if key in seen:
        return rej(T_DUPLICATE_TEST, f"more than one test for requirement {rid!r} / finding {fid!r}; first kept")
    seen.add(key)
    return test, None


# --------------------------------------------------------------------------- id allocation
class TestIdAllocator:
    __test__ = False  # not a pytest test class
    """TC-<requirement_id>-<n>, stable per (requirement_id, finding_id) key across re-runs."""

    _N = re.compile(r"^TC-(?P<rid>.+)-(?P<n>\d+)$")

    def __init__(self, existing: list[dict] | None = None) -> None:
        self.by_key: dict = {}
        self.max_n: Counter = Counter()
        for t in existing or []:
            self.by_key[(t["requirement_id"], t.get("finding_id"))] = t["test_case_id"]
            m = self._N.match(t["test_case_id"])
            if m and m.group("rid") == t["requirement_id"]:
                self.max_n[t["requirement_id"]] = max(self.max_n[t["requirement_id"]], int(m.group("n")))

    def id_for(self, requirement_id: str, finding_id: str | None) -> str:
        key = (requirement_id, finding_id)
        if key not in self.by_key:
            self.max_n[requirement_id] += 1
            self.by_key[key] = f"TC-{requirement_id}-{self.max_n[requirement_id]}"
        return self.by_key[key]


# --------------------------------------------------------------------------- generator
@dataclass
class TestgenConfig:
    __test__ = False  # not a pytest test class
    batch_size: int = 5          # requirements per call (tests are ~5x more output than findings)
    max_batch_chars: int = 12000
    long_requirement_chars: int = 4000
    max_attempts: int = 2
    skip_reviewed: bool = True   # do not regenerate requirements whose tests are all reviewed
    prompt_file: str = "testgen_v1.md"


@dataclass
class TestgenResult:
    __test__ = False  # not a pytest test class
    run_id: str
    started_at: str
    finished_at: str
    model: str
    is_mock: bool
    prompt_version: str
    prompt_sha256: str
    config: dict
    test_cases: list
    rejected: list
    checks: list
    calls: list
    stats: dict

    def to_dict(self) -> dict:
        return {
            "schema_version": C.SCHEMA_VERSION, "run_id": self.run_id, "started_at": self.started_at,
            "finished_at": self.finished_at, "model": self.model, "is_mock": self.is_mock,
            "prompt_version": self.prompt_version, "prompt_sha256": self.prompt_sha256, "config": self.config,
            "stats": self.stats, "test_cases": self.test_cases, "checks": self.checks, "rejected": self.rejected,
            "calls": self.calls,
        }

    def write_json(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return out


class TestCaseGenerator:
    __test__ = False  # not a pytest test class
    def __init__(self, client: LLMClient, config: TestgenConfig | None = None, store=None,
                 call_log_path: str | Path | None = None) -> None:
        self.client = client
        self.config = config or TestgenConfig()
        self.store = store
        self.call_log_path = Path(call_log_path) if call_log_path else None
        self.prompt: PromptTemplate = load_prompt(self.config.prompt_file)
        self.tool = tool_definition("propose_test_cases")

    # ---- unit building
    @staticmethod
    def build_units(requirements: list[dict], findings: list[dict], checked_ids: set | None = None) -> list[TestgenUnit]:
        """One unit per usable requirement. A finding is attached to its requirement_id (for pair findings,
        the requirement the evidence was quoted from), so each finding gets exactly one test."""
        texts: dict[str, str] = {}   # every usable requirement (context for pair findings)
        order: list[str] = []         # requirements that get tests in this run
        for rec in requirements:
            rid, text, pre = check_requirement_record(rec)
            if rid is None or pre.status != "ok" or rid in texts:
                continue
            texts[rid] = text
            if checked_ids is None or rid in checked_ids:
                order.append(rid)
        owned: dict = defaultdict(list)
        for f in findings:
            if f.get("status") in EXCLUDED_FINDING_STATUSES or f.get("requirement_id") not in order:
                continue
            owned[f["requirement_id"]].append(f)
        units = []
        for rid in order:
            fs = sorted(owned.get(rid, []), key=lambda f: f["finding_id"])
            rel = {f["related_requirement_id"]: texts[f["related_requirement_id"]]
                   for f in fs if f.get("related_requirement_id") in texts}
            units.append(TestgenUnit(rid, texts[rid], fs, rel))
        return units

    # ---- public
    def run(self, requirements: list[dict], findings: list[dict], checked_ids: set | None = None,
            run_id: str | None = None) -> TestgenResult:
        self.run_id = run_id or "tg-" + utc_now_iso().replace(":", "").replace("-", "") + "-" + uuid.uuid4().hex[:6]
        started = utc_now_iso()
        existing = self.store.get_test_cases() if self.store else []
        self._alloc = TestIdAllocator(existing)
        reviewed_keys = {(t["requirement_id"], t.get("finding_id")) for t in existing if t["status"] != "pending"}
        self._tests: list[dict] = []
        self._rejections: list[TestRejection] = []
        self._checks: dict[str, dict] = {}
        self._calls: list[dict] = []
        self._raw = 0
        self._retries = 0
        self._batch_n = 0
        self._produced: dict = defaultdict(set)

        units = self.build_units(requirements, findings, checked_ids)
        todo = []
        for u in units:
            if self.config.skip_reviewed and u.expected_keys <= reviewed_keys:
                self._checks[u.requirement_id] = self._check(u.requirement_id, TG_SKIPPED_REVIEWED, len(u.expected_keys), 0,
                                                             "all tests for this requirement are already reviewed")
            else:
                todo.append(u)
        cfg = self.config
        as_records = [{"requirement_id": u.requirement_id, "text": u.text, "_unit": u} for u in todo]
        for batch in chunk_requirements(as_records, cfg.batch_size, cfg.max_batch_chars, cfg.long_requirement_chars):
            self._process([r["_unit"] for r in batch], attempt=1)

        stats = self._stats(len(units))
        result = TestgenResult(
            run_id=self.run_id, started_at=started, finished_at=utc_now_iso(), model=self.client.model,
            is_mock=bool(getattr(self.client, "is_mock", False)), prompt_version=self.prompt.version,
            prompt_sha256=self.prompt.sha256, config=vars(cfg).copy(), test_cases=self._tests,
            rejected=[r.to_dict() for r in self._rejections], checks=list(self._checks.values()),
            calls=self._calls, stats=stats,
        )
        if self.store:
            self.store.upsert_test_cases(result.test_cases, result.run_id)
            for c in result.checks:
                self.store.record_testgen_check(c, result.run_id)
            done = {c["requirement_id"] for c in result.checks if c["status"] in (TG_GENERATED, TG_PARTIAL)}
            self.store.prune_stale_test_cases(result.run_id, done)
        return result

    # ---- one call + bounded retry for units with missing tests
    def _process(self, units: list[TestgenUnit], attempt: int) -> None:
        user = build_testgen_message(units)
        resp: LLMResponse = self.client.complete(self.prompt.system, user, self.tool)
        truncated = resp.stop_reason == "max_tokens"
        if resp.error or resp.tool_input is None or truncated:
            vr = TestValidationResult(malformed=True)
        else:
            vr = validate_test_output(resp.tool_input, units, self.prompt.version, self.client.model)

        for t in vr.tests:
            if (t["requirement_id"], t["finding_id"]) in self._produced[t["requirement_id"]]:
                continue  # already produced on an earlier attempt
            self._produced[t["requirement_id"]].add((t["requirement_id"], t["finding_id"]))
            self._tests.append({"test_case_id": self._alloc.id_for(t["requirement_id"], t["finding_id"]), **t})
        self._rejections.extend(vr.rejections)
        self._raw += vr.raw_count

        self._batch_n += 1
        record = {
            "ts": utc_now_iso(), "run_id": self.run_id, "batch_id": f"{self.run_id}-T{self._batch_n:03d}",
            "attempt": attempt, "mode": MODE_TESTGEN, "model": resp.model, "prompt_version": self.prompt.version,
            "system_sha256": self.prompt.sha256, "units": [u.requirement_id for u in units], "input": user,
            "output": resp.tool_input, "stop_reason": resp.stop_reason,
            "error": resp.error or ("output truncated (max_tokens)" if truncated else None),
            "latency_s": round(resp.latency_s, 4), "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens, "accepted": len(vr.tests), "rejected": len(vr.rejections),
        }
        self._calls.append(record)
        if self.call_log_path:
            self.call_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.call_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")

        rejected_per = Counter(r.requirement_id for r in vr.rejections if r.requirement_id)
        missing = []
        for u in units:
            have = self._produced[u.requirement_id] & u.expected_keys
            if have == u.expected_keys:
                self._checks[u.requirement_id] = self._check(u.requirement_id, TG_GENERATED, len(have), rejected_per[u.requirement_id])
            else:
                missing.append(u)
        if not missing:
            return
        why = record["error"] or "expected test(s) missing or rejected"
        if attempt < self.config.max_attempts:
            self._retries += 1
            if truncated and len(missing) > 1:
                mid = len(missing) // 2
                self._process(missing[:mid], attempt + 1)
                self._process(missing[mid:], attempt + 1)
            else:
                self._process(missing, attempt + 1)
            return
        for u in missing:
            have = self._produced[u.requirement_id] & u.expected_keys
            lacking = sorted(str(k[1]) for k in u.expected_keys - have)
            status = TG_PARTIAL if have else TG_ERROR
            self._checks[u.requirement_id] = self._check(
                u.requirement_id, status, len(have), rejected_per[u.requirement_id],
                f"no valid test after {attempt} attempt(s) for: {', '.join(lacking)} ({why})",
            )

    @staticmethod
    def _check(rid: str, status: str, tests_count: int, rejected_count: int = 0, detail: str = "") -> dict:
        return {"requirement_id": rid, "status": status, "tests_count": tests_count,
                "rejected_count": rejected_count, "detail": detail}

    def _stats(self, n_units: int) -> dict:
        by_status = Counter(c["status"] for c in self._checks.values())
        reasons = Counter(r.reason for r in self._rejections)
        lat = sorted(c["latency_s"] for c in self._calls)
        assumed = sum(1 for t in self._tests if has_assumptions(t))
        return {
            "requirements_total": n_units,
            **{f"requirements_{s}": by_status.get(s, 0) for s in TESTGEN_STATUSES},
            "llm_calls": len(self._calls),
            "retries": self._retries,
            "raw_tests": self._raw,
            "accepted_tests": len(self._tests),
            "rejected_tests": len(self._rejections),
            "invalid_test_rate": round(len(self._rejections) / self._raw, 4) if self._raw else None,
            "tests_with_assumed_values": assumed,
            "rejections_by_reason": dict(reasons),
            "latency_s_total": round(sum(lat), 3),
            "latency_s_mean": round(sum(lat) / len(lat), 3) if lat else None,
            "latency_s_p95": lat[min(len(lat) - 1, math.ceil(0.95 * len(lat)) - 1)] if lat else None,
            "input_tokens": sum(c["input_tokens"] or 0 for c in self._calls),
            "output_tokens": sum(c["output_tokens"] or 0 for c in self._calls),
        }
