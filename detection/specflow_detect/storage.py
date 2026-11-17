"""Where validated findings live so Ahmed Kanaan's UI can read them.

Source of truth: a SQLite file (default output/specflow_findings.db), WAL mode so the UI can read
while detection writes. A JSON export (output/findings.json) is written for anything that prefers
a flat file. Both contain exactly the finding shape in schemas/finding.schema.json.

Rules that protect Ahmed Kanaan's reviewer workflow:
  * Re-running unchanged requirements preserves reviewer decisions. Revision replacement archives
    old decisions and removes affected rows from the current workspace.
  * Only findings that are still 'pending' and no longer produced are pruned on re-run.
  * A `checks` table records requirements/pairs that were checked and had NO findings, so the UI can
    tell "no issues found" from "not checked yet" (and show skipped / error states).
  * A reviewer-edited finding (status 'changed') keeps the reviewer's explanation on re-run.

Week 6 additions (same file, same rules):
  * `test_cases` + `testgen_checks`: generated test cases and per-requirement generation outcome.
    Reviewed test cases (status != pending) are preserved while their requirements remain unchanged.
  * `requirements`: a pass-through snapshot of Ali Aljasim's records used for the last run, so the API can
    serve requirement text/source next to findings. Ali Aljasim remains the owner of this shape.
  * `runs`: one row per detection / test-generation run (model, prompt, stats) for the UI header and the MCR.

Week 7 additions (document revisions, see specflow_detect/versioning.py):
  * `requirement_changes`: unchanged / modified / added / removed per requirement for the latest revision.
  * `trace_flags`: reviewed findings/tests whose requirement changed or was removed after the decision.
    Flags never change a status; any reviewer action on the item clears its flag.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import constants as C
from .util import utc_now_iso
from .schemas import errors_for_case
from .validator import pair_label

_STATUS_LIST = ",".join(f"'{s}'" for s in C.STATUSES)
_SCHEMA_SQL = f"""
CREATE TABLE IF NOT EXISTS versions (
  version_id INTEGER PRIMARY KEY AUTOINCREMENT,
  archived_at TEXT NOT NULL,
  snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
  finding_id TEXT PRIMARY KEY,
  requirement_id TEXT NOT NULL,
  issue_type TEXT NOT NULL,
  evidence_quote TEXT NOT NULL,
  evidence_char_start INTEGER NOT NULL,
  evidence_char_end INTEGER NOT NULL,
  confidence REAL NOT NULL,
  explanation TEXT NOT NULL,
  related_requirement_id TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ({_STATUS_LIST})),
  prompt_version TEXT,
  model TEXT,
  created_at TEXT,
  updated_at TEXT,
  last_run_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_findings_req ON findings(requirement_id);
CREATE INDEX IF NOT EXISTS idx_findings_related ON findings(related_requirement_id);
CREATE TABLE IF NOT EXISTS test_cases (
  test_case_id TEXT PRIMARY KEY,
  requirement_id TEXT NOT NULL,
  finding_id TEXT,
  title TEXT NOT NULL,
  preconditions TEXT NOT NULL,
  steps TEXT NOT NULL,
  expected_result TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ({_STATUS_LIST})),
  prompt_version TEXT,
  model TEXT,
  created_at TEXT,
  updated_at TEXT,
  last_run_id TEXT
);
CREATE INDEX IF NOT EXISTS idx_tests_req ON test_cases(requirement_id);
CREATE INDEX IF NOT EXISTS idx_tests_finding ON test_cases(finding_id);
CREATE TABLE IF NOT EXISTS testgen_checks (
  requirement_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,
  tests_count INTEGER NOT NULL DEFAULT 0,
  rejected_count INTEGER NOT NULL DEFAULT 0,
  detail TEXT,
  last_run_id TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS requirements (
  requirement_id TEXT PRIMARY KEY,
  position INTEGER NOT NULL,
  record TEXT NOT NULL,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  model TEXT,
  is_mock INTEGER NOT NULL DEFAULT 0,
  prompt_version TEXT,
  input_label TEXT,
  stats TEXT
);
CREATE TABLE IF NOT EXISTS requirement_changes (
  requirement_id TEXT PRIMARY KEY,
  change_type TEXT NOT NULL,
  from_version TEXT,
  to_version TEXT,
  old_text TEXT,
  new_text TEXT,
  run_id TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS trace_flags (
  item_type TEXT NOT NULL,
  item_id TEXT NOT NULL,
  requirement_id TEXT,
  reason TEXT NOT NULL,
  detail TEXT,
  run_id TEXT,
  created_at TEXT,
  PRIMARY KEY (item_type, item_id)
);
CREATE TABLE IF NOT EXISTS assistant_guide (
  slot INTEGER PRIMARY KEY CHECK (slot = 1),
  name TEXT NOT NULL,
  text TEXT NOT NULL,
  uploaded_at TEXT
);
CREATE TABLE IF NOT EXISTS source_document (
  slot INTEGER PRIMARY KEY CHECK (slot = 1),
  filename TEXT NOT NULL,
  media_type TEXT NOT NULL,
  meta TEXT NOT NULL,
  document_text TEXT,
  file BLOB,
  stored_at TEXT
);
CREATE TABLE IF NOT EXISTS run_history (
  history_id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT,
  finished_at TEXT,
  label TEXT,
  status TEXT,
  record TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
  check_key TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  findings_count INTEGER NOT NULL DEFAULT 0,
  rejected_count INTEGER NOT NULL DEFAULT 0,
  detail TEXT,
  last_run_id TEXT,
  updated_at TEXT
);
"""

_FINDING_COLUMNS = (
    "finding_id", "requirement_id", "issue_type", "evidence_quote", "evidence_char_start",
    "evidence_char_end", "confidence", "explanation", "related_requirement_id", "status",
    "prompt_version", "model", "created_at",
)
_UPDATABLE = (
    "requirement_id", "issue_type", "evidence_quote", "evidence_char_start", "evidence_char_end",
    "confidence", "explanation", "related_requirement_id", "prompt_version", "model",
)


_TEST_COLUMNS = (
    "test_case_id", "requirement_id", "finding_id", "title", "preconditions", "steps", "expected_result",
    "status", "prompt_version", "model", "created_at",
)
_TEST_JSON_COLUMNS = ("preconditions", "steps")
# Fields a reviewer may edit in the UI (Edit -> status 'changed').
TEST_EDITABLE = ("title", "preconditions", "steps", "expected_result")


class FindingStore:
    def __init__(self, db_path: str | Path = "output/specflow_findings.db", check_same_thread: bool = True) -> None:
        self.path = Path(db_path)
        if str(db_path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=check_same_thread)
        self._conn.row_factory = sqlite3.Row
        if str(db_path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA_SQL)
        # Keep edited explanations even when their review status later changes.
        columns = {r["name"] for r in self._conn.execute("PRAGMA table_info(findings)")}
        if "explanation_edited" not in columns:
            self._conn.execute("ALTER TABLE findings ADD COLUMN explanation_edited INTEGER NOT NULL DEFAULT 0")
            self._conn.execute("UPDATE findings SET explanation_edited=1 WHERE status='changed'")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------ writes
    def upsert_findings(self, findings: list[dict], run_id: str) -> None:
        now = utc_now_iso()
        cur = self._conn.cursor()
        for f in findings:
            exists = cur.execute("SELECT status, explanation_edited FROM findings WHERE finding_id=?", (f["finding_id"],)).fetchone()
            if exists:
                # status deliberately NOT updated; a reviewer-edited explanation ('changed') is kept too
                cols = [c for c in _UPDATABLE if not (c == "explanation" and exists["explanation_edited"])]
                sets = ", ".join(f"{c}=?" for c in cols)
                cur.execute(
                    f"UPDATE findings SET {sets}, updated_at=?, last_run_id=? WHERE finding_id=?",
                    [f[c] for c in cols] + [now, run_id, f["finding_id"]],
                )
            else:
                cols = ", ".join(_FINDING_COLUMNS) + ", updated_at, last_run_id"
                marks = ", ".join("?" for _ in range(len(_FINDING_COLUMNS) + 2))
                cur.execute(
                    f"INSERT INTO findings ({cols}) VALUES ({marks})",
                    [f.get(c) for c in _FINDING_COLUMNS] + [now, run_id],
                )
        self._conn.commit()

    def record_check(self, check: dict, run_id: str) -> None:
        self._conn.execute(
            "INSERT INTO checks (check_key, kind, status, findings_count, rejected_count, detail, last_run_id, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(check_key) DO UPDATE SET "
            "kind=excluded.kind, status=excluded.status, findings_count=excluded.findings_count, "
            "rejected_count=excluded.rejected_count, detail=excluded.detail, last_run_id=excluded.last_run_id, "
            "updated_at=excluded.updated_at",
            (
                check["check_key"], check["kind"], check["status"], check.get("findings_count", 0),
                check.get("rejected_count", 0), check.get("detail", ""), run_id, utc_now_iso(),
            ),
        )
        self._conn.commit()

    def prune_stale(self, run_id: str, requirement_ids: set, pair_labels: set) -> int:
        """Delete still-pending findings that were NOT re-produced by this run, for the
        requirements/pairs this run actually checked. Reviewed findings are never deleted."""
        cur = self._conn.cursor()
        # A reviewed test still needs its finding for traceability, even if the
        # finding itself was pending and the detector no longer proposes it.
        protected = {row[0] for row in cur.execute(
            "SELECT DISTINCT finding_id FROM test_cases WHERE finding_id IS NOT NULL AND status<>'pending'"
        )}
        stale = []
        for row in cur.execute(
            "SELECT finding_id, requirement_id, related_requirement_id FROM findings "
            "WHERE status='pending' AND last_run_id<>?", (run_id,)
        ):
            fid, rid, related = row
            checked = pair_label(rid, related) in pair_labels if related is not None else rid in requirement_ids
            if checked and fid not in protected:
                stale.append((fid,))
        cur.executemany("DELETE FROM test_cases WHERE finding_id=? AND status='pending'", stale)
        cur.executemany("DELETE FROM findings WHERE finding_id=?", stale)
        self._conn.commit()
        return len(stale)

    def set_status(self, finding_id: str, status: str) -> None:
        """What Ahmed Kanaan's backend does on Accept/Reject/Edit (provided here for tests and demos)."""
        if status not in C.STATUSES:
            raise ValueError(f"status must be one of {C.STATUSES}")
        self._conn.execute(
            "UPDATE findings SET status=?, updated_at=? WHERE finding_id=?", (status, utc_now_iso(), finding_id)
        )
        self._conn.commit()

    def update_finding(self, finding_id: str, status: str | None = None, explanation: str | None = None) -> dict | None:
        """Reviewer action from the UI. Editing the explanation without an explicit status marks it 'changed'."""
        row = self._conn.execute("SELECT 1 FROM findings WHERE finding_id=?", (finding_id,)).fetchone()
        if row is None:
            return None
        if explanation is not None:
            if not isinstance(explanation, str) or not explanation.strip():
                raise ValueError("explanation must be a non-empty string")
            self._conn.execute("UPDATE findings SET explanation=?, updated_at=?, explanation_edited=1 WHERE finding_id=?",
                               (explanation.strip(), utc_now_iso(), finding_id))
            if status is None:
                status = "changed"
        if status is not None:
            self.set_status(finding_id, status)
        self.clear_flag("finding", finding_id)   # the reviewer has looked at it again
        self._conn.commit()
        return self.get_finding(finding_id)

    # ------------------------------------------------------------------ test cases (Week 6)
    def upsert_test_cases(self, tests: list[dict], run_id: str) -> None:
        now = utc_now_iso()
        cur = self._conn.cursor()
        for t in tests:
            row = cur.execute("SELECT status FROM test_cases WHERE test_case_id=?", (t["test_case_id"],)).fetchone()
            vals = {c: (json.dumps(t.get(c, []), ensure_ascii=False) if c in _TEST_JSON_COLUMNS else t.get(c)) for c in _TEST_COLUMNS}
            if row is None:
                cols = ", ".join(_TEST_COLUMNS) + ", updated_at, last_run_id"
                marks = ", ".join("?" for _ in range(len(_TEST_COLUMNS) + 2))
                cur.execute(f"INSERT INTO test_cases ({cols}) VALUES ({marks})", [vals[c] for c in _TEST_COLUMNS] + [now, run_id])
            elif row["status"] == "pending":
                upd = [c for c in _TEST_COLUMNS if c not in ("test_case_id", "status", "created_at")]
                cur.execute(
                    f"UPDATE test_cases SET {', '.join(f'{c}=?' for c in upd)}, updated_at=?, last_run_id=? WHERE test_case_id=?",
                    [vals[c] for c in upd] + [now, run_id, t["test_case_id"]],
                )
            else:  # reviewed: keep the reviewed content, just mark it as seen by this run
                cur.execute("UPDATE test_cases SET last_run_id=? WHERE test_case_id=?", (run_id, t["test_case_id"]))
        self._conn.commit()

    def prune_stale_test_cases(self, run_id: str, requirement_ids: set) -> int:
        """Delete pending test cases of the given requirements that this run did not re-produce."""
        cur = self._conn.cursor()
        deleted = 0
        for rid in requirement_ids:
            cur.execute("DELETE FROM test_cases WHERE requirement_id=? AND status='pending' AND last_run_id<>?", (rid, run_id))
            deleted += cur.rowcount
        self._conn.commit()
        return deleted

    def record_testgen_check(self, check: dict, run_id: str) -> None:
        self._conn.execute(
            "INSERT INTO testgen_checks (requirement_id, status, tests_count, rejected_count, detail, last_run_id, updated_at) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(requirement_id) DO UPDATE SET status=excluded.status, "
            "tests_count=excluded.tests_count, rejected_count=excluded.rejected_count, detail=excluded.detail, "
            "last_run_id=excluded.last_run_id, updated_at=excluded.updated_at",
            (check["requirement_id"], check["status"], check.get("tests_count", 0), check.get("rejected_count", 0),
             check.get("detail", ""), run_id, utc_now_iso()),
        )
        self._conn.commit()

    def update_test_case(self, test_case_id: str, status: str | None = None, **edits) -> dict | None:
        """Reviewer action from the UI. Editing any field without an explicit status marks it 'changed'."""
        if self._conn.execute("SELECT 1 FROM test_cases WHERE test_case_id=?", (test_case_id,)).fetchone() is None:
            return None
        edits = {k: v for k, v in edits.items() if v is not None}
        unknown = set(edits) - set(TEST_EDITABLE)
        if unknown:
            raise ValueError(f"not editable: {sorted(unknown)}")
        if status is not None and status not in C.STATUSES:
            raise ValueError(f"status must be one of {C.STATUSES}")
        if edits:
            current = self.get_test_case(test_case_id)
            candidate = {**current, **edits, "status": status or "changed"}
            errs = errors_for_case(candidate)
            if errs:
                raise ValueError("; ".join(errs))
            sets = ", ".join(f"{k}=?" for k in edits)
            vals = [json.dumps(v, ensure_ascii=False) if k in _TEST_JSON_COLUMNS else v for k, v in edits.items()]
            self._conn.execute(f"UPDATE test_cases SET {sets} WHERE test_case_id=?", vals + [test_case_id])
            status = status or "changed"
        if status is not None:
            self._conn.execute("UPDATE test_cases SET status=?, updated_at=? WHERE test_case_id=?",
                               (status, utc_now_iso(), test_case_id))
        self.clear_flag("test_case", test_case_id)
        self._conn.commit()
        return self.get_test_case(test_case_id)

    @staticmethod
    def _test_row(r) -> dict:
        d = dict(r)
        for c in _TEST_JSON_COLUMNS:
            d[c] = json.loads(d[c]) if d[c] else []
        # Derived, never stored: an assumption lives in the test's own text, so a reviewer who edits the
        # marker away after confirming the value clears the flag without anything else having to happen.
        from .testgen import assumptions
        d["assumptions"] = assumptions(d)
        return d

    def get_test_cases(self, requirement_id: str | None = None, finding_id: str | None = None) -> list[dict]:
        sql = f"SELECT {', '.join(_TEST_COLUMNS)} FROM test_cases"
        where, args = [], []
        if requirement_id is not None:
            where.append("requirement_id=?")
            args.append(requirement_id)
        if finding_id is not None:
            where.append("finding_id=?")
            args.append(finding_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY requirement_id, test_case_id"
        return [self._test_row(r) for r in self._conn.execute(sql, args).fetchall()]

    def get_test_case(self, test_case_id: str) -> dict | None:
        r = self._conn.execute(f"SELECT {', '.join(_TEST_COLUMNS)} FROM test_cases WHERE test_case_id=?", (test_case_id,)).fetchone()
        return self._test_row(r) if r else None

    def get_testgen_checks(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT requirement_id, status, tests_count, rejected_count, detail FROM testgen_checks ORDER BY requirement_id"
        ).fetchall()
        return [dict(r) for r in rows]

    def export_test_cases_json(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema_version": C.SCHEMA_VERSION, "exported_at": utc_now_iso(),
                   "test_cases": self.get_test_cases(), "testgen_checks": self.get_testgen_checks()}
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return out

    # ------------------------------------------------------------------ requirements snapshot + runs
    def get_versions(self) -> list[dict]:
        return [{"version_id": r["version_id"], "archived_at": r["archived_at"],
                 **json.loads(r["snapshot"])} for r in self._conn.execute(
                     "SELECT * FROM versions ORDER BY version_id DESC")]

    def _reconcile_requirements(self, records: list[dict]) -> None:
        """Keep reviews only when both identity and exact analysed text still match.

        Edited extractor records get new IDs; do not guess predecessor links.
        Preserve historical reviews separately from the current workspace.
        """
        from specflow_extract.extract import split_version

        old = self.get_requirements()
        if not old or old == records:
            return
        snapshot = self.archive_current()

        def identity(r):
            return r.get("doc_id") or split_version(r.get("source_doc") or "")[0]

        current = {r["requirement_id"]: r for r in records
                   if isinstance(r, dict) and isinstance(r.get("requirement_id"), str)}
        retained = {r["requirement_id"] for r in old
                    if r["requirement_id"] in current
                    and identity(r) == identity(current[r["requirement_id"]])
                    and r.get("text") == current[r["requirement_id"]].get("text")}
        for f in snapshot["findings"]:
            if (f["requirement_id"] not in retained or
                    (f["related_requirement_id"] and f["related_requirement_id"] not in retained)):
                self._conn.execute("DELETE FROM findings WHERE finding_id=?", (f["finding_id"],))
        for t in snapshot["test_cases"]:
            if (t["requirement_id"] not in retained or
                    (t["finding_id"] and self.get_finding(t["finding_id"]) is None)):
                self._conn.execute("DELETE FROM test_cases WHERE test_case_id=?", (t["test_case_id"],))
        # Revision-mode records (Week 7, incremental path) do not apply to a full re-run.
        self._conn.execute("DELETE FROM requirement_changes")
        self._conn.execute("DELETE FROM trace_flags")
        # Checks describe a run, not an enduring review decision.
        self._conn.execute("DELETE FROM checks")
        self._conn.execute("DELETE FROM testgen_checks")
        self._conn.execute("DELETE FROM runs")

    def archive_current(self) -> dict:
        """Store the current workspace in `versions` (audit trail) and return the snapshot."""
        snapshot = {"requirements": self.get_requirements(), "findings": self.get_findings(),
                    "test_cases": self.get_test_cases(), "checks": self.get_checks(),
                    "testgen_checks": self.get_testgen_checks()}
        self._conn.execute("INSERT INTO versions (archived_at, snapshot) VALUES (?, ?)",
                           (utc_now_iso(), json.dumps(snapshot, ensure_ascii=False)))
        return snapshot

    def replace_requirements(self, records: list[dict], reconcile: bool = True) -> None:
        """Snapshot of the requirement records used for the latest run (Ali Aljasim's shape, untouched).

        reconcile=True (default, full runs): archive the previous version and drop reviews whose requirement
        changed (see _reconcile_requirements). reconcile=False: the caller already reconciled, e.g. the
        incremental revision path in service.run_revision, which keeps and flags reviewed items instead."""
        if reconcile:
            self._reconcile_requirements(records)
        now = utc_now_iso()
        self._conn.execute("DELETE FROM requirements")
        seen = set()
        for i, rec in enumerate(records):
            rid = rec.get("requirement_id") if isinstance(rec, dict) else None
            if not isinstance(rid, str) or not rid or rid in seen:
                continue
            seen.add(rid)
            self._conn.execute("INSERT INTO requirements (requirement_id, position, record, updated_at) VALUES (?,?,?,?)",
                               (rid, i, json.dumps(rec, ensure_ascii=False), now))
        self._conn.commit()

    def get_requirements(self) -> list[dict]:
        rows = self._conn.execute("SELECT record FROM requirements ORDER BY position").fetchall()
        return [json.loads(r["record"]) for r in rows]

    def record_run(self, kind: str, run: dict) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO runs (run_id, kind, started_at, finished_at, model, is_mock, prompt_version, input_label, stats) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (run["run_id"], kind, run.get("started_at"), run.get("finished_at"), run.get("model"), int(bool(run.get("is_mock"))),
             run.get("prompt_version"), run.get("input", ""), json.dumps(run.get("stats", {}))),
        )
        self._conn.commit()

    def latest_run(self, kind: str) -> dict | None:
        r = self._conn.execute("SELECT * FROM runs WHERE kind=? ORDER BY finished_at DESC, rowid DESC LIMIT 1", (kind,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["is_mock"] = bool(d["is_mock"])
        d["stats"] = json.loads(d["stats"] or "{}")
        return d

    # ------------------------------------------------------------------ run history (Week 12, E2E evidence)
    # Append-only: one row per analysis through the API, with per-stage timings. Unlike `runs`, it is never
    # wiped by a re-run or a new document, so the UI can show live and past runs and the report can cite them.
    def add_history(self, record: dict) -> int:
        cur = self._conn.execute(
            "INSERT INTO run_history (started_at, finished_at, label, status, record) VALUES (?,?,?,?,?)",
            (record.get("started_at"), record.get("finished_at"), record.get("label"), record.get("status"),
             json.dumps(record, ensure_ascii=False)))
        self._conn.commit()
        return int(cur.lastrowid)

    def update_history(self, history_id: int, record: dict) -> None:
        self._conn.execute("UPDATE run_history SET record=?, status=?, finished_at=? WHERE history_id=?",
                           (json.dumps(record, ensure_ascii=False), record.get("status"), record.get("finished_at"),
                            history_id))
        self._conn.commit()

    def get_history(self, limit: int = 20) -> list[dict]:
        rows = self._conn.execute("SELECT history_id, record FROM run_history ORDER BY history_id DESC LIMIT ?",
                                  (int(limit),)).fetchall()
        return [{**json.loads(r["record"]), "history_id": r["history_id"]} for r in rows]

    def get_history_item(self, history_id: int) -> dict | None:
        r = self._conn.execute("SELECT history_id, record FROM run_history WHERE history_id=?",
                               (int(history_id),)).fetchone()
        return {**json.loads(r["record"]), "history_id": r["history_id"]} if r else None

    # ------------------------------------------------------------------ assistant guide (Week 12)
    # One optional uploaded guide replaces the built-in user guide for the assistant. Not part of a workspace,
    # so clear() leaves it alone.
    def set_guide(self, name: str, text: str) -> None:
        self._conn.execute("INSERT OR REPLACE INTO assistant_guide (slot, name, text, uploaded_at) VALUES (1,?,?,?)",
                           (name, text, utc_now_iso()))
        self._conn.commit()

    def get_guide(self) -> dict | None:
        r = self._conn.execute("SELECT name, text, uploaded_at FROM assistant_guide WHERE slot=1").fetchone()
        return dict(r) if r else None

    def clear_guide(self) -> None:
        self._conn.execute("DELETE FROM assistant_guide")
        self._conn.commit()

    # ------------------------------------------------------------------ source document (highlighting)
    def set_document(self, filename: str, media_type: str, meta: dict, document_text: str | None,
                     file_bytes: bytes | None) -> None:
        """The document behind the current requirements: extracted text, page sizes and the original upload,
        so the UI can draw each requirement's `highlight` boxes on the PDF. One slot: the latest document."""
        self._conn.execute(
            "INSERT OR REPLACE INTO source_document (slot, filename, media_type, meta, document_text, file, stored_at) "
            "VALUES (1,?,?,?,?,?,?)",
            (filename, media_type, json.dumps(meta, ensure_ascii=False), document_text, file_bytes, utc_now_iso()))
        self._conn.commit()

    def get_document(self, include_text: bool = True) -> dict | None:
        r = self._conn.execute("SELECT filename, media_type, meta, document_text, file IS NOT NULL AS has_file, "
                               "length(file) AS file_bytes, stored_at FROM source_document WHERE slot=1").fetchone()
        if r is None:
            return None
        out = {"filename": r["filename"], "media_type": r["media_type"], **json.loads(r["meta"]),
               "has_text": r["document_text"] is not None, "has_file": bool(r["has_file"]),
               "file_bytes": r["file_bytes"], "stored_at": r["stored_at"]}
        if include_text:
            out["document_text"] = r["document_text"]
        return out

    def get_document_file(self) -> tuple[str, str, bytes] | None:
        r = self._conn.execute("SELECT filename, media_type, file FROM source_document WHERE slot=1").fetchone()
        if r is None or r["file"] is None:
            return None
        return r["filename"], r["media_type"], bytes(r["file"])

    def clear_document(self) -> None:
        self._conn.execute("DELETE FROM source_document")
        self._conn.commit()

    def clear(self) -> None:
        """Wipe everything (used when a NEW document is analysed through the API)."""
        for t in ("findings", "checks", "test_cases", "testgen_checks", "requirements", "runs", "requirement_changes", "trace_flags", "versions", "source_document"):
            self._conn.execute(f"DELETE FROM {t}")
        self._conn.commit()

    # ------------------------------------------------------------------ revisions (Week 7)
    def set_requirement_changes(self, changes: list[dict], run_id: str) -> None:
        now = utc_now_iso()
        self._conn.execute("DELETE FROM requirement_changes")
        for c in changes:
            self._conn.execute(
                "INSERT OR REPLACE INTO requirement_changes (requirement_id, change_type, from_version, to_version, old_text, new_text, run_id, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (c["requirement_id"], c["change_type"], c.get("from_version"), c.get("to_version"), c.get("old_text"),
                 c.get("new_text"), run_id, now),
            )
        self._conn.commit()

    def get_requirement_changes(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT requirement_id, change_type, from_version, to_version, old_text, new_text FROM requirement_changes ORDER BY requirement_id"
        ).fetchall()
        return [dict(r) for r in rows]

    def flag_item(self, item_type: str, item_id: str, requirement_id: str, reason: str, detail: str, run_id: str) -> None:
        self._conn.execute(
            "INSERT OR REPLACE INTO trace_flags (item_type, item_id, requirement_id, reason, detail, run_id, created_at) VALUES (?,?,?,?,?,?,?)",
            (item_type, item_id, requirement_id, reason, detail, run_id, utc_now_iso()),
        )
        self._conn.commit()

    def clear_flag(self, item_type: str, item_id: str) -> None:
        self._conn.execute("DELETE FROM trace_flags WHERE item_type=? AND item_id=?", (item_type, item_id))
        self._conn.commit()

    def delete_pending_finding(self, finding_id: str) -> bool:
        cur = self._conn.execute("DELETE FROM findings WHERE finding_id=? AND status='pending'", (finding_id,))
        self._conn.execute("DELETE FROM test_cases WHERE finding_id=? AND status='pending'", (finding_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def get_trace_flags(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT item_type, item_id, requirement_id, reason, detail FROM trace_flags ORDER BY requirement_id, item_type, item_id"
        ).fetchall()
        return [dict(r) for r in rows]

    def retire_requirements(self, requirement_ids: set) -> dict:
        """A requirement was removed in a revision: delete its PENDING findings/tests and its check rows.
        Reviewed items stay (audit trail); the caller flags them."""
        cur = self._conn.cursor()
        counts = {"findings_deleted": 0, "test_cases_deleted": 0}
        for rid in requirement_ids:
            cur.execute("DELETE FROM findings WHERE status='pending' AND (requirement_id=? OR related_requirement_id=?)", (rid, rid))
            counts["findings_deleted"] += cur.rowcount
            cur.execute("DELETE FROM test_cases WHERE status='pending' AND requirement_id=?", (rid,))
            counts["test_cases_deleted"] += cur.rowcount
            cur.execute("DELETE FROM checks WHERE check_key=? OR check_key LIKE ? OR check_key LIKE ?", (rid, f"{rid}~%", f"%~{rid}"))
            cur.execute("DELETE FROM testgen_checks WHERE requirement_id=?", (rid,))
        # tests whose finding was deleted no longer probe anything -> pending ones go too
        cur.execute("DELETE FROM test_cases WHERE status='pending' AND finding_id IS NOT NULL "
                    "AND finding_id NOT IN (SELECT finding_id FROM findings)")
        counts["test_cases_deleted"] += cur.rowcount
        self._conn.commit()
        return counts

    # ------------------------------------------------------------------ reads
    def get_finding(self, finding_id: str) -> dict | None:
        r = self._conn.execute(f"SELECT {', '.join(_FINDING_COLUMNS)} FROM findings WHERE finding_id=?", (finding_id,)).fetchone()
        return dict(r) if r else None

    def get_findings(self, requirement_id: str | None = None, status: str | None = None) -> list[dict]:
        sql = f"SELECT {', '.join(_FINDING_COLUMNS)} FROM findings"
        where, args = [], []
        if requirement_id is not None:
            where.append("(requirement_id=? OR related_requirement_id=?)")
            args += [requirement_id, requirement_id]
        if status is not None:
            where.append("status=?")
            args.append(status)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY requirement_id, issue_type"
        return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def get_checks(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT check_key, kind, status, findings_count, rejected_count, detail FROM checks ORDER BY check_key"
        ).fetchall()
        return [dict(r) for r in rows]

    def export_json(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": C.SCHEMA_VERSION,
            "exported_at": utc_now_iso(),
            "findings": self.get_findings(),
            "checks": self.get_checks(),
        }
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return out
