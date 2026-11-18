"""End-to-end detection chain:

  Ali Aljasim's extraction output -> pre-checks -> batch builder ->
  prompt + LLM (forced tool use) -> validator -> storage (SQLite + JSON) ->
  Ahmed Kanaan's UI

Two passes (see docs/batching_note.md):
  1. single: ambiguous / missing_measure / untestable, batches of requirements
     1b. second look (only when the prompt's front matter names one, detect_v3): requirements that got at least one
         single-mode finding are asked once more for issues of the types NOT yet reported (docs/week12_detect_v3.md)
  2. pair:   duplicate_meaning / potential_conflict, ONLY for Khalid Kanaan's candidate pairs
"""
from __future__ import annotations
import json
import math
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import constants as C
from .batching import chunk_pairs, chunk_requirements
from .candidate_detection import detect_candidates
from .llm_client import LLMClient, LLMResponse
from .preprocess import check_requirement_record
from .prompt import PromptTemplate, build_pair_message, build_second_look_message, build_single_message, load_prompt
from .schemas import tool_definition
from .storage import FindingStore
from .util import utc_now_iso
from .validator import (
    R_DUPLICATE_FINDING,
    UNGROUNDED_REASONS,
    Rejection,
    ValidationContext,
    ValidationResult,
    pair_key,
    pair_label,
    validate_tool_output,
)

_PRECHECK_TO_STATUS = {
    "empty": C.CHECK_SKIPPED_EMPTY,
    "heading": C.CHECK_SKIPPED_HEADING,
    "invalid": C.CHECK_INVALID,
}


@dataclass
class DetectConfig:
    batch_size: int = 8             # requirements per single-mode call (planned range 5-10)
    pair_batch_size: int = 6        # candidate pairs per pair-mode call
    max_batch_chars: int = 12000    # close a batch early beyond this many characters of requirement text
    long_requirement_chars: int = 4000  # at/above this, a requirement (or pair) is sent alone, untruncated
    max_attempts: int = 2           # first call + retries for results the model failed to return
    min_confidence: float = 0.0     # findings below this are dropped (counted in stats); 0 = keep all
    prompt_file: str = C.DEFAULT_DETECT_PROMPT
    second_look_min_confidence: float = 0.70  # second-look findings below this are dropped (detect_v3 only)
    candidate_method: str = "sequence"  # opt-in token/hybrid; keep existing default
    candidate_threshold: float = 0.65

    def __post_init__(self):
        detect_candidates([], threshold=self.candidate_threshold, method=self.candidate_method)


@dataclass
class RunResult:
    run_id: str
    started_at: str
    finished_at: str
    model: str
    is_mock: bool
    prompt_version: str
    prompt_sha256: str
    input_label: str
    config: dict
    findings: list
    rejected: list
    checks: list
    calls: list
    skipped_pairs: list
    rejected_inputs: list
    stats: dict

    def to_dict(self) -> dict:
        return {
            "schema_version": C.SCHEMA_VERSION,
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "model": self.model,
            "is_mock": self.is_mock,
            "prompt_version": self.prompt_version,
            "prompt_sha256": self.prompt_sha256,
            "input": self.input_label,
            "config": self.config,
            "stats": self.stats,
            "findings": self.findings,
            "checks": self.checks,
            "rejected": self.rejected,
            "skipped_pairs": self.skipped_pairs,
            "rejected_inputs": self.rejected_inputs,
            "calls": self.calls,
        }

    def write_json(self, path: str | Path) -> Path:
        # Keep run reports human-readable while retaining Unicode requirement
        # text exactly as it appeared in the source document.
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return out


# --------------------------------------------------------------------------- file helpers
def load_requirements_file(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("requirements", [])
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON array (or an object with a 'requirements' array)")
    return data


def load_pairs_file(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("pairs", data.get("candidate_pairs", []))
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON array (or an object with a 'pairs' array)")
    return data


# --------------------------------------------------------------------------- detector
class Detector:
    def __init__(
        self,
        client: LLMClient,
        config: DetectConfig | None = None,
        store: FindingStore | None = None,
        call_log_path: str | Path | None = None,
    ) -> None:
        self.client = client
        self.config = config or DetectConfig()
        self.store = store
        self.call_log_path = Path(call_log_path) if call_log_path else None
        self.prompt: PromptTemplate = load_prompt(self.config.prompt_file)
        second = self.prompt.meta.get("second_look")
        self.second_look: PromptTemplate | None = load_prompt(second) if second else None
        self.tool = tool_definition("report_findings")

    # ---- public
    def run(
        self,
        requirements: list[dict],
        candidate_pairs: list[dict] | None = None,
        run_id: str | None = None,
        input_label: str = "",
        pair_context: list[dict] | None = None,
    ) -> RunResult:
        """`pair_context`: extra requirement records whose text may be used to judge candidate pairs but which
        are NOT re-checked on their own (Week 7 revisions: unchanged requirements paired with changed ones)."""
        self.run_id = run_id or "run-" + utc_now_iso().replace(":", "").replace("-", "") + "-" + uuid.uuid4().hex[:6]
        started = utc_now_iso()
        self._findings: list[dict] = []
        self._rejections: list = []
        self._checks: dict[str, dict] = {}
        self._calls: list[dict] = []
        self._skipped_pairs: list[dict] = []
        self._rejected_inputs: list[dict] = []
        self._raw_findings = 0
        self._retries = 0
        self._low_confidence_dropped = 0
        self._batch_counter = Counter()
        self._sl = Counter()  # second-look stats

        texts: dict[str, str] = {}
        eligible: list[dict] = []
        for idx, rec in enumerate(requirements):
            rid, text, pre = check_requirement_record(rec)
            if rid is None:
                self._rejected_inputs.append({"index": idx, "detail": pre.detail})
                continue
            if rid in texts or rid in self._checks:
                self._rejected_inputs.append({"index": idx, "detail": f"duplicate requirement_id {rid!r}; first occurrence kept"})
                continue
            if pre.status == "ok":
                texts[rid] = text
                eligible.append({**rec, "requirement_id": rid, "text": text})
            else:
                # Skipped requirements are recorded but never join `texts`, so they cannot enter pairs.
                self._checks[rid] = self._check(rid, "requirement", _PRECHECK_TO_STATUS[pre.status], detail=pre.detail)

        cfg = self.config
        for batch in chunk_requirements(eligible, cfg.batch_size, cfg.max_batch_chars, cfg.long_requirement_chars):
            self._process(batch, C.MODE_SINGLE, attempt=1)
        if self.second_look is not None:
            self._second_look_pass(eligible)

        pair_texts = dict(texts)
        context_ok: list[dict] = []
        for rec in pair_context or []:
            rid, text, pre = check_requirement_record(rec)
            if rid is not None and pre.status == "ok" and rid not in pair_texts:
                pair_texts[rid] = text
                context_ok.append({**rec, "requirement_id": rid, "text": text})
        self._pairs_source = "supplied" if candidate_pairs is not None else "automatic"
        t_cand = time.perf_counter()
        if candidate_pairs is None:
            # Khalid Kanaan's automatic candidate detection. In a revision run (Week 7) the unchanged
            # requirements are context only, so keep just the pairs that touch a re-checked requirement.
            candidate_pairs = detect_candidates(eligible + context_ok, threshold=cfg.candidate_threshold, method=cfg.candidate_method)
            if context_ok:
                candidate_pairs = [p for p in candidate_pairs if p["id_a"] in texts or p["id_b"] in texts]
        self._candidate_s = time.perf_counter() - t_cand
        pairs = self._prepare_pairs(candidate_pairs, pair_texts)
        for batch in chunk_pairs(pairs, cfg.pair_batch_size, cfg.max_batch_chars, cfg.long_requirement_chars):
            self._process(batch, C.MODE_PAIR, attempt=1)

        finished = utc_now_iso()
        stats = self._stats(len(requirements), len(candidate_pairs or []), len(pairs))
        result = RunResult(
            run_id=self.run_id,
            started_at=started,
            finished_at=finished,
            model=self.client.model,
            is_mock=bool(getattr(self.client, "is_mock", False)),
            prompt_version=self.prompt.version,
            prompt_sha256=self.prompt.sha256,
            input_label=input_label,
            config={**vars(cfg), **({"second_look_prompt": self.second_look.version,
                                      "second_look_sha256": self.second_look.sha256} if self.second_look else {})},
            findings=self._findings,
            rejected=[r.to_dict() for r in self._rejections],
            checks=list(self._checks.values()),
            calls=self._calls,
            skipped_pairs=self._skipped_pairs,
            rejected_inputs=self._rejected_inputs,
            stats=stats,
        )
        self._store(result)
        return result

    # ---- pairs
    def _prepare_pairs(self, candidate_pairs: list[dict], texts: dict[str, str]) -> list[dict]:
        valid, seen = [], set()
        for p in candidate_pairs:
            a = p.get("id_a") if isinstance(p, dict) else None
            b = p.get("id_b") if isinstance(p, dict) else None
            reason = None
            if not isinstance(a, str) or not isinstance(b, str):
                reason = "pair record needs string id_a and id_b"
            elif a == b:
                reason = "pair links a requirement to itself"
            elif not texts.get(a) or not texts.get(b):
                reason = "id is unknown, or the requirement was skipped/invalid"
            elif pair_key(a, b) in seen:
                reason = "duplicate pair (a,b)/(b,a)"
            if reason:
                self._skipped_pairs.append({"pair": p, "reason": reason})
                continue
            seen.add(pair_key(a, b))
            valid.append(
                {
                    "id_a": a, "id_b": b, "similarity": p.get("similarity"),
                    "suspected_type": p.get("suspected_type"), "text_a": texts[a], "text_b": texts[b],
                }
            )
        return valid

    # ---- one LLM call (+ bounded retry for anything the model did not return)
    def _process(self, units: list[dict], mode: str, attempt: int) -> None:
        if mode == C.MODE_SINGLE:
            user = build_single_message(units)
            ctx_texts = {u["requirement_id"]: u["text"] for u in units}
            keys: list[Any] = [u["requirement_id"] for u in units]
            labels = list(keys)
            candidate_set: set = set()
        else:
            user = build_pair_message(units)
            ctx_texts = {}
            for u in units:
                ctx_texts[u["id_a"]] = u["text_a"]
                ctx_texts[u["id_b"]] = u["text_b"]
            keys = [pair_key(u["id_a"], u["id_b"]) for u in units]
            labels = [pair_label(u["id_a"], u["id_b"]) for u in units]
            candidate_set = set(keys)

        ctx = ValidationContext(
            mode=mode,
            texts=ctx_texts,
            batch_ids=set(ctx_texts),
            candidate_pairs=candidate_set,
            prompt_version=self.prompt.version,
            model=self.client.model,
        )
        resp: LLMResponse = self.client.complete(self.prompt.system, user, self.tool)
        truncated = resp.stop_reason == "max_tokens"
        if resp.error or resp.tool_input is None or truncated:
            vr = ValidationResult(malformed=True)
        else:
            vr = validate_tool_output(resp.tool_input, ctx)

        accepted = [f for f in vr.findings if f["confidence"] >= self.config.min_confidence]
        self._low_confidence_dropped += len(vr.findings) - len(accepted)
        self._findings.extend(accepted)
        self._rejections.extend(vr.rejections)
        self._raw_findings += vr.raw_finding_count

        self._batch_counter[mode] += 1
        batch_id = f"{self.run_id}-{'S' if mode == C.MODE_SINGLE else 'P'}{self._batch_counter[mode]:03d}"
        record = {
            "ts": utc_now_iso(),
            "run_id": self.run_id,
            "batch_id": batch_id,
            "attempt": attempt,
            "mode": mode,
            "model": resp.model,
            "prompt_version": self.prompt.version,
            "system_sha256": self.prompt.sha256,
            "units": labels,
            "input": user,
            "output": resp.tool_input,
            "stop_reason": resp.stop_reason,
            "error": resp.error or ("output truncated (max_tokens)" if truncated else None),
            "latency_s": round(resp.latency_s, 4),
            "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens,
            "accepted": len(accepted),
            "rejected": len(vr.rejections),
        }
        self._calls.append(record)
        self._log_call(record)

        per_accepted, per_rejected = Counter(), Counter()
        for f in accepted:
            per_accepted[self._unit_of(mode, f["requirement_id"], f["related_requirement_id"])] += 1
        for r in vr.rejections:
            if r.requirement_id is None:
                continue
            if mode == C.MODE_PAIR and r.related_requirement_id is None:
                continue
            per_rejected[self._unit_of(mode, r.requirement_id, r.related_requirement_id)] += max(r.count, 0)
        missing = []
        for u, k, label in zip(units, keys, labels):
            if k in vr.returned_keys:
                kind = "requirement" if mode == C.MODE_SINGLE else "pair"
                self._checks[label] = self._check(
                    label, kind, C.CHECK_CHECKED, per_accepted[k], per_rejected[k],
                    detail=f"{per_rejected[k]} model finding(s) rejected by validator" if per_rejected[k] else "",
                )
            else:
                missing.append((u, label))

        if not missing:
            return
        why = record["error"] or "missing from model output"
        if attempt < self.config.max_attempts:
            self._retries += 1
            subset = [u for u, _ in missing]
            if truncated and len(subset) > 1:
                mid = len(subset) // 2
                self._process(subset[:mid], mode, attempt + 1)
                self._process(subset[mid:], mode, attempt + 1)
            else:
                self._process(subset, mode, attempt + 1)
        else:
            kind = "requirement" if mode == C.MODE_SINGLE else "pair"
            for _, label in missing:
                self._checks[label] = self._check(label, kind, C.CHECK_ERROR, detail=f"no valid result after {attempt} attempt(s): {why}")

    # ---- detect_v3: second look at requirements that already have a single-mode finding
    def _second_look_pass(self, eligible: list[dict]) -> None:
        by_req: dict[str, list[dict]] = {}
        for f in self._findings:
            if f["related_requirement_id"] is None and f["issue_type"] in C.SINGLE_ISSUE_TYPES:
                by_req.setdefault(f["requirement_id"], []).append(f)
        units = []
        for rec in eligible:
            rid = rec["requirement_id"]
            found = by_req.get(rid, [])
            if not found or self._checks.get(rid, {}).get("status") != C.CHECK_CHECKED:
                continue
            types = {f["issue_type"] for f in found}
            still = [t for t in C.SINGLE_ISSUE_TYPES if t not in types]
            if still:
                units.append({"requirement_id": rid, "text": rec["text"], "still": still, "existing": found,
                              "already": [(f["issue_type"], f["evidence_quote"]) for f in found]})
        self._sl["requirements"] = len(units)
        cfg = self.config
        for batch in chunk_requirements(units, cfg.batch_size, cfg.max_batch_chars, cfg.long_requirement_chars):
            self._second_look_call(batch, attempt=1)

    def _second_look_call(self, units: list[dict], attempt: int) -> None:
        sl = self.second_look
        user = build_second_look_message(units)
        ctx = ValidationContext(mode=C.MODE_SINGLE, texts={u["requirement_id"]: u["text"] for u in units},
                                batch_ids={u["requirement_id"] for u in units},
                                prompt_version=f"{self.prompt.version}/{sl.version}", model=self.client.model)
        resp: LLMResponse = self.client.complete(sl.system, user, self.tool)
        truncated = resp.stop_reason == "max_tokens"
        vr = ValidationResult(malformed=True) if (resp.error or resp.tool_input is None or truncated) \
            else validate_tool_output(resp.tool_input, ctx)
        self._sl["calls"] += 1
        self._raw_findings += vr.raw_finding_count

        by_id = {u["requirement_id"]: u for u in units}
        added, rejected = Counter(), Counter()
        new_types: dict[str, set] = {}
        for f in vr.findings:
            u = by_id[f["requirement_id"]]
            clash = None
            if f["issue_type"] not in u["still"]:
                clash = f"{f['issue_type']} was already reported in the main pass"
            elif f["issue_type"] in new_types.get(u["requirement_id"], set()):
                clash = f"more than one new {f['issue_type']} finding in the second look"
            elif any(f["evidence_char_start"] < e["evidence_char_end"] and f["evidence_char_end"] > e["evidence_char_start"]
                     for e in u["existing"]):
                clash = "evidence overlaps a finding already reported in the main pass"
            if clash:
                self._rejections.append(Rejection(R_DUPLICATE_FINDING, f"second look: {clash}", f["requirement_id"], None, 1,
                                                  {k: f[k] for k in ("issue_type", "evidence_quote", "confidence")}))
                rejected[f["requirement_id"]] += 1
                continue
            if f["confidence"] < self.config.second_look_min_confidence:
                self._sl["low_confidence_dropped"] += 1
                continue
            new_types.setdefault(u["requirement_id"], set()).add(f["issue_type"])
            self._findings.append(f)
            added[f["requirement_id"]] += 1
        for r in vr.rejections:
            self._rejections.append(r)
            if r.requirement_id:
                rejected[r.requirement_id] += max(r.count, 0)
        self._sl["added"] += sum(added.values())
        self._sl["rejected"] += sum(rejected.values())

        self._batch_counter["second_look"] += 1
        record = {
            "ts": utc_now_iso(), "run_id": self.run_id,
            "batch_id": f"{self.run_id}-L{self._batch_counter['second_look']:03d}", "attempt": attempt,
            "mode": "second_look", "model": resp.model, "prompt_version": sl.version, "system_sha256": sl.sha256,
            "units": list(by_id), "input": user, "output": resp.tool_input, "stop_reason": resp.stop_reason,
            "error": resp.error or ("output truncated (max_tokens)" if truncated else None),
            "latency_s": round(resp.latency_s, 4), "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens, "accepted": sum(added.values()), "rejected": sum(rejected.values()),
        }
        self._calls.append(record)
        self._log_call(record)
        for rid in by_id:
            chk = self._checks.get(rid)
            if chk and (added[rid] or rejected[rid]):
                chk["findings_count"] += added[rid]
                chk["rejected_count"] += rejected[rid]

        missing = [u for u in units if u["requirement_id"] not in vr.returned_keys]
        if missing and attempt < self.config.max_attempts:
            self._retries += 1
            self._second_look_call(missing, attempt + 1)
        elif missing:
            # The main-pass findings stand; the requirement is not marked as an error.
            self._sl["errors"] += len(missing)

    @staticmethod
    def _unit_of(mode: str, rid: str, rel: str | None):
        return rid if mode == C.MODE_SINGLE else pair_key(rid, rel)

    @staticmethod
    def _check(key: str, kind: str, status: str, findings_count: int = 0, rejected_count: int = 0, detail: str = "") -> dict:
        return {
            "check_key": key, "kind": kind, "status": status,
            "findings_count": findings_count, "rejected_count": rejected_count, "detail": detail,
        }

    # ---- logging / stats / storage
    def _log_call(self, record: dict) -> None:
        if not self.call_log_path:
            return
        self.call_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.call_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _stats(self, n_requirements: int, n_pairs_in: int, n_pairs_ok: int) -> dict:
        by_status = Counter(c["status"] for c in self._checks.values() if c["kind"] == "requirement")
        pair_by_status = Counter(c["status"] for c in self._checks.values() if c["kind"] == "pair")
        reasons = Counter()
        for r in self._rejections:
            reasons[r.reason] += max(r.count, 1)
        ungrounded = sum(r.count for r in self._rejections if r.reason in UNGROUNDED_REASONS)
        latencies = sorted(c["latency_s"] for c in self._calls)
        return {
            "requirements_total": n_requirements,
            "requirements_checked": by_status.get(C.CHECK_CHECKED, 0),
            "requirements_skipped_empty": by_status.get(C.CHECK_SKIPPED_EMPTY, 0),
            "requirements_skipped_heading": by_status.get(C.CHECK_SKIPPED_HEADING, 0),
            "requirements_invalid": by_status.get(C.CHECK_INVALID, 0) + len(self._rejected_inputs),
            "requirements_error": by_status.get(C.CHECK_ERROR, 0),
            "pairs_total": n_pairs_in,
            "pairs_checked": pair_by_status.get(C.CHECK_CHECKED, 0),
            "pairs_skipped": len(self._skipped_pairs),
            "pairs_error": pair_by_status.get(C.CHECK_ERROR, 0),
            "llm_calls": len(self._calls),
            "retries": self._retries,
            "raw_findings": self._raw_findings,
            "accepted_findings": len(self._findings),
            "rejected_findings": sum(r.count for r in self._rejections),
            "ungrounded_rejections": ungrounded,
            "ungrounded_evidence_rate": round(ungrounded / self._raw_findings, 4) if self._raw_findings else None,
            "low_confidence_dropped": self._low_confidence_dropped,
            **({"second_look_requirements": self._sl["requirements"], "second_look_calls": self._sl["calls"],
                "second_look_added": self._sl["added"], "second_look_rejected": self._sl["rejected"],
                "second_look_low_confidence_dropped": self._sl["low_confidence_dropped"],
                "second_look_errors": self._sl["errors"]} if self.second_look is not None else {}),
            "rejections_by_reason": dict(reasons),
            "latency_s_total": round(sum(latencies), 3),
            "latency_s_mean": round(sum(latencies) / len(latencies), 3) if latencies else None,
            "latency_s_p95": latencies[min(len(latencies) - 1, math.ceil(0.95 * len(latencies)) - 1)] if latencies else None,
            "input_tokens": sum(c["input_tokens"] or 0 for c in self._calls),
            "output_tokens": sum(c["output_tokens"] or 0 for c in self._calls),
            # Week 12, E2E timing: Khalid Kanaan's candidate detection is timed apart from the LLM calls
            "candidate_detection_s": round(getattr(self, "_candidate_s", 0.0), 4),
            "candidate_pairs_source": getattr(self, "_pairs_source", "supplied"),
        }

    def _store(self, result: RunResult) -> None:
        if not self.store:
            return
        self.store.upsert_findings(result.findings, result.run_id)
        for c in result.checks:
            self.store.record_check(c, result.run_id)
        checked_reqs = {c["check_key"] for c in result.checks if c["kind"] == "requirement" and c["status"] == C.CHECK_CHECKED}
        checked_pairs = {c["check_key"] for c in result.checks if c["kind"] == "pair" and c["status"] == C.CHECK_CHECKED}
        self.store.prune_stale(result.run_id, checked_reqs, checked_pairs)
